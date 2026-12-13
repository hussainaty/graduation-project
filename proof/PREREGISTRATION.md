# Pre-registered tests (written 13 Dec 2026, before running them)

These tests decide what we claim. Each runs once on the held-out period, 2 Jan 2022 to the latest
date. The tests use the HAR forecasts in `results/forecasts_*.csv`. In those files, `date` is the
**origin**: the forecast is made at that day's close, and for horizon 1 the move lands on the next
session.

Every test is pooled over 28 stocks. P-values come from 2,000 resamples of whole trading days, which
keeps the cross-stock correlation of each day intact.

## T1. Does the model beat a simple rule?
- **Rule:** the average absolute daily move over the last 22 sessions, using data up to the origin only.
- **Metric:** MSE and MAE of the h=1 move size.
- **Test:** Diebold-Mariano test on the daily cross-sectional mean loss, Newey-West lag 5.
- **Claim if:** HAR is lower on both metrics with p < 0.05. Otherwise we report a tie.

## T2. Storm warning
- **Flag:** each day, the top 10% of stocks by forecast risk.
- **Big move:** a next-day absolute move above the 95th percentile of all moves in the test period.
- **Metric:** lift = P(big move | flagged) / P(big move).
- **Claim if:** the 95% bootstrap interval of the lift is entirely above 1.5.
- **Also reported:** the same lift for the 22-day-average rule.

## T3. Ranges
- **Standard and adaptive 90% ranges:** coverage is read from `results/m1_results.csv`.
- **Top of the range:** the share of days the move is above `hi` (target 5%), with a Kupiec
  likelihood-ratio test.
- **Claim "keeps its promise" only if:** coverage is within 88-92%.

## T4. Scheduled events (usable before they happen)
- **Event:** a stock's ex-dividend dates, from Yahoo `actions/*.csv`.
- **Target day:** the session the event falls on, so the origin is the session before.
- **Metric:** ratio = actual / forecast on event target days, against all other target days.
- **Claim if:** the mean ratio on event days is at least 1.2x the non-event mean and the
  permutation p < 0.05.

## T5. News (shows whether a gap exists for M2)
- **News count:** GDELT daily article count for the company's name, 2017 onward.
- **Spike day:** a calendar day whose count is at least 3 and at least 3x the trailing 60-day mean.
- **T5a, the gap:** is the ratio actual / forecast higher on target sessions whose calendar day (or
  the non-trading days just before it) has a spike? Same pass rule as T4.
- **T5b, usable signal:** use a spike on the origin's calendar day or the day before. That news was
  published by the origin day's end, and the move lands on the next session.
  - Fit one multiplier per group (spike vs no spike) on 2022-2023, then test on 2024 onward.
  - Claim if out-of-sample MSE falls with Diebold-Mariano p < 0.05.
  - If T5a passes but T5b fails: "news explains misses, but a usable news signal needs better data (M2)".

## T6. Live track record
Forecasts committed to GitHub by the daily job after 1 Dec 2026 (commit 8516660). For each commit,
take the forecasts for the latest origin and check them against the moves realised later. This is
reported as a count and as coverage. The sample is too short for any significance claim.

## What we will NOT claim
- **Returns.** Returns in nominal EGP over 2022-2026 include the devaluations. The stock list is
  today's EGX30, so it has survivorship bias, and there are no trading costs. We report only relative
  drawdown and volatility.
- **Any result that fails the rule above.** It is reported as a failure.

## Amendments after the first run (13 Dec 2026), recorded honestly
1. **T4 date-matching bug.** The first run mapped every pre-2022 dividend to the first test session.
   Now an ex-date counts only when a test session falls on it or within 7 days after it. The pass
   rule is unchanged.
2. **T4 yield correction is exploratory, not pre-registered.** It adds the known dividend yield to the
   forecast on ex-dates, and was added after seeing T4.
3. **T6 had no data to run on.** The old pipeline never stored forward forecasts, only forecasts whose
   outcome was already known. `results/live/ledger.csv` now records them, appending only, from
   13 Dec 2026. T6 is scored from that file as outcomes arrive.
4. **T5 data access.** The GDELT API returned HTTP 429 (rate limit) for most requests. Any tickers
   missing from the news data are listed in `results/t5_news.csv`.
5. **T1 and T2 were explored before this file existed.** An earlier quick script had already
   computed the storm lift (about 2x) and the near-tie with the 22-day average before these rules
   were written. The T2 threshold of 1.5 was therefore set knowing the rough answer. Only T3 to T6
   were set blind.
6. **Live ledger timing.** Yahoo posts EGX daily bars about 20 to 43 hours after the close, and GitHub
   delays scheduled runs. A ledger row counts as live only if it was issued before its next session
   closed (14:30 Cairo, summer time included). Late rows are kept, flagged and excluded from scoring.
