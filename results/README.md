# M1 results

The backtest forecasts absolute cleaned-close log returns for 1, 5, and 20 retained sessions.
Models are ranked per ticker under two losses. MAE is minimised by the median move and RMSE by the mean move, so a forecast that sits low can win on MAE and lose on RMSE. Rank 1 is best.
Diebold–Mariano counts compare each model with HAR on absolute and on squared errors, with a two-sided 5% threshold and Newey–West variance with h−1 lags. The p-values are unadjusted for multiple comparisons. Bias is mean forecast divided by mean actual move (1.00 = right level).

Every point forecast is kept between a causal floor (10% of the trailing 22-session mean move, times sqrt(h)) and cap (largest h-session move in the past 1,000 sessions). Floor and cap shares above 5% are flagged below.

> **TTM caveat.** TTM r2 is pretrained by IBM on public time series and its pretraining data may overlap the 2022+ test years (Brini 2026 uses a 2024-01-01 contamination split), so its test scores may be flattered. TTM reads 512 sessions of context, and its level is rescaled on pre-2022 calibration rows because it forecasts log moves.

## Model rankings

| Sessions | Model | Avg. MAE rank | Avg. RMSE rank | Mean MAE | Bias | Tickers | DM wins/losses vs HAR (abs) | DM wins/losses vs HAR (squared) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | HAR | 2.93 | 5.04 | 1.32% | 0.94 | 28 | 0/0 | 0/0 |
| 1 | LHAR | 3.39 | 5.04 | 1.32% | 0.94 | 28 | 0/3 | 0/2 |
| 1 | HAR-X | 4.75 | 4.54 | 1.33% | 0.95 | 28 | 0/10 | 1/2 |
| 1 | HAR-RV | 5.71 | 10.04 | 1.33% | 0.93 | 28 | 2/9 | 0/10 |
| 1 | Combo Ridge | 6.25 | 10.18 | 1.34% | 0.91 | 28 | 5/11 | 0/13 |
| 1 | Combo Inv-MSE | 6.32 | 4.86 | 1.34% | 0.98 | 28 | 0/19 | 2/1 |
| 1 | Combo Equal | 7.14 | 5.39 | 1.34% | 0.98 | 28 | 0/20 | 2/2 |
| 1 | HAR-GARCH | 7.43 | 7.86 | 1.34% | 0.96 | 28 | 0/17 | 0/8 |
| 1 | Log-HAR | 8.75 | 8.18 | 1.43% | 1.08 | 28 | 1/16 | 5/12 |
| 1 | HAR-RANGE | 10.04 | 13.00 | 1.37% | 0.99 | 28 | 0/18 | 0/17 |
| 1 | Naive | 10.71 | 8.79 | 1.37% | 1.00 | 28 | 0/21 | 0/9 |
| 1 | EGARCH | 11.07 | 6.89 | 1.39% | 1.06 | 28 | 0/26 | 0/6 |
| 1 | TTM+Log-HAR | 11.30 | 12.37 | 1.43% | 1.04 | 27 | 0/23 | 0/20 |
| 1 | GJR-GARCH | 12.54 | 9.11 | 1.40% | 1.07 | 28 | 0/26 | 2/10 |
| 1 | GARCH | 12.96 | 9.11 | 1.40% | 1.08 | 28 | 0/28 | 0/12 |
| 1 | TTM | 14.52 | 15.52 | 1.48% | 1.00 | 27 | 0/27 | 0/27 |
| 5 | HAR | 5.86 | 5.11 | 3.15% | 0.98 | 28 | 0/0 | 0/0 |
| 5 | Naive | 6.21 | 9.18 | 3.13% | 0.93 | 28 | 5/3 | 0/6 |
| 5 | LHAR | 6.32 | 5.68 | 3.15% | 0.98 | 28 | 1/5 | 1/4 |
| 5 | EGARCH | 6.43 | 6.54 | 3.17% | 1.00 | 28 | 9/10 | 3/5 |
| 5 | Combo Inv-MSE | 6.89 | 5.75 | 3.16% | 1.00 | 28 | 9/8 | 3/5 |
| 5 | Combo Equal | 7.43 | 6.18 | 3.17% | 1.00 | 28 | 8/8 | 3/5 |
| 5 | HAR-RV | 7.89 | 8.86 | 3.17% | 0.98 | 28 | 2/7 | 1/11 |
| 5 | HAR-X | 8.32 | 6.21 | 3.17% | 1.00 | 28 | 0/5 | 0/6 |
| 5 | GJR-GARCH | 8.61 | 9.21 | 3.21% | 1.02 | 28 | 6/15 | 1/7 |
| 5 | Log-HAR | 8.96 | 6.21 | 3.22% | 1.03 | 28 | 2/10 | 2/3 |
| 5 | GARCH | 9.07 | 9.50 | 3.22% | 1.02 | 28 | 5/16 | 1/8 |
| 5 | TTM+Log-HAR | 9.07 | 9.04 | 3.30% | 1.05 | 27 | 7/15 | 1/11 |
| 5 | Combo Ridge | 10.71 | 11.64 | 3.34% | 0.96 | 28 | 2/13 | 0/15 |
| 5 | HAR-RANGE | 10.82 | 11.54 | 3.28% | 1.02 | 28 | 1/15 | 0/15 |
| 5 | HAR-GARCH | 10.96 | 10.93 | 3.28% | 1.03 | 28 | 2/16 | 0/14 |
| 5 | TTM | 12.07 | 14.15 | 3.54% | 1.06 | 27 | 0/16 | 0/20 |
| 20 | EGARCH | 4.79 | 5.18 | 6.50% | 0.96 | 28 | 7/4 | 8/0 |
| 20 | Combo Inv-MSE | 7.00 | 5.50 | 6.63% | 0.99 | 28 | 7/2 | 5/1 |
| 20 | GARCH | 7.04 | 6.50 | 6.69% | 1.01 | 28 | 8/5 | 8/3 |
| 20 | GJR-GARCH | 7.14 | 6.75 | 6.69% | 1.01 | 28 | 6/5 | 8/3 |
| 20 | Naive | 7.68 | 10.93 | 6.54% | 0.89 | 28 | 5/1 | 0/6 |
| 20 | Combo Equal | 7.68 | 6.25 | 6.64% | 0.99 | 28 | 7/3 | 5/2 |
| 20 | Log-HAR | 7.89 | 6.89 | 6.69% | 0.99 | 28 | 1/3 | 3/2 |
| 20 | HAR | 8.00 | 7.25 | 6.67% | 0.98 | 28 | 0/0 | 0/0 |
| 20 | LHAR | 8.25 | 7.50 | 6.67% | 0.98 | 28 | 2/4 | 2/5 |
| 20 | TTM+Log-HAR | 8.37 | 7.74 | 6.90% | 1.04 | 27 | 6/7 | 2/6 |
| 20 | HAR-RV | 8.82 | 9.11 | 6.70% | 0.98 | 28 | 3/2 | 4/3 |
| 20 | HAR-X | 8.89 | 8.79 | 6.69% | 0.98 | 28 | 0/5 | 0/6 |
| 20 | Combo Ridge | 10.43 | 11.39 | 7.19% | 0.99 | 28 | 1/6 | 0/11 |
| 20 | TTM | 10.44 | 11.56 | 7.58% | 1.09 | 27 | 2/11 | 0/12 |
| 20 | HAR-GARCH | 11.50 | 11.89 | 6.93% | 0.98 | 28 | 2/14 | 0/14 |
| 20 | HAR-RANGE | 11.64 | 12.36 | 6.92% | 0.98 | 28 | 2/11 | 1/9 |

## What performed best

- 1 session: the losses disagree. HAR ranks first under MAE (2.93, bias 0.94); HAR-X ranks first under RMSE (4.54, bias 0.95). No single winner is claimed.
- 5 sessions: HAR ranks first under both MAE (5.86) and RMSE (5.11).
- 20 sessions: EGARCH ranks first under both MAE (4.79) and RMSE (5.18).
- No model sits at the floor or cap more than 5% of the time.

## Adaptive coverage

Each ticker and horizon chooses an individual model and a combination using pre-2022 validation MAE. The rows below compare both intervals on the same forecasts. TTM models are reported separately when available.
Adaptive updates use gamma 0.005 after the h-session outcome is observed.

| Sessions | Selected model type | Tickers | Standard coverage | Adaptive coverage | Unbounded adaptive share |
|---:|---|---:|---:|---:|---:|
| 1 | Combination | 28 | 85.1% | 90.1% | 0.2% |
| 1 | HAR (published) | 28 | 85.6% | 90.0% | 0.1% |
| 1 | Individual | 28 | 85.4% | 90.1% | 0.1% |
| 1 | TTM | 27 | 85.1% | 90.0% | 0.3% |
| 1 | TTM+Log-HAR | 27 | 85.2% | 90.1% | 0.1% |
| 5 | Combination | 28 | 84.9% | 90.1% | 2.6% |
| 5 | HAR (published) | 28 | 86.3% | 90.3% | 1.6% |
| 5 | Individual | 28 | 85.4% | 90.3% | 0.9% |
| 5 | TTM | 27 | 84.5% | 90.2% | 1.7% |
| 5 | TTM+Log-HAR | 27 | 85.2% | 90.3% | 1.4% |
| 20 | Combination | 28 | 82.4% | 90.0% | 14.5% |
| 20 | HAR (published) | 27 | 84.7% | 90.1% | 10.1% |
| 20 | Individual | 28 | 83.7% | 90.1% | 10.9% |
| 20 | TTM | 27 | 79.8% | 89.8% | 11.7% |
| 20 | TTM+Log-HAR | 27 | 81.9% | 90.0% | 10.6% |

Across selected ticker and horizon pairs, mean coverage changed from 84.5% to 90.1%. 79/168 pairs reached 90% adaptive coverage. Unbounded intervals cover every move and are included in both coverage and mean width.

## Data cleaning

M1 uses split-adjusted Close and keeps cash-dividend moves as price returns. Reversal detection and the placement of reported splits use nearby historical sessions, so this is a retrospective clean of the price history.
The cleaned CSVs and data_issues.csv provide the event dates, source, and reasons.

| Ticker | Source | Split adjustments | Unconfirmed candidates | Reversal rows nulled | Large moves retained |
|---|---|---:|---:|---:|---:|
| COMI.CA | yahoo_actions | 1 | 0 | 0 | 1 |
| HRHO.CA | yahoo_actions | 1 | 0 | 6 | 7 |
| TMGH.CA | yahoo_actions | 1 | 0 | 0 | 1 |
| CCAP.CA | yahoo_actions | 0 | 0 | 0 | 1 |
| ETEL.CA | yahoo_actions | 0 | 0 | 2 | 1 |
| AMOC.CA | yahoo_actions | 0 | 0 | 1 | 1 |
| EGAL.CA | yahoo_actions | 1 | 0 | 7 | 7 |
| BTFH.CA | yahoo_actions | 1 | 0 | 1 | 1 |
| GBCO.CA | yahoo_actions | 0 | 0 | 1 | 3 |
| HELI.CA | yahoo_actions | 1 | 0 | 1 | 6 |
| EFID.CA | yahoo_actions | 2 | 0 | 0 | 0 |
| ISPH.CA | yahoo_actions | 1 | 0 | 0 | 0 |
| ORHD.CA | yahoo_actions | 1 | 0 | 2 | 5 |
| RAYA.CA | yahoo_actions | 2 | 0 | 0 | 3 |
| PHDC.CA | yahoo_actions | 1 | 0 | 0 | 4 |
| SKPC.CA | yahoo_actions | 2 | 0 | 0 | 3 |
| ABUK.CA | yahoo_actions | 1 | 0 | 18 | 10 |
| EAST.CA | yahoo_actions | 1 | 0 | 31 | 7 |
| CLHO.CA | yahoo_actions | 0 | 0 | 0 | 0 |
| MFPC.CA | yahoo_actions | 1 | 0 | 1 | 1 |
| JUFO.CA | yahoo_actions | 2 | 0 | 0 | 0 |
| FWRY.CA | yahoo_actions | 0 | 0 | 0 | 0 |
| EMFD.CA | yahoo_actions | 0 | 0 | 0 | 0 |
| ADIB.CA | yahoo_actions | 1 | 0 | 47 | 7 |
| MCQE.CA | yahoo_actions | 0 | 0 | 26 | 10 |
| RMDA.CA | yahoo_actions | 1 | 0 | 0 | 0 |
| ALCN.CA | yahoo_actions | 1 | 0 | 0 | 7 |
| SWDY.CA | yahoo_actions | 1 | 0 | 5 | 1 |

### EAST.CA and ABUK.CA before and after

The baseline is the previous Yahoo Adj Close model. Maximum daily moves use retained sessions from 2013 onward. The comparison CSV gives MAE and observation counts for each horizon and captures Student-t nu before any Gaussian refit.

| Ticker | Max abs log return before | After | GARCH nu before → after | EGARCH nu before → after |
|---|---:|---:|---:|---:|
| ABUK.CA | 22.13% | 22.13% | 2.903 (Gaussian refit) → 2.839 (Gaussian refit) | 2.050 (Gaussian refit) → 2.050 (Gaussian refit) |
| EAST.CA | 40.68% | 14.50% | 2.505 (Gaussian refit) → 2.470 (Gaussian refit) | 2.050 (Gaussian refit) → 2.050 (Gaussian refit) |

| Ticker | Model | MAE before → after at 1 session | At 5 sessions | At 20 sessions |
|---|---|---:|---:|---:|
| ABUK.CA | EGARCH | 1.247% → 1.264% | 2.913% → 2.946% | 6.243% → 6.002% |
| ABUK.CA | GARCH | 1.259% → 1.274% | 2.968% → 3.000% | 6.343% → 6.071% |
| ABUK.CA | HAR | 1.184% → 1.194% | 2.832% → 2.878% | 6.748% → 6.469% |
| ABUK.CA | Log-HAR | 1.462% → 1.478% | 3.288% → 3.835% | 6.389% → 6.074% |
| EAST.CA | EGARCH | 1.417% → 1.310% | 3.132% → 2.737% | 6.096% → 5.346% |
| EAST.CA | GARCH | 1.478% → 1.317% | 3.376% → 2.745% | 7.286% → 5.386% |
| EAST.CA | HAR | 1.320% → 1.261% | 2.878% → 2.711% | 5.878% → 5.506% |
| EAST.CA | Log-HAR | 1.365% → 1.335% | 2.879% → 2.751% | 5.981% → 5.465% |

## TTM comparison

TTM uses the frozen IBM Granite checkpoint and a 512-session trailing window per origin. TTM+Log-HAR averages its point forecasts with Log-HAR. Each available model receives standard and adaptive ranges and a paired Diebold?Mariano comparison against HAR.
TTM models were scored where enough forecast and calibration history was available.

## Data and model notes

- Forecast CSVs retain the standard HAR backtest and the original six columns.
- A three-member combination uses HAR, LHAR, and HAR-RANGE when a GJR-GARCH forecast is unavailable.
- HARQ was skipped because daily OHLCV cannot estimate intraday quarticity. A single daily return to the fourth power simply squares the daily variance proxy.
- COMI.CA — Excluded 158 zero-volume rows since 2013-01-01.
- HRHO.CA — Excluded 182 zero-volume rows since 2013-01-01.
- TMGH.CA — Excluded 195 zero-volume rows since 2013-01-01.
- CCAP.CA — Excluded 180 zero-volume rows since 2013-01-01.
- ETEL.CA — Excluded 0 invalid dates, 0 duplicate dates, and 1 other invalid price or volume rows.
- ETEL.CA — Excluded 195 zero-volume rows since 2013-01-01.
- AMOC.CA — Excluded 184 zero-volume rows since 2013-01-01.
- EGAL.CA — Excluded 335 zero-volume rows since 2013-01-01.
- BTFH.CA — Excluded 0 invalid dates, 0 duplicate dates, and 1 other invalid price or volume rows.
- BTFH.CA — Excluded 455 zero-volume rows since 2013-01-01.
- GBCO.CA — Excluded 283 zero-volume rows since 2013-01-01.
- HELI.CA — Excluded 200 zero-volume rows since 2013-01-01.
- EFID.CA — Excluded 364 zero-volume rows since 2013-01-01.
- ISPH.CA — Excluded 96 zero-volume rows since 2013-01-01.
- ORHD.CA — Excluded 716 zero-volume rows since 2013-01-01.
- RAYA.CA — Excluded 636 zero-volume rows since 2013-01-01.
- PHDC.CA — Excluded 200 zero-volume rows since 2013-01-01.
- SKPC.CA — Excluded 160 zero-volume rows since 2013-01-01.
- ABUK.CA — Excluded 336 zero-volume rows since 2013-01-01.
- EAST.CA — Excluded 0 invalid dates, 0 duplicate dates, and 1 other invalid price or volume rows.
- EAST.CA — Excluded 294 zero-volume rows since 2013-01-01.
- CLHO.CA — Excluded 121 zero-volume rows since 2013-01-01.
- MFPC.CA — Excluded 0 invalid dates, 0 duplicate dates, and 1 other invalid price or volume rows.
- MFPC.CA — Excluded 126 zero-volume rows since 2013-01-01.
- JUFO.CA — Excluded 230 zero-volume rows since 2013-01-01.
- FWRY.CA — Excluded 49 zero-volume rows since 2013-01-01.
- EMFD.CA — Excluded 176 zero-volume rows since 2013-01-01.
- ADIB.CA — Excluded 169 zero-volume rows since 2013-01-01.
- MCQE.CA — Excluded 0 invalid dates, 0 duplicate dates, and 2 other invalid price or volume rows.
- MCQE.CA — Excluded 255 zero-volume rows since 2013-01-01.
- RMDA.CA — Excluded 55 zero-volume rows since 2013-01-01.
- ALCN.CA — Excluded 243 zero-volume rows since 2013-01-01.
- SWDY.CA — Excluded 0 invalid dates, 0 duplicate dates, and 3 other invalid price or volume rows.
- SWDY.CA — Excluded 199 zero-volume rows since 2013-01-01.
- RMDA.CA — TTM was skipped at horizon 1: too few calibration rows to set its level.
- RMDA.CA — TTM was skipped at horizon 5: too few calibration rows to set its level.
- RMDA.CA — TTM was skipped at horizon 20: too few calibration rows to set its level.
