"""Checks for the M1 level, band and range fixes (synthetic data only)."""

import numpy as np
import pandas as pd

import m1_har
from m1_evaluation import asymmetric_offsets


def random_walk(n=3000, sigma=0.02, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2010-01-01", periods=n)
    return pd.Series(np.cumsum(rng.normal(0, sigma, n)), index=dates)


def test_band_is_causal_and_floor_below_cap():
    log_price = random_walk()
    features = m1_har.make_features(log_price)
    band = m1_har.forecast_band(features, log_price, 5)
    changed = log_price.copy()
    changed.iloc[2000:] += np.linspace(0, 5, len(changed) - 2000)
    band_changed = m1_har.forecast_band(m1_har.make_features(changed), changed, 5)
    pd.testing.assert_frame_equal(band.iloc[:1500], band_changed.iloc[:1500])
    valid = band.dropna()
    assert (valid["floor"] < valid["cap"]).all()


def test_apply_band_clips_every_column():
    index = pd.bdate_range("2020-01-01", periods=3)
    band = pd.DataFrame({"floor": [0.01, 0.01, 0.01], "cap": [0.05, 0.05, 0.05]}, index=index)
    points = pd.DataFrame({"a": [0.0, 0.03, 0.9], "b": [-1.0, 0.02, 0.06]}, index=index)
    clipped = m1_har.apply_band(points, band)
    assert clipped.min().min() == 0.01 and clipped.max().max() == 0.05


def test_log_har_is_positive_and_roughly_unbiased():
    log_price = random_walk(n=4000, seed=1)
    features = m1_har.make_features(log_price)
    log_columns = []
    for window in m1_har.WINDOWS:
        features[f"log_{window}"] = np.log(features[window])
        log_columns.append(f"log_{window}")
    actual = log_price.shift(-1).sub(log_price).abs().rename("actual")
    data = features.join(actual).dropna()
    fit, test = data.iloc[:2500], data.iloc[2500:]
    point = m1_har.log_har_points(fit, test, log_columns, 1)
    assert (point > 0).all()
    assert 0.9 < point.mean() / test["actual"].mean() < 1.1


def test_asymmetric_offsets_cover_about_90_percent():
    rng = np.random.default_rng(2)
    calibration = np.abs(rng.normal(size=4000)) - 0.8
    low, high = asymmetric_offsets(calibration)
    fresh = np.abs(rng.normal(size=20000)) - 0.8
    coverage = ((fresh >= low) & (fresh <= high)).mean()
    assert 0.88 < coverage < 0.92
    assert low < 0 < high


def test_ledger_is_append_only(tmp_path):
    import pandas as pd
    from m1_har import append_ledger
    ledger = tmp_path / "ledger.csv"
    day1 = pd.DataFrame({"date": ["2026-12-10"], "horizon": [1], "actual": [float("nan")], "point": [0.01],
                         "lo": [0.0], "hi": [0.03], "model": ["HAR"], "lo_adaptive": [0.0], "hi_adaptive": [0.04],
                         "ticker": ["COMI.CA"]})
    append_ledger([day1], ledger)
    first = pd.read_csv(ledger)
    changed = day1.assign(point=[0.99])                       # same key re-issued later: must be ignored
    realised = day1.assign(date=["2026-12-09"], actual=[0.02])  # already-known outcome: never published
    append_ledger([changed, realised], ledger)
    after = pd.read_csv(ledger)
    assert len(after) == 1 and after["point"].iloc[0] == first["point"].iloc[0] == 0.01


def test_on_time_rule():
    import pandas as pd
    from m1_har import on_time
    thursday = pd.Timestamp("2026-12-10")            # next EGX session: Sunday 13 Dec
    assert on_time(thursday, pd.Timestamp("2026-12-12T20:00Z"))
    assert not on_time(thursday, pd.Timestamp("2026-12-13T13:00Z"))   # after Sunday close
    assert not on_time(pd.Timestamp("2026-12-09"), pd.Timestamp("2026-12-13T05:32Z"))
    summer = pd.Timestamp("2026-07-01")                # Wednesday; Thursday close is 11:30 UTC in summer
    assert on_time(summer, pd.Timestamp("2026-07-02T11:00Z"))
    assert not on_time(summer, pd.Timestamp("2026-07-02T12:00Z"))
