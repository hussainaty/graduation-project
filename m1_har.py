"""Fit and evaluate price-only M1 models on cleaned EGX closes."""

from dataclasses import dataclass
from math import ceil, sqrt

from pathlib import Path

import numpy as np
import pandas as pd

from clean_prices import OHLC, ROOT, load_clean, read_raw_prices as read_cached_prices
from clean_prices import read_tickers, ticker_filename
from m1_evaluation import (
    adaptive_ranges,
    asymmetric_offsets,
    best_on_validation,
    combination_points,
    dm_test,
    summarize_results,
)
from m1_garch import GARCH_MODELS, garch_features
from m1_ttm import TTM_MODELS, ttm_forecasts


RESULTS = ROOT / "results"
START = pd.Timestamp("2013-01-01")
TEST_START = pd.Timestamp("2022-01-01")
HORIZONS = (1, 5, 20)
WINDOWS = (1, 5, 22)
ENSEMBLE_MEMBERS = ("HAR", "LHAR", "HAR-RANGE", "GJR-GARCH")
HARQ_NOTE = (
    "HARQ was skipped because daily OHLCV cannot estimate intraday quarticity. "
    "A single daily return to the fourth power simply squares the daily variance proxy."
)
LOG_FLOOR = 1e-8
LOG_TARGET_FLOOR = 1e-4  # smallest move used when taking log(actual) for Log-HAR
FLOOR_SHARE = 0.10       # point floor: 10% of the trailing 22-session mean move, scaled by sqrt(h)
CAP_SESSIONS = 1000      # point cap: largest realised h-session move in this many past sessions
BAND_FLAG = 0.05         # flag a model when more than 5% of its forecasts sit at the floor or cap
ADAPTIVE_COLUMNS = ["lo_adaptive", "hi_adaptive"]
CLEANING_TICKERS = ("EAST.CA", "ABUK.CA")
CLEANING_MODELS = ("HAR", "Log-HAR", "GARCH", "EGARCH")
COMPARISON_COLUMNS = [
    "ticker", "horizon", "model", "raw_max_abs_log_return", "clean_max_abs_log_return",
    "raw_MAE", "clean_MAE", "raw_n_test", "clean_n_test", "raw_student_t_nu", "clean_student_t_nu",
    "raw_normal_fallback", "clean_normal_fallback", "raw_fit_status", "clean_fit_status",
]
FORECAST_COLUMNS = ["date", "horizon", "actual", "point", "lo", "hi"]
METRIC_COLUMNS = [
    "ticker", "horizon", "model", "MAE", "RMSE", "bias", "coverage_90", "avg_width", "n_test",
    "dm_stat", "dm_pvalue_vs_har", "dm_stat_mse", "dm_pvalue_mse_vs_har",
    "floor_share", "cap_share", "lo_zero_share",
    "coverage_90_adaptive", "avg_width_adaptive", "unbounded_rate_adaptive", "adaptive_role",
]


@dataclass
class Evaluation:
    metrics: pd.DataFrame
    test: pd.DataFrame
    latest: pd.DataFrame
    issues: list[str]
    best_combinations: dict[int, str]
    garch_diagnostics: dict[str, dict]


def download_prices(ticker: str) -> pd.DataFrame:
    import yfinance as yf

    ticker_filename(ticker)
    prices = yf.download(
        ticker, start=START.date().isoformat(), interval="1d", auto_adjust=False,
        progress=False, multi_level_index=False, threads=False, timeout=10,
    )
    if prices.empty:
        raise ValueError(f"Yahoo Finance returned no daily prices for {ticker}.")
    return prices


def prepare_prices(
    raw: pd.DataFrame, price_column: str = "Close",
) -> tuple[pd.DataFrame, list[str]]:
    required = [price_column, "Volume"]
    missing = set(required).difference(raw.columns)
    if missing:
        raise ValueError(f"Missing price columns: {', '.join(sorted(missing))}")

    dates = pd.to_datetime(raw.index, errors="coerce", utc=True).tz_convert(None).normalize()
    # Keep OHLC for range and overnight features and a separate model price for baseline comparisons.
    prices = raw.reindex(columns=["Volume", *OHLC]).apply(pd.to_numeric, errors="coerce").set_axis(dates)
    prices["Price"] = pd.to_numeric(raw[price_column], errors="coerce").to_numpy()
    prices[list(OHLC)] = prices[list(OHLC)].where(np.isfinite(prices[list(OHLC)]) & prices[list(OHLC)].gt(0))
    prices.index.name = "date"
    bad_dates = int(prices.index.isna().sum())
    prices = prices.loc[prices.index >= START]
    duplicates = int(prices.index.duplicated(keep="last").sum())
    prices = prices.loc[~prices.index.duplicated(keep="last")].sort_index()
    stale = prices["Volume"].eq(0)
    usable = (
        np.isfinite(prices[["Price", "Volume"]]).all(axis=1)
        & prices["Price"].gt(0)
        & prices["Volume"].gt(0)
    )
    invalid = int((~usable & ~stale).sum())
    issues = []
    if bad_dates or duplicates or invalid:
        issues.append(
            f"Excluded {bad_dates} invalid dates, {duplicates} duplicate dates, "
            f"and {invalid} other invalid price or volume rows."
        )
    if stale.any():
        issues.append(f"Excluded {int(stale.sum())} zero-volume rows since {START.date()}.")
    prices = prices.loc[usable]
    if "adjustment_source" in raw.attrs:
        prices.attrs["adjustment_source"] = raw.attrs["adjustment_source"]
        prices.attrs["issues"] = raw.attrs["issues"]
    return prices, issues


def make_features(log_price: pd.Series) -> pd.DataFrame:
    magnitude = log_price.diff().abs()
    return pd.DataFrame({window: magnitude.rolling(window).mean() for window in WINDOWS}).dropna()


def split_horizon(
    features: pd.DataFrame, log_price: pd.Series, horizon: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    target = log_price.shift(-horizon).sub(log_price).abs().rename("actual")
    target_date = log_price.index.to_series().shift(-horizon).rename("target_date")
    labeled = features.join(target).join(target_date).dropna(subset=["actual"])
    train = labeled.loc[labeled["target_date"] < TEST_START]
    test = labeled.loc[labeled.index >= TEST_START]

    n_calibration = ceil(len(train) / 5)
    calibration = train.tail(n_calibration)
    fit = train.head(len(train) - n_calibration)
    if not calibration.empty:
        fit = fit.loc[fit["target_date"] < calibration.index[0]]
    return fit, calibration, test


def trailing_features(series: pd.Series, name: str) -> pd.DataFrame:
    return pd.DataFrame({f"{name}_{w}": series.rolling(w).mean() for w in WINDOWS})


def load_watchlist() -> tuple[dict[str, pd.DataFrame], list[str]]:
    cached = {}
    issues = []
    for ticker in read_tickers():
        try:
            prices, notes = prepare_prices(load_clean(ticker))
        except (OSError, ValueError, KeyError) as error:
            issues.append(f"{ticker}: {error}")
            continue
        cached[ticker] = prices
        issues.extend(f"{ticker}: {note}" for note in notes)
    return cached, issues


def market_volatility(prices_by_ticker: dict[str, pd.DataFrame]) -> pd.Series:
    returns = [np.log(prices["Price"]).diff().abs() for prices in prices_by_ticker.values()]
    if not returns:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    return pd.concat(returns, axis=1, sort=True).mean(axis=1).dropna().rename("market_vol")


def price_features(
    prices: pd.DataFrame, log_price: pd.Series, market: pd.Series,
) -> tuple[pd.DataFrame, dict[str, list]]:
    returns = log_price.diff()
    har = make_features(log_price)
    squared = trailing_features(returns.pow(2), "rv")
    high_low = np.log(prices["High"]).sub(np.log(prices["Low"]))
    high_low = high_low.where(high_low.ge(0))
    open_close = np.log(prices["Close"]).sub(np.log(prices["Open"]))
    parkinson = trailing_features(high_low.pow(2) / (4 * np.log(2)), "parkinson")
    garman_klass = 0.5 * high_low.pow(2) - (2 * np.log(2) - 1) * open_close.pow(2)
    garman_klass = trailing_features(garman_klass.clip(lower=0), "garman_klass")
    log_volume = np.log(prices["Volume"])
    x = pd.DataFrame({
        "lagged_volume": log_volume.shift(1) - log_volume.shift(2).rolling(22).mean(),
        "overnight_gap": np.log(prices["Open"]).sub(np.log(prices["Close"]).shift(1)).abs(),
        "market_vol": market.reindex(prices.index, method="ffill"),
        "negative_return": returns.lt(0).astype(float),
    }, index=prices.index)
    log_har = np.log(har.clip(lower=LOG_FLOOR)).add_prefix("log_")
    features = har.join([log_har, squared, parkinson, garman_klass, x])
    designs = {
        "HAR": list(WINDOWS),
        "Log-HAR": log_har.columns.tolist(),
        "HAR-RV": squared.columns.tolist(),
        "HAR-RANGE": [*parkinson.columns, *garman_klass.columns],
        "LHAR": [*WINDOWS, "negative_return"],
        "HAR-X": [*WINDOWS, *x.columns],
    }
    return features, designs


def regression_points(fit: pd.DataFrame, inputs: pd.DataFrame, columns: list) -> pd.Series:
    training = fit[[*columns, "actual"]].dropna()
    if len(training) < len(columns) + 1:
        return pd.Series(np.nan, index=inputs.index)
    x = training[columns].to_numpy()
    design = np.column_stack((np.ones(len(x)), x))
    coefficients = np.linalg.lstsq(design, training["actual"].to_numpy(), rcond=None)[0]
    point = np.maximum(0, coefficients[0] + inputs[columns].to_numpy() @ coefficients[1:])
    return pd.Series(point, index=inputs.index)


def log_har_points(fit: pd.DataFrame, inputs: pd.DataFrame, columns: list, horizon: int) -> pd.Series:
    """Log-HAR as in Corsi (2009) and Brini (2026): model log(move), then retransform.

    OLS of log(actual) on the log HAR averages. Retransformation uses Duan's
    smearing factor, mean(exp(residual)), from the fit rows. Brini's exp(s^2/2)
    assumes Gaussian log residuals; log absolute returns are strongly
    left-skewed, so exp(s^2/2) would misstate the level.
    """
    training = fit[[*columns, "actual"]].dropna()
    if len(training) < len(columns) + 1:
        return pd.Series(np.nan, index=inputs.index)
    floor = LOG_TARGET_FLOOR * sqrt(horizon)
    target = np.log(training["actual"].clip(lower=floor).to_numpy())
    design = np.column_stack((np.ones(len(training)), training[columns].to_numpy()))
    coefficients = np.linalg.lstsq(design, target, rcond=None)[0]
    smearing = np.exp(target - design @ coefficients).mean()
    log_point = coefficients[0] + inputs[columns].to_numpy() @ coefficients[1:]
    return pd.Series(np.exp(log_point) * smearing, index=inputs.index)


def forecast_band(features: pd.DataFrame, log_price: pd.Series, horizon: int) -> pd.DataFrame:
    """Causal floor and cap for every point forecast made at each origin.

    floor = 10% of the trailing 22-session mean |daily return| times sqrt(h).
    cap = largest realised h-session move over the past 1,000 sessions, all of
    which have ended by the origin. Both use data up to the origin only.
    """
    past_move = log_price.sub(log_price.shift(horizon)).abs()
    cap = past_move.rolling(CAP_SESSIONS, min_periods=250).max()
    floor = FLOOR_SHARE * features[22] * sqrt(horizon)
    return pd.DataFrame({"floor": floor, "cap": cap}).reindex(features.index)


def apply_band(points: pd.DataFrame, band: pd.DataFrame) -> pd.DataFrame:
    floor = band["floor"].reindex(points.index)
    cap = np.maximum(band["cap"].reindex(points.index), floor)
    return points.clip(lower=floor, upper=cap, axis=0)


def calibrated_combinations(
    individual: pd.DataFrame, calibration: pd.DataFrame, issues: list[str],
) -> tuple[pd.DataFrame, pd.Index, str | None, str | None]:
    conformal_start = calibration.index[len(calibration) // 2]
    weight_rows = calibration.loc[calibration["target_date"] < conformal_start]
    conformal_dates = calibration.loc[conformal_start:].index

    # Early calibration validates the model choice, with a separate earlier weight fit.
    validation_start = weight_rows.index[len(weight_rows) * 2 // 3] if not weight_rows.empty else conformal_start
    validation = weight_rows.loc[validation_start:, "actual"]
    selection_targets = weight_rows.loc[weight_rows["target_date"] < validation_start, "actual"]
    best_individual = best_on_validation(individual, validation) or "HAR"
    members = [model for model in ENSEMBLE_MEMBERS if model in individual]
    if len(members) < 3 or tuple(members[:3]) != ENSEMBLE_MEMBERS[:3]:
        issues.append("Combinations were skipped because a required HAR-family forecast was unavailable.")
        return individual, conformal_dates, best_individual, None

    combos = combination_points(individual, weight_rows["actual"], members)
    validation_combos = combination_points(individual, selection_targets, members)
    best_combo = best_on_validation(validation_combos, validation) or combos.columns[0]
    if best_combo not in combos:
        best_combo = combos.columns[0]
    return individual.join(combos), conformal_dates, best_individual, best_combo


def forecast_metrics(
    ticker: str, horizon: int, model: str, backtest: pd.DataFrame, har: pd.Series,
    adaptive_role: str | None,
) -> dict:
    actual, point = backtest["actual"], backtest["point"]
    errors = (actual - point).abs()
    statistic = pvalue = mse_statistic = mse_pvalue = np.nan
    if model != "HAR":
        baseline_errors = (actual - har.reindex(backtest.index)).abs()
        statistic, pvalue = dm_test((errors - baseline_errors).dropna().to_numpy(), horizon)
        squared = (errors.pow(2) - baseline_errors.pow(2)).dropna().to_numpy()
        mse_statistic, mse_pvalue = dm_test(squared, horizon)
    tolerance = 1e-12
    row = {
        "ticker": ticker, "horizon": horizon, "model": model, "MAE": errors.mean(),
        "RMSE": np.sqrt(errors.pow(2).mean()), "bias": point.mean() / actual.mean(),
        "coverage_90": actual.between(backtest["lo"], backtest["hi"]).mean(),
        "avg_width": (backtest["hi"] - backtest["lo"]).mean(), "n_test": len(backtest),
        "dm_stat": statistic, "dm_pvalue_vs_har": pvalue,
        "dm_stat_mse": mse_statistic, "dm_pvalue_mse_vs_har": mse_pvalue,
        "floor_share": point.le(backtest["floor"] * (1 + tolerance)).mean(),
        "cap_share": point.ge(backtest["cap"] * (1 - tolerance)).mean(),
        "lo_zero_share": backtest["lo"].le(0).mean(),
        "adaptive_role": adaptive_role,
    }
    if adaptive_role:
        lower, upper = (backtest[column] for column in ADAPTIVE_COLUMNS)
        row.update(
            coverage_90_adaptive=actual.between(lower, upper).mean(),
            avg_width_adaptive=(upper - lower).clip(lower=0).mean(),
            unbounded_rate_adaptive=np.isposinf(upper).mean(),
        )
    return row


def evaluate_ticker(
    ticker: str, prices: pd.DataFrame, market: pd.Series | None = None, *, include_ttm: bool = True,
) -> Evaluation:
    if market is None:
        watchlist, _ = load_watchlist()
        if ticker in watchlist:
            watchlist[ticker] = prices
        market = market_volatility(watchlist)
    log_price = np.log(prices["Price"])
    features, designs = price_features(prices, log_price, market)
    splits = {h: split_horizon(features, log_price, h) for h in HORIZONS}
    eligible = {h: split for h, split in splits.items()
                if len(split[0]) >= len(WINDOWS) + 1 and len(split[1]) >= 9}
    garch, hybrid, issues = {}, pd.DataFrame(), []
    garch_diagnostics = {}
    ttm = pd.DataFrame()
    if eligible:
        first_calibration = min(split[1].index[0] for split in eligible.values())
        returns = log_price.diff()
        garch, hybrid, issues = garch_features(returns, first_calibration, tuple(eligible), garch_diagnostics)
        if include_ttm:
            ttm, ttm_issue = ttm_forecasts(returns, features.loc[first_calibration:].index, tuple(eligible))
            if ttm_issue:
                issues.append(ttm_issue)
    metrics, test_rows, latest_rows = [], [], []
    best_combinations = {}

    for horizon, (fit, calibration, test) in splits.items():
        if horizon not in eligible:
            issues.append(
                f"Horizon {horizon} has insufficient pre-2022 history "
                f"({len(fit)} fit rows, {len(calibration)} calibration rows)."
            )
            continue

        timeline = features.loc[features.index >= TEST_START].join(test[["actual", "target_date"]])
        if test.empty:
            issues.append(f"Horizon {horizon} has no realized test targets.")
        inputs = pd.concat([calibration, timeline])
        points = pd.DataFrame({name: regression_points(fit, inputs, cols)
                               for name, cols in designs.items()})
        points["Log-HAR"] = log_har_points(fit, inputs, designs["Log-HAR"], horizon)
        points["Naive"] = inputs[22] * sqrt(horizon)
        for name, series in garch.items():
            points[name] = series[horizon].reindex(inputs.index)
        if not hybrid.empty:
            vol = hybrid[horizon].rename("garch_vol")
            points["HAR-GARCH"] = regression_points(
                fit.join(vol), inputs.join(vol), [*designs["HAR-X"], "garch_vol"],
            )

        band = forecast_band(features, log_price, horizon)
        points = apply_band(points, band)
        cal_points = points.reindex(calibration.index)
        unavailable = cal_points.count().loc[lambda counts: counts.lt(9)].index
        issues.extend(f"{name} has fewer than nine calibration predictions at horizon {horizon}."
                      for name in unavailable)
        points, conformal_dates, best_individual, best_combo = calibrated_combinations(
            points.drop(columns=unavailable), calibration, issues,
        )
        if best_combo is not None:
            best_combinations[horizon] = best_combo
        if not ttm.empty:
            raw_ttm = ttm[horizon].reindex(inputs.index)
            # TTM returns exp(forecast of log|r|), a geometric-mean level well below
            # the mean move. Rescale it to the mean level using calibration rows only.
            paired = calibration[["actual"]].join(raw_ttm.rename("ttm")).dropna()
            if len(paired) >= 9 and paired["ttm"].mean() > 0:
                points["TTM"] = raw_ttm * (paired["actual"].mean() / paired["ttm"].mean())
                if "Log-HAR" in points:
                    points["TTM+Log-HAR"] = (points["TTM"] + points["Log-HAR"]) / 2
            else:
                issues.append(f"TTM was skipped at horizon {horizon}: too few calibration rows to set its level.")
        points = apply_band(points, band)

        for name in points:
            learned_combo = name.startswith(("Combo Inv-MSE", "Combo Ridge"))
            dates = conformal_dates if learned_combo else calibration.index
            signed = (calibration.loc[dates, "actual"] - points.loc[dates, name]).dropna()
            scores = signed.abs()
            if len(signed) < 19:
                issues.append(f"{name} has too few held-out conformal residuals at horizon {horizon}.")
                if best_combinations.get(horizon) == name:
                    best_combinations.pop(horizon)
                continue

            low_offset, high_offset = asymmetric_offsets(signed.to_numpy())
            forecasts = timeline[["actual", "target_date"]].join(points[name].rename("point"))
            forecasts = forecasts.dropna(subset=["point"]).join(band)
            forecasts["lo"] = (forecasts["point"] + low_offset).clip(lower=0)
            forecasts["hi"] = forecasts["point"] + high_offset
            forecasts["horizon"] = horizon
            forecasts["model"] = name
            forecasts["lo_adaptive"] = forecasts["hi_adaptive"] = np.nan
            role = None
            if name == best_combo:
                role = "Combination"
            elif name == best_individual:
                role = "Individual"
            elif name in TTM_MODELS:
                role = name
            elif name == "HAR":
                role = "HAR (published)"
            if role is not None:
                forecasts["lo_adaptive"], forecasts["hi_adaptive"] = adaptive_ranges(forecasts, scores.to_numpy())

            backtest = forecasts.dropna(subset=["actual"])
            if not backtest.empty:
                metrics.append(forecast_metrics(ticker, horizon, name, backtest, points["HAR"], role))
                test_rows.append(backtest.reset_index())
            if not timeline.empty and timeline.index[-1] in forecasts.index:
                latest_rows.append(forecasts.tail(1).reset_index())

    columns = [*FORECAST_COLUMNS, "model", *ADAPTIVE_COLUMNS]
    return Evaluation(
        pd.DataFrame(metrics, columns=METRIC_COLUMNS),
        pd.concat(test_rows, ignore_index=True)[columns] if test_rows else pd.DataFrame(columns=columns),
        pd.concat(latest_rows, ignore_index=True)[columns] if latest_rows else pd.DataFrame(columns=columns),
        list(dict.fromkeys(issues)),
        best_combinations,
        garch_diagnostics,
    )


def compare_cleaning(current: dict[str, tuple[pd.DataFrame, Evaluation]]) -> pd.DataFrame:
    original = {}
    for ticker in read_tickers():
        try:
            original[ticker], _ = prepare_prices(read_cached_prices(ticker), price_column="Adj Close")
        except (OSError, ValueError, KeyError):
            continue
    original_market = market_volatility(original)
    rows = []
    for ticker in CLEANING_TICKERS:
        if ticker not in original or ticker not in current:
            continue
        clean_prices, clean_evaluation = current[ticker]
        raw_evaluation = evaluate_ticker(ticker, original[ticker], original_market, include_ttm=False)
        raw_metrics = raw_evaluation.metrics.set_index(["horizon", "model"])
        clean_metrics = clean_evaluation.metrics.set_index(["horizon", "model"])
        raw_max = np.log(original[ticker]["Price"]).diff().abs().max()
        clean_max = np.log(clean_prices["Price"]).diff().abs().max()
        for horizon in HORIZONS:
            for model in CLEANING_MODELS:
                key = (horizon, model)
                row = {"ticker": ticker, "horizon": horizon, "model": model,
                       "raw_max_abs_log_return": raw_max, "clean_max_abs_log_return": clean_max}
                for prefix, metrics, evaluation in (
                    ("raw", raw_metrics, raw_evaluation), ("clean", clean_metrics, clean_evaluation),
                ):
                    row[f"{prefix}_MAE"] = metrics.at[key, "MAE"] if key in metrics.index else np.nan
                    row[f"{prefix}_n_test"] = metrics.at[key, "n_test"] if key in metrics.index else np.nan
                    diagnostics = evaluation.garch_diagnostics.get(model, {})
                    for name in ("student_t_nu", "normal_fallback"):
                        row[f"{prefix}_{name}"] = diagnostics.get(name)
                    row[f"{prefix}_fit_status"] = diagnostics.get("status")
                rows.append(row)
    return pd.DataFrame(rows, columns=COMPARISON_COLUMNS)


def write_summary(
    metrics: pd.DataFrame, summary: pd.DataFrame, issues: list[str],
    watchlist: dict[str, pd.DataFrame], comparison: pd.DataFrame,
) -> None:
    lines = [
        "# M1 results",
        "",
        "The backtest forecasts absolute cleaned-close log returns for 1, 5, and 20 retained sessions.",
        "Models are ranked per ticker under two losses. MAE is minimised by the median move and RMSE "
        "by the mean move, so a forecast that sits low can win on MAE and lose on RMSE. Rank 1 is best.",
        "Diebold–Mariano counts compare each model with HAR on absolute and on squared errors, with a "
        "two-sided 5% threshold and Newey–West variance with h−1 lags. The p-values are unadjusted "
        "for multiple comparisons. Bias is mean forecast divided by mean actual move (1.00 = right level).",
        "",
        "Every point forecast is kept between a causal floor (10% of the trailing 22-session mean move, "
        "times sqrt(h)) and cap (largest h-session move in the past 1,000 sessions). Floor and cap "
        "shares above 5% are flagged below.",
        "",
        "> **TTM caveat.** TTM r2 is pretrained by IBM on public time series and its pretraining data may "
        "overlap the 2022+ test years (Brini 2026 uses a 2024-01-01 contamination split), so its test "
        "scores may be flattered. TTM reads 512 sessions of context, and its level is rescaled on "
        "pre-2022 calibration rows because it forecasts log moves.",
        "",
        "## Model rankings",
        "",
        "| Sessions | Model | Avg. MAE rank | Avg. RMSE rank | Mean MAE | Bias | Tickers | "
        "DM wins/losses vs HAR (abs) | DM wins/losses vs HAR (squared) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.itertuples(index=False):
        lines.append(
            f"| {row.horizon} | {row.model} | {row.avg_mae_rank:.2f} | {row.avg_rmse_rank:.2f} | "
            f"{row.mean_MAE:.2%} | {row.mean_bias:.2f} | {row.n_tickers} | "
            f"{row.significant_wins_vs_har}/{row.significant_losses_vs_har} | "
            f"{row.significant_wins_mse_vs_har}/{row.significant_losses_mse_vs_har} |"
        )
    lines.extend(["", "## What performed best", ""])
    for horizon, rows in summary.groupby("horizon"):
        sessions = "session" if horizon == 1 else "sessions"
        best_mae = rows.loc[rows["avg_mae_rank"].idxmin()]
        best_rmse = rows.loc[rows["avg_rmse_rank"].idxmin()]
        if best_mae["model"] == best_rmse["model"]:
            lines.append(
                f"- {horizon} {sessions}: {best_mae['model']} ranks first under both MAE "
                f"({best_mae['avg_mae_rank']:.2f}) and RMSE ({best_rmse['avg_rmse_rank']:.2f})."
            )
        else:
            lines.append(
                f"- {horizon} {sessions}: the losses disagree. {best_mae['model']} ranks first under MAE "
                f"({best_mae['avg_mae_rank']:.2f}, bias {best_mae['mean_bias']:.2f}); {best_rmse['model']} "
                f"ranks first under RMSE ({best_rmse['avg_rmse_rank']:.2f}, bias {best_rmse['mean_bias']:.2f}). "
                "No single winner is claimed."
            )
    flagged = summary.loc[summary["mean_floor_share"].gt(BAND_FLAG) | summary["mean_cap_share"].gt(BAND_FLAG)]
    for row in flagged.itertuples(index=False):
        lines.append(
            f"- Flag: {row.model} at {row.horizon} sessions sits at the floor {row.mean_floor_share:.1%} "
            f"and at the cap {row.mean_cap_share:.1%} of the time."
        )
    if flagged.empty and not summary.empty:
        lines.append("- No model sits at the floor or cap more than 5% of the time.")
    missing_garch = set(GARCH_MODELS).difference(metrics["model"])
    if missing_garch:
        lines.append(f"- No test comparison is available for {', '.join(sorted(missing_garch))}.")
    if summary.empty:
        lines.append("No ticker had enough data for evaluation.")

    lines.extend([
        "", "## Adaptive coverage", "",
        "Each ticker and horizon chooses an individual model and a combination using pre-2022 validation MAE. "
        "The rows below compare both intervals on the same forecasts. TTM models are reported separately when available.",
        "Adaptive updates use gamma 0.005 after the h-session outcome is observed.",
        "",
        "| Sessions | Selected model type | Tickers | Standard coverage | Adaptive coverage | Unbounded adaptive share |",
        "|---:|---|---:|---:|---:|---:|",
    ])
    for (horizon, role), rows in metrics.groupby(["horizon", "adaptive_role"]):
        fixed = rows["coverage_90"].mean()
        adaptive = rows["coverage_90_adaptive"].mean()
        unbounded = rows["unbounded_rate_adaptive"].mean()
        lines.append(f"| {horizon} | {role} | {len(rows)} | {fixed:.1%} | {adaptive:.1%} | {unbounded:.1%} |")
    selected = metrics.loc[metrics["adaptive_role"].isin(["Combination", "Individual"])]
    if not selected.empty:
        fixed, adaptive = selected[["coverage_90", "coverage_90_adaptive"]].mean()
        reached = selected["coverage_90_adaptive"].ge(0.90).sum()
        lines.extend([
            "",
            f"Across selected ticker and horizon pairs, mean coverage changed from {fixed:.1%} to {adaptive:.1%}. "
            f"{reached}/{len(selected)} pairs reached 90% adaptive coverage. Unbounded intervals cover "
            "every move and are included in both coverage and mean width.",
        ])

    lines.extend([
        "", "## Data cleaning", "",
        "M1 uses split-adjusted Close and keeps cash-dividend moves as price returns. "
        "Reversal detection and the placement of reported splits use nearby historical sessions, "
        "so this is a retrospective clean of the price history.",
        "The cleaned CSVs and data_issues.csv provide the event dates, source, and reasons.",
        "",
        "| Ticker | Source | Split adjustments | Unconfirmed candidates | Reversal rows nulled | Large moves retained |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for ticker, prices in watchlist.items():
        audit = prices.attrs.get("issues", [])
        counts = pd.Series([issue["reason_code"] for issue in audit], dtype=str).value_counts()
        adjusted = sum(counts.get(code, 0) for code in (
            "split_adjusted", "split_date_realigned", "split_date_unmatched",
        ))
        lines.append(
            f"| {ticker} | {prices.attrs.get('adjustment_source', 'unknown')} | {adjusted} | "
            f"{counts.get('split_candidate_unconfirmed', 0)} | {counts.get('bad_print_reversal', 0)} | "
            f"{counts.get('large_move_unexplained', 0)} |"
        )
    if not comparison.empty:
        lines.extend([
            "", "### EAST.CA and ABUK.CA before and after", "",
            "The baseline is the previous Yahoo Adj Close model. Maximum daily moves use retained "
            "sessions from 2013 onward. The comparison CSV gives MAE and observation counts for each "
            "horizon and captures Student-t nu before any Gaussian refit.",
            "",
            "| Ticker | Max abs log return before | After | GARCH nu before → after | EGARCH nu before → after |",
            "|---|---:|---:|---:|---:|",
        ])
        for ticker, rows in comparison.loc[comparison["horizon"].eq(1)].groupby("ticker"):
            row = rows.iloc[0]
            nus = []
            for name in ("GARCH", "EGARCH"):
                fit = rows.loc[rows["model"].eq(name)].iloc[0]
                pair = []
                for prefix in ("raw", "clean"):
                    nu = fit[f"{prefix}_student_t_nu"]
                    flag = fit[f"{prefix}_normal_fallback"]
                    pair.append(f"{nu:.3f}" + (" (Gaussian refit)" if flag else "") if pd.notna(nu) else "unavailable")
                nus.append(" → ".join(pair))
            lines.append(
                f"| {ticker} | {row.raw_max_abs_log_return:.2%} | {row.clean_max_abs_log_return:.2%} | "
                f"{nus[0]} | {nus[1]} |"
            )
        lines.extend([
            "",
            "| Ticker | Model | MAE before → after at 1 session | At 5 sessions | At 20 sessions |",
            "|---|---|---:|---:|---:|",
        ])
        available = comparison.dropna(subset=["raw_MAE", "clean_MAE"])
        for (ticker, model), rows in available.groupby(["ticker", "model"]):
            values = rows.set_index("horizon")
            cells = [f"{values.at[h, 'raw_MAE']:.3%} → {values.at[h, 'clean_MAE']:.3%}"
                     if h in values.index else "unavailable" for h in HORIZONS]
            lines.append(f"| {ticker} | {model} | {' | '.join(cells)} |")

    lines.extend([
        "", "## TTM comparison", "",
        "TTM uses the frozen IBM Granite checkpoint and a 512-session trailing window per origin. "
        "TTM+Log-HAR averages its point forecasts with Log-HAR. Each available model receives "
        "standard and adaptive ranges and a paired Diebold?Mariano comparison against HAR.",
        (
            "TTM models were scored where enough forecast and calibration history was available."
            if metrics["model"].isin(TTM_MODELS).any()
            else "TTM models have no scored results in this run. See the issue messages below."
        ),
        "",
        "## Data and model notes", "",
        "- Forecast CSVs retain the standard HAR backtest and the original six columns.",
        "- A three-member combination uses HAR, LHAR, and HAR-RANGE when a GJR-GARCH forecast is unavailable.",
        f"- {HARQ_NOTE}",
        *(f"- {issue.replace(': ', ' — ', 1)}" for issue in dict.fromkeys(issues)),
    ])
    (RESULTS / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


LEDGER = RESULTS / "live" / "ledger.csv"
LEDGER_COLUMNS = ["issued_utc", "ticker", "origin", "horizon", "model", "point", "lo", "hi",
                  "lo_adaptive", "hi_adaptive", "on_time"]
EGX_CLOSE_LOCAL = pd.Timedelta(hours=14, minutes=30)   # 14:30 Cairo (11:30 or 12:30 UTC with summer time)


def next_egx_session(origin: pd.Timestamp) -> pd.Timestamp:
    """Next Sunday-Thursday after origin (holidays ignored, which only makes on_time stricter)."""
    day = origin + pd.Timedelta(days=1)
    while day.dayofweek in (4, 5):       # Friday, Saturday
        day += pd.Timedelta(days=1)
    return day


def on_time(origin: pd.Timestamp, issued: pd.Timestamp) -> bool:
    """True only if the forecast was issued before the next session's close (its first outcome)."""
    close = (next_egx_session(origin) + EGX_CLOSE_LOCAL).tz_localize("Africa/Cairo")
    return issued < close


def append_ledger(published: list[pd.DataFrame], ledger: Path = LEDGER) -> pd.DataFrame:
    """Append today's forward forecasts (outcome not yet known). Existing rows are never changed.

    Git history time-stamps every append, so anyone can check a forecast was public before its outcome.
    """
    frames = [frame for frame in published if not frame.empty]
    old = pd.read_csv(ledger, parse_dates=["origin"]) if ledger.exists() else pd.DataFrame(columns=LEDGER_COLUMNS)
    if not frames:
        return old
    new = pd.concat(frames, ignore_index=True)
    new = new.loc[new["actual"].isna()].rename(columns={"date": "origin"})
    new["origin"] = pd.to_datetime(new["origin"])
    issued = pd.Timestamp.now(tz="UTC")
    new["issued_utc"] = issued.strftime("%Y-%m-%dT%H:%M:%SZ")
    new["on_time"] = [on_time(origin, issued) for origin in new["origin"]]
    new = new[LEDGER_COLUMNS]
    if not old.empty:
        seen = old.set_index(["ticker", "origin", "horizon"]).index
        new = new.loc[~new.set_index(["ticker", "origin", "horizon"]).index.isin(seen)]
    combined = pd.concat([old, new], ignore_index=True) if not old.empty else new
    ledger.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(ledger, index=False, date_format="%Y-%m-%d")
    return combined


def main() -> int:
    RESULTS.mkdir(exist_ok=True)
    watchlist, issues = load_watchlist()
    market = market_volatility(watchlist)
    tables = []
    published = []
    current = {}
    listed = {f"forecasts_{ticker_filename(ticker)}.csv" for ticker in read_tickers()}
    for stale in RESULTS.glob("forecasts_*.csv"):
        if stale.name not in listed:
            stale.unlink()
    for ticker in read_tickers():
        filename = RESULTS / f"forecasts_{ticker_filename(ticker)}.csv"
        if ticker not in watchlist:
            pd.DataFrame(columns=FORECAST_COLUMNS).to_csv(filename, index=False)
            continue

        evaluation = evaluate_ticker(ticker, watchlist[ticker], market)
        if ticker in CLEANING_TICKERS:
            current[ticker] = (watchlist[ticker], evaluation)
        if not evaluation.metrics.empty:
            tables.append(evaluation.metrics)
        for note in evaluation.issues:
            shared = note.startswith(("arch is unavailable", "TTM and TTM+Log-HAR were skipped because tsfm_public",
                                      "TTM and TTM+Log-HAR were skipped because the checkpoint could not load"))
            issues.append(note if shared else f"{ticker}: {note}")
        har = evaluation.test.loc[evaluation.test["model"].eq("HAR"), [*FORECAST_COLUMNS, *ADAPTIVE_COLUMNS]]
        har.to_csv(filename, index=False)
        published.append(evaluation.latest.loc[evaluation.latest["model"].eq("HAR")].assign(ticker=ticker))

    append_ledger(published)
    metrics = pd.concat(tables, ignore_index=True) if tables else pd.DataFrame(columns=METRIC_COLUMNS)
    summary = summarize_results(metrics)
    metrics.to_csv(RESULTS / "m1_results.csv", index=False)
    summary.to_csv(RESULTS / "m1_summary.csv", index=False)
    comparison = compare_cleaning(current)
    comparison.to_csv(RESULTS / "m1_cleaning_comparison.csv", index=False)
    write_summary(metrics, summary, issues, watchlist, comparison)
    for issue in dict.fromkeys(issues):
        print(issue)
    print()
    print(summary.to_string(index=False, float_format=lambda value: f"{value:.4f}"))
    return 0 if tables else 1


if __name__ == "__main__":
    raise SystemExit(main())
