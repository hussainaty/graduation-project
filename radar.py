"""Market-wide views for the Streamlit demo. Read committed result files only: fast, and works offline."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
LEDGER = RESULTS / "live" / "ledger.csv"
PROOF = ROOT / "proof" / "results"
FLAG_SHARE = 0.10          # top 10% of stocks by forecast risk each day = storm flag (pre-registered T2)

NAMES = {
    "ABUK": "Abu Qir Fertilizers", "ADIB": "Abu Dhabi Islamic Bank Egypt", "ALCN": "Alexandria Containers",
    "AMOC": "Alexandria Mineral Oils", "BTFH": "Beltone Holding", "CCAP": "Qalaa Holdings",
    "CLHO": "Cleopatra Hospitals", "COMI": "Commercial International Bank", "EAST": "Eastern Company",
    "EFID": "Edita Food", "EGAL": "Egypt Aluminum", "EMFD": "Emaar Misr", "ETEL": "Telecom Egypt",
    "FWRY": "Fawry", "GBCO": "GB Corp", "HELI": "Heliopolis Housing", "HRHO": "EFG Holding",
    "ISPH": "Ibnsina Pharma", "JUFO": "Juhayna Food", "MCQE": "Misr Cement Qena", "MFPC": "Misr Fertilizers (MOPCO)",
    "ORHD": "Orascom Development", "PHDC": "Palm Hills", "RAYA": "Raya Holding", "RMDA": "Rameda Pharma",
    "SKPC": "Sidi Kerir Petrochemicals", "SWDY": "Elsewedy Electric", "TMGH": "Talaat Moustafa Group",
}


def load_backtest() -> pd.DataFrame:
    frames = []
    for path in sorted(RESULTS.glob("forecasts_*_CA.csv")):
        frame = pd.read_csv(path, parse_dates=["date"])
        if not frame.empty:
            frames.append(frame.assign(ticker=path.stem.replace("forecasts_", "").replace("_CA", "")))
    return pd.concat(frames, ignore_index=True)


def load_ledger() -> pd.DataFrame:
    if not LEDGER.exists():
        return pd.DataFrame()
    ledger = pd.read_csv(LEDGER, parse_dates=["origin"])
    ledger["ticker"] = ledger["ticker"].str.replace(".CA", "", regex=False)
    return ledger


def score_ledger(ledger: pd.DataFrame, backtest: pd.DataFrame) -> pd.DataFrame:
    """Join published forecasts to the moves realised afterwards (from the refreshed backtest files)."""
    if ledger.empty:
        return ledger
    realised = backtest[["ticker", "date", "horizon", "actual"]].rename(columns={"date": "origin"})
    scored = ledger.merge(realised, on=["ticker", "origin", "horizon"], how="left")
    scored["inside_adaptive"] = scored["actual"].between(scored["lo_adaptive"], scored["hi_adaptive"])
    scored["inside_standard"] = scored["actual"].between(scored["lo"], scored["hi"])
    if "on_time" in scored:                      # late rows were issued after their outcome: never scored
        scored = scored.loc[scored["on_time"].astype(str).str.lower().eq("true")]
    return scored


def flag(frame: pd.DataFrame, by: str = "point") -> pd.Series:
    return frame.groupby("origin" if "origin" in frame else "date")[by].rank(pct=True, ascending=True) > 1 - FLAG_SHARE


def market_radar() -> None:
    import plotly.express as px
    import streamlit as st

    ledger, backtest = load_ledger(), load_backtest()
    if ledger.empty:
        st.warning("No published forecasts yet. Run `python m1_har.py` once to create results/live/ledger.csv.")
        return
    latest = ledger.loc[ledger["origin"].eq(ledger["origin"].max())]
    day = latest.pivot_table(index="ticker", columns="horizon", values="point")
    upper = latest.loc[latest["horizon"].eq(1)].set_index("ticker")["hi_adaptive"]
    # each stock's own normal: median 1-day forecast over the last 250 sessions of the backtest
    h1 = backtest.loc[backtest["horizon"].eq(1)]
    recent = h1.loc[h1["date"] >= h1["date"].max() - pd.Timedelta(days=365)]
    normal = recent.groupby("ticker")["point"].median()
    table = pd.DataFrame({
        "Company": day.index.map(NAMES),
        "Next session: expected move": day[1],
        "Bad-day size (90% range top)": upper.reindex(day.index),
        "Next 5 sessions": day.get(5),
        "Next 20 sessions": day.get(20),
        "vs its normal": day[1] / normal.reindex(day.index),
    }).sort_values("Next session: expected move", ascending=False)
    flagged = table.index[: max(1, int(np.ceil(len(table) * FLAG_SHARE)))]
    table.insert(0, "Storm flag", np.where(table.index.isin(flagged), "STORM", ""))

    market_now = day[1].mean()
    history = h1.groupby("date")["point"].mean()
    percentile = (history < market_now).mean()
    weather = "Stormy" if percentile > 0.8 else "Calm" if percentile < 0.2 else "Normal"
    issued = latest["issued_utc"].iloc[0]
    a, b, c, d = st.columns(4)
    a.metric("Forecast for the session after", f"{latest['origin'].max():%a %d %b %Y}")
    b.metric("Market weather", weather, f"{percentile:.0%} of days since 2022 were calmer", delta_color="off")
    c.metric("Average expected move", f"{market_now:.2%}")
    d.metric("Published (UTC)", issued.replace("T", " ").replace("Z", ""))
    st.caption("Forecasts are written to results/live/ledger.csv and committed to GitHub before the session opens. "
               "Rows are never edited afterwards: the git history is the proof of when each forecast was made.")

    pct = {col: "{:.2%}" for col in table.columns if col not in ("Company", "Storm flag", "vs its normal")}
    styled = table.style.format(pct | {"vs its normal": "{:.2f}x"}).apply(
        lambda row: ["background-color: rgba(222,133,51,0.25)" if row["Storm flag"] else "" for _ in row], axis=1)
    st.dataframe(styled, width="stretch", height=min(40 + 35 * len(table), 1050))

    st.subheader("Market weather since 2022")
    st.caption("Average expected next-session move across the 28 stocks. Higher = riskier market.")
    fig = px.area(history.rename("expected move").reset_index(), x="date", y="expected move")
    fig.update_layout(yaxis_tickformat=".1%", margin={"t": 10}, xaxis_title=None, yaxis_title=None, height=260)
    st.plotly_chart(fig, width="stretch")


def replay() -> None:
    import streamlit as st

    backtest = load_backtest()
    h1 = backtest.loc[backtest["horizon"].eq(1)].dropna(subset=["actual"]).copy()
    big = h1["actual"].quantile(0.95)
    counts = h1.groupby("date")["actual"].size()
    market = h1.groupby("date")["actual"].mean().loc[counts >= 20]     # skip half-empty holiday sessions
    st.write("Pick any day since 2022. The table shows what the model said **at that day's close**, "
             "and what actually happened in the next session. The model never saw these days in training.")
    stormiest = market.nlargest(8).index
    left, right = st.columns([1, 2])
    choice = left.radio("Forecasts made just before the 8 wildest sessions since 2022 (date = forecast day)",
                         ["Choose a date"] + [f"{d:%d %b %Y}" for d in stormiest])
    dates = sorted(h1["date"].unique())
    if choice == "Choose a date":
        picked = right.date_input("Forecast made at the close of", value=pd.Timestamp(dates[-1]),
                                  min_value=pd.Timestamp(dates[0]), max_value=pd.Timestamp(dates[-1]))
        picked = pd.Timestamp(picked)
        picked = max(d for d in dates if d <= picked)
    else:
        picked = pd.Timestamp(pd.to_datetime(choice, format="%d %b %Y"))
    day = h1.loc[h1["date"].eq(picked)].copy()
    day["Storm flag"] = day["point"].rank(pct=True) > 1 - FLAG_SHARE
    day["Big move?"] = day["actual"] > big
    day["Inside 90% range?"] = day["actual"].between(day["lo_adaptive"], day["hi_adaptive"]) \
        if "lo_adaptive" in day else day["actual"].between(day["lo"], day["hi"])
    day = day.sort_values("point", ascending=False)
    flagged, rest = day.loc[day["Storm flag"]], day.loc[~day["Storm flag"]]
    a, b, c = st.columns(3)
    a.metric("Flagged stocks: average next move", f"{flagged['actual'].mean():.2%}")
    b.metric("Other stocks: average next move", f"{rest['actual'].mean():.2%}")
    c.metric("Stocks inside their 90% range", f"{day['Inside 90% range?'].mean():.0%}")
    show = pd.DataFrame({
        "Company": day["ticker"].map(NAMES), "Storm flag": np.where(day["Storm flag"], "STORM", ""),
        "Forecast move": day["point"], "Actual next move": day["actual"],
        "Big move (top 5%)": np.where(day["Big move?"], "YES", ""),
        "Inside range": np.where(day["Inside 90% range?"], "yes", "MISSED"),
    }).set_index(day["ticker"])
    st.dataframe(show.style.format({"Forecast move": "{:.2%}", "Actual next move": "{:.2%}"}), width="stretch",
                 height=min(40 + 35 * len(show), 1050))
    st.caption(f"Big move = above {big:.2%}, the top 5% of all next-session moves since 2022. "
               "Single days are anecdotes: the Track record tab has the statistics over 1,163 days.")


def track_record() -> None:
    import streamlit as st

    st.subheader("1. Live forecasts (published before the outcome)")
    ledger = load_ledger()
    scored = score_ledger(ledger, load_backtest())
    if ledger.empty:
        st.info("The live ledger starts with the first daily GitHub run after this code is pushed.")
    else:
        done = scored.dropna(subset=["actual"])
        a, b, c, d = st.columns(4)
        a.metric("Forecasts published", f"{len(ledger):,}")
        b.metric("Issued before their outcome", f"{len(scored):,}")
        c.metric("Outcomes known so far", f"{len(done):,}")
        d.metric("Inside adaptive 90% range", f"{done['inside_adaptive'].mean():.0%}" if len(done) else "pending")
        st.caption(f"Ledger started {ledger['origin'].min():%d %b %Y}. Only forecasts issued before their session "
                   "closed are scored. Free Yahoo data for EGX arrives about a day late, so many rows are late; "
                   "a timely data feed would fix that.")

    st.subheader("2. Held-out test, 2 Jan 2022 to today (pre-registered tests)")
    if not PROOF.exists():
        st.info("Run `python -m proof.m1_proof` to produce the test results.")
        return
    t1 = pd.read_csv(PROOF / "t1_vs_simple_rule.csv")
    t2 = pd.read_csv(PROOF / "t2_storm_warning.csv")
    t4 = pd.read_csv(PROOF / "t4_dividends.csv")
    rule = t1.loc[t1["rival"].eq("rule22")].set_index("loss")
    naive = t1.loc[t1["rival"].eq("naive")].set_index("loss")
    m1 = t2.set_index("signal")
    rows = [
        ("Beats 'yesterday's move' (MSE)", f"{naive.loc['MSE', 'har_better_by_pct']:.0f}% lower error",
         f"p = {naive.loc['MSE', 'p_value']:.1g}"),
        ("Beats '22-day average' rule (MSE)", f"{rule.loc['MSE', 'har_better_by_pct']:.1f}% lower error",
         f"p = {rule.loc['MSE', 'p_value']:.1g}"),
        ("Storm flag: chance of a big move", f"{m1.loc['M1 (HAR)', 'rate_if_flagged']:.1%} vs {m1.loc['M1 (HAR)', 'base_rate']:.0%} normal",
         f"lift {m1.loc['M1 (HAR)', 'lift']:.2f}x (95% CI {m1.loc['M1 (HAR)', 'lift_ci_low']:.2f}-{m1.loc['M1 (HAR)', 'lift_ci_high']:.2f})"),
        ("Same flag from the 22-day rule", f"{m1.loc['22-day average', 'rate_if_flagged']:.1%}",
         f"lift {m1.loc['22-day average', 'lift']:.2f}x"),
        ("Ex-dividend days: move vs forecast", f"{t4['ratio_of_ratios'].iloc[0]:.1f}x bigger than other days",
         f"p = {t4['p_value'].iloc[0]:.1g}, {int(t4['events'].iloc[0])} events"),
    ]
    st.table(pd.DataFrame(rows, columns=["Test", "Result", "Evidence"]).set_index("Test"))
    news = PROOF / "t5_news.csv"
    if news.exists() and news.stat().st_size > 5:
        t5 = pd.read_csv(news)
        st.markdown("**News (GDELT article counts)**")
        st.dataframe(t5.round(4), width="stretch")
    st.caption("Not claimed: profits. 2022-2026 EGX returns in EGP include devaluations, the stock list is today's "
               "EGX30 (survivorship bias) and there are no trading costs.")
