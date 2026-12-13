"""Pre-registered usefulness tests for M1 (see proof/PREREGISTRATION.md).

Run from the repo root:  python -m proof.m1_proof  [--gdelt DIR]
Writes proof/results/*.csv and proof/PROOF.md. Uses only files already in the repo,
plus optional GDELT daily article counts (proof/fetch_gdelt.py).
"""
from __future__ import annotations

import argparse
import json

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from clean_prices import load_clean
from m1_har import prepare_prices, read_tickers, ticker_filename

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = Path(__file__).resolve().parent / "results"
RESAMPLES = 2000
RNG = np.random.default_rng(20261213)


# ---------- data -------------------------------------------------------------------------------
def load_panel(horizon: int = 1) -> pd.DataFrame:
    """One row per (origin, ticker): HAR forecast, range, realised move, 22-day rule, target date."""
    rows = []
    for ticker in read_tickers():
        path = RESULTS / f"forecasts_{ticker_filename(ticker)}.csv"
        if not path.exists():
            continue
        f = pd.read_csv(path, parse_dates=["date"])
        f = f.loc[f["horizon"].eq(horizon)].set_index("date")
        if f.empty:
            continue
        prices, _ = prepare_prices(load_clean(ticker))
        lp = np.log(prices["Price"])
        move = lp.diff().abs()
        frame = pd.DataFrame({
            "rule22": move.rolling(22).mean() * np.sqrt(horizon),     # data up to origin only
            "naive": (lp - lp.shift(horizon)).abs(),
            "ret_next": np.expm1(lp.shift(-horizon) - lp),
            "target_date": pd.Series(prices.index, index=prices.index).shift(-horizon),
            "check": (lp.shift(-horizon) - lp).abs(),
        })
        f = f.join(frame, how="left")
        f["ticker"] = ticker.replace(".CA", "")
        rows.append(f.reset_index())
    panel = pd.concat(rows, ignore_index=True)
    realised = panel.dropna(subset=["actual", "check"])
    gap = (realised["actual"] - realised["check"]).abs().max()
    if gap > 1e-9:
        raise ValueError(f"Forecast file 'actual' does not match recomputed move (max gap {gap}).")
    return panel


def daily_mean(panel: pd.DataFrame, column: str) -> pd.Series:
    return panel.groupby("date")[column].mean()


def newey_west_dm(d: pd.Series, lags: int = 5) -> tuple[float, float]:
    d = d.dropna().to_numpy()
    n, mean = len(d), d.mean()
    x = d - mean
    var = x @ x / n
    for k in range(1, lags + 1):
        var += 2 * (1 - k / (lags + 1)) * (x[k:] @ x[:-k]) / n
    t = mean / np.sqrt(var / n)
    return float(t), float(2 * stats.norm.sf(abs(t)))


def day_bootstrap(panel: pd.DataFrame, statistic) -> np.ndarray:
    groups = [g for _, g in panel.groupby("date")]
    out = []
    for _ in range(RESAMPLES):
        pick = RNG.integers(0, len(groups), len(groups))
        out.append(statistic(pd.concat([groups[i] for i in pick], ignore_index=True)))
    return np.array(out)


# ---------- T1 ----------------------------------------------------------------------------------
def t1_simple_rule(panel: pd.DataFrame) -> pd.DataFrame:
    p = panel.dropna(subset=["actual", "point", "rule22", "naive"]).copy()
    rows = []
    for rival in ("rule22", "naive"):
        for loss, fn in (("MSE", np.square), ("MAE", np.abs)):
            p["l_har"] = fn(p["point"] - p["actual"])
            p["l_rival"] = fn(p[rival] - p["actual"])
            diff = daily_mean(p, "l_har") - daily_mean(p, "l_rival")
            t, pv = newey_west_dm(diff)
            rows.append({"rival": rival, "loss": loss, "har": p["l_har"].mean(), "rival_value": p["l_rival"].mean(),
                         "har_better_by_pct": 100 * (1 - p["l_har"].mean() / p["l_rival"].mean()),
                         "dm_t": t, "p_value": pv, "n_rows": len(p), "n_days": p["date"].nunique()})
    return pd.DataFrame(rows)


# ---------- T2 ----------------------------------------------------------------------------------
def t2_storm(panel: pd.DataFrame) -> pd.DataFrame:
    p = panel.dropna(subset=["actual", "point", "rule22"]).copy()
    threshold = p["actual"].quantile(0.95)
    p["big"] = p["actual"] > threshold
    rows = []
    for signal in ("point", "rule22"):
        p["flag"] = p.groupby("date")[signal].rank(pct=True) > 0.9

        def lift(frame):
            return frame.loc[frame["flag"], "big"].mean() / frame["big"].mean()

        boot = day_bootstrap(p[["date", "flag", "big"]], lift)
        rows.append({"signal": "M1 (HAR)" if signal == "point" else "22-day average",
                     "big_move_threshold": threshold, "base_rate": p["big"].mean(),
                     "rate_if_flagged": p.loc[p["flag"], "big"].mean(),
                     "rate_bottom_half": p.loc[p.groupby("date")[signal].rank(pct=True) <= 0.5, "big"].mean(),
                     "lift": lift(p), "lift_ci_low": np.quantile(boot, 0.025),
                     "lift_ci_high": np.quantile(boot, 0.975), "n_rows": len(p)})
    # paired difference of lifts
    return pd.DataFrame(rows)


# ---------- T3 ----------------------------------------------------------------------------------
def kupiec(misses: int, n: int, rate: float) -> float:
    phat = misses / n
    if phat in (0, 1):
        return float("nan")
    lr = -2 * ((n - misses) * np.log(1 - rate) + misses * np.log(rate)
               - (n - misses) * np.log(1 - phat) - misses * np.log(phat))
    return float(stats.chi2.sf(lr, 1))


def t3_ranges(panel: pd.DataFrame) -> pd.DataFrame:
    metrics = pd.read_csv(RESULTS / "m1_results.csv")
    har = metrics.loc[metrics["model"].eq("HAR")]
    rows = []
    for h, g in har.groupby("horizon"):
        bounded = g["unbounded_rate_adaptive"].fillna(0)
        rows.append({"horizon": h, "model": "HAR", "standard_coverage": g["coverage_90"].mean(),
                     "adaptive_coverage": g["coverage_90_adaptive"].mean(),
                     "adaptive_unbounded_share": bounded.mean(),
                     "standard_width": g["avg_width"].mean(), "adaptive_width": g["avg_width_adaptive"].mean(),
                     "tickers_with_adaptive": int(g["coverage_90_adaptive"].notna().sum())})
    out = pd.DataFrame(rows)
    p = panel.dropna(subset=["actual", "hi"])
    misses, n = int((p["actual"] > p["hi"]).sum()), len(p)
    out.attrs["top_miss"] = {"misses": misses, "n": n, "rate": misses / n, "kupiec_p": kupiec(misses, n, 0.05)}
    return out


# ---------- T4/T5 -------------------------------------------------------------------------------
def ratio_test(p: pd.DataFrame, flag: str) -> dict:
    p = p.dropna(subset=["ratio"])
    observed = p.loc[p[flag], "ratio"].mean() / p.loc[~p[flag], "ratio"].mean()
    count = 0
    flags = p[flag].to_numpy()
    ratio = p["ratio"].to_numpy()
    tickers = p["ticker"].to_numpy()
    for _ in range(RESAMPLES):
        shuffled = flags.copy()
        for t in np.unique(tickers):        # shuffle within stock: keeps each stock's event count
            idx = np.flatnonzero(tickers == t)
            shuffled[idx] = RNG.permutation(flags[idx])
        stat = ratio[shuffled].mean() / ratio[~shuffled].mean()
        count += stat >= observed
    return {"events": int(p[flag].sum()), "rows": len(p),
            "mean_ratio_event": p.loc[p[flag], "ratio"].mean(),
            "mean_ratio_other": p.loc[~p[flag], "ratio"].mean(),
            "ratio_of_ratios": observed, "p_value": (count + 1) / (RESAMPLES + 1),
            "share_above_top_event": (p.loc[p[flag], "actual"] > p.loc[p[flag], "hi"]).mean(),
            "share_above_top_other": (p.loc[~p[flag], "actual"] > p.loc[~p[flag], "hi"]).mean()}


def t4_dividends(panel: pd.DataFrame) -> pd.DataFrame:
    """Ex-dividend sessions: is the move bigger than forecast, and does a known-yield correction help?

    An ex-date maps to the first test session on or after it, at most 7 calendar days later.
    Yahoo yields above 20% of price are treated as data errors (unadjusted amount vs adjusted price).
    """
    p = panel.dropna(subset=["actual", "point", "target_date"]).copy()
    p["ratio"] = p["actual"] / p["point"]
    p["ex_div"] = False
    p["yield"] = 0.0
    first = p["target_date"].min()
    for ticker, g in p.groupby("ticker"):
        path = ROOT / "actions" / f"{ticker}_CA.csv"
        if not path.exists():
            continue
        a = pd.read_csv(path)
        a = a.loc[a["Dividends"].gt(0)]
        prices, _ = prepare_prices(load_clean(f"{ticker}.CA"))
        sessions = pd.DatetimeIndex(sorted(g["target_date"].unique()))
        for day, amount in zip(pd.to_datetime(a["date"].astype(str).str[:10]), a["Dividends"]):
            i = sessions.searchsorted(day)
            if day < first or i >= len(sessions) or (sessions[i] - day).days > 7:
                continue
            row = g.index[g["target_date"].eq(sessions[i])][0]
            p.loc[row, "ex_div"] = True
            p.loc[row, "yield"] = amount / prices["Price"].loc[p.loc[row, "date"]]
    result = {"test": "T4 ex-dividend session", **ratio_test(p, "ex_div")}
    events = p.loc[p["ex_div"] & p["yield"].le(0.20)]
    fixed = events["point"] + events["yield"]
    d = (fixed - events["actual"]) ** 2 - (events["point"] - events["actual"]) ** 2
    result.update(plausible_events=len(events),
                  mse_har_on_events=float(((events["point"] - events["actual"]) ** 2).mean()),
                  mse_with_yield=float((d + (events["point"] - events["actual"]) ** 2).mean()),
                  share_improved=float((d < 0).mean()),
                  wilcoxon_p=float(stats.wilcoxon(d).pvalue) if len(d) > 10 else float("nan"))
    p.loc[p["ex_div"], ["ticker", "date", "target_date", "actual", "point", "yield"]].to_csv(
        OUT / "t4_dividend_events.csv", index=False)
    return pd.DataFrame([result])


def load_gdelt(directory: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(directory.glob("*_*.json")):
        ticker = f.stem.split("_")[0]
        data = json.loads(f.read_text())
        for item in (data.get("timeline") or [{"data": []}])[0]["data"]:
            rows.append((ticker, pd.Timestamp(item["date"][:8]), item["value"]))
    news = pd.DataFrame(rows, columns=["ticker", "day", "count"]).drop_duplicates(["ticker", "day"])
    news = news.sort_values(["ticker", "day"])
    trailing = news.groupby("ticker")["count"].transform(lambda s: s.shift(1).rolling(60, min_periods=30).mean())
    news["spike"] = (news["count"] >= 3) & (news["count"] >= 3 * trailing.clip(lower=1 / 3))
    return news


def t5_news(panel: pd.DataFrame, news: pd.DataFrame) -> pd.DataFrame:
    p = panel.dropna(subset=["actual", "point", "target_date"]).copy()
    p["ratio"] = p["actual"] / p["point"]
    spikes = set(map(tuple, news.loc[news["spike"], ["ticker", "day"]].to_numpy()))
    covered = set(news["ticker"])
    p = p.loc[p["ticker"].isin(covered)].copy()

    def any_spike(ticker, start, end):
        return any((ticker, d) in spikes for d in pd.date_range(start, end))

    # T5a: spike on the target session's day or the non-session days just before it (after origin)
    p["news_gap"] = [any_spike(t, o + pd.Timedelta(days=1), d) for t, o, d in zip(p["ticker"], p["date"], p["target_date"])]
    # T5b: spike known by the origin's day end (origin day or day before)
    p["news_known"] = [any_spike(t, o - pd.Timedelta(days=1), o) for t, o in zip(p["ticker"], p["date"])]
    rows = [{"test": "T5a news on target day (gap)", **ratio_test(p, "news_gap")},
            {"test": "T5a' news known at origin", **ratio_test(p, "news_known")}]
    # T5b: fit multiplier on 2022-2023, test on 2024+
    fit = p.loc[p["date"] < "2024-01-01"]
    test = p.loc[p["date"] >= "2024-01-01"].copy()
    m_spike = fit.loc[fit["news_known"], "ratio"].mean() / fit["ratio"].mean() if fit["news_known"].any() else 1.0
    m_rest = fit.loc[~fit["news_known"], "ratio"].mean() / fit["ratio"].mean()
    test["adjusted"] = test["point"] * np.where(test["news_known"], m_spike, m_rest)
    test["l_har"] = (test["point"] - test["actual"]) ** 2
    test["l_adj"] = (test["adjusted"] - test["actual"]) ** 2
    t, pv = newey_west_dm(daily_mean(test, "l_adj") - daily_mean(test, "l_har"))
    rows.append({"test": "T5b news multiplier out of sample (2024+)", "events": int(test["news_known"].sum()),
                 "rows": len(test), "multiplier_spike": m_spike, "multiplier_rest": m_rest,
                 "mse_change_pct": 100 * (test["l_adj"].mean() / test["l_har"].mean() - 1),
                 "dm_t": t, "p_value": pv})
    return pd.DataFrame(rows)


# ---------- portfolio (risk only, no return claims) ----------------------------------------------
def portfolio(panel: pd.DataFrame) -> pd.DataFrame:
    p = panel.dropna(subset=["ret_next", "point", "rule22"])
    r = p.pivot(index="date", columns="ticker", values="ret_next")
    out = {}
    for name, w in (("Equal weight", r.notna().astype(float)),
                    ("Inverse M1 forecast", 1 / p.pivot(index="date", columns="ticker", values="point")),
                    ("Inverse 22-day average", 1 / p.pivot(index="date", columns="ticker", values="rule22"))):
        w = w.where(r.notna())
        w = w.div(w.sum(axis=1), axis=0)
        daily = (w * r).sum(axis=1)
        equity = (1 + daily).cumprod()
        out[name] = {"annual_volatility": daily.std() * np.sqrt(252),
                     "max_drawdown": (equity / equity.cummax() - 1).min(),
                     "worst_day": daily.min(), "worst_1pct_day": daily.quantile(0.01),
                     "turnover_per_day": w.diff().abs().sum(axis=1).mean() / 2}
    return pd.DataFrame(out).T


# ---------- T6 live -----------------------------------------------------------------------------
def t6_live(panel: pd.DataFrame) -> pd.DataFrame:
    """Forecasts from results/live/ledger.csv (append-only, committed before the outcome)."""
    ledger = RESULTS / "live" / "ledger.csv"
    if not ledger.exists():
        return pd.DataFrame()
    live = pd.read_csv(ledger, parse_dates=["origin"])
    if "on_time" in live:                         # issued after the outcome: excluded
        live = live.loc[live["on_time"].astype(str).str.lower().eq("true")]
    live["ticker"] = live["ticker"].str.replace(".CA", "", regex=False)
    h1 = panel[["ticker", "date", "actual"]].rename(columns={"date": "origin"}).assign(horizon=1)
    live = live.merge(h1, on=["ticker", "origin", "horizon"], how="left")
    live["inside_adaptive"] = live["actual"].between(live["lo_adaptive"], live["hi_adaptive"])
    return live


# ---------- report ------------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gdelt", type=Path, default=None)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    panel = load_panel(1)
    t1, t2, t3 = t1_simple_rule(panel), t2_storm(panel), t3_ranges(panel)
    t4 = t4_dividends(panel)
    t5 = t5_news(panel, load_gdelt(args.gdelt)) if args.gdelt else pd.DataFrame()
    port, live = portfolio(panel), t6_live(panel)
    for name, frame in (("t1_vs_simple_rule", t1), ("t2_storm_warning", t2), ("t3_ranges", t3),
                        ("t4_dividends", t4), ("t5_news", t5), ("portfolio_risk", port), ("t6_live", live)):
        frame.to_csv(OUT / f"{name}.csv", index=name == "portfolio_risk")
    summary = {"period": [str(panel["date"].min().date()), str(panel["date"].max().date())],
               "stocks": int(panel["ticker"].nunique()), "rows_h1": int(panel["actual"].notna().sum()),
               "top_miss": t3.attrs["top_miss"]}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    pd.set_option("display.width", 200)
    print(json.dumps(summary, indent=2, default=str))
    for name, frame in (("T1", t1), ("T2", t2), ("T3", t3), ("T4", t4), ("T5", t5), ("Portfolio", port)):
        print(f"\n== {name}\n{frame.round(4).to_string()}")
    ok = live.dropna(subset=["actual"]) if not live.empty else live
    print(f"\n== T6 live ledger: {len(live)} forecasts published, {len(ok)} with a known outcome")


if __name__ == "__main__":
    main()
