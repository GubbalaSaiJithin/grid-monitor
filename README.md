# Grid Monitor

How many alerts would an analyst need to review to catch a sudden change in Germany's electricity load? This project replays every hour of 2025, compares three ways of estimating expected load and groups consecutive alerts into a review queue.

The gradient-boosted model flagged **104 of 8,760 hours**, forming **65 review episodes**. Almost half of those hours fell in January. The chart opens on the largest error so you can inspect what happened.

[Open the dashboard](https://gubbalasaijithin.github.io/grid-report.html) · [Compare monthly alerts](https://gubbalasaijithin.github.io/#grid-monitor) · [Portfolio](https://gubbalasaijithin.github.io/)

Start with 8 January. At 05:00 UTC, demand exceeded the forecast by 5,845 MWh. The dashboard groups six consecutive alerts into one period for review. Try changing the cutoff to see how the workload changes.

For offline use, [download the standalone dashboard](docs/index.html) using GitHub’s download button and open the file in a browser.

![Grid Monitor showing the 8 January peak, six consecutive alerts and the review queue](docs/preview.png)

Data adapted from [Bundesnetzagentur | SMARD.de](https://www.smard.de/en/datennutzung) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The source contains electricity readings without confirmed incident labels. A large error can reflect an unusual demand pattern, missing model context or a data issue.

## Run locally

Use Python 3.10–3.12. The input snapshot and sample results are included. After installing dependencies, the replay and tests need no network access.

```sh
python -m venv .venv
# macOS or Linux
source .venv/bin/activate
# Windows PowerShell alternative
# .\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
python -m unittest -v
python monitor.py
```

Open `docs/index.html` directly. No application server, API key or browser extension is needed. The replay regenerates the SQLite database, JSON metrics, CSV exports and dashboard. Edit the dashboard's HTML, CSS and JavaScript templates in the project root and rerun `python monitor.py` to change the interface.

To rebuild the snapshot from SMARD, see [data provenance and refresh instructions](data/README.md). Historical values can be revised, so use the bundled snapshot to reproduce the figures below.

## What the model knows

| UTC period | Role | Data available |
|---|---|---|
| 2023 | Fit | 8,424 training rows after a 336-hour warm-up |
| 2024 | Calibrate | 8,784 observed absolute errors per method |
| 2025 | Replay | 8,760 one-hour observations, scored in chronological order |

At hour *t*, the boosted model uses Berlin hour, weekday and month, prior readings at lags 1, 2, 24, 168 and 336, the hourly change a day and a week earlier, and a trailing 24-hour mean ending at *t − 1*. An observed reading enters the context for subsequent hours only. This assumes the prior observation is already available. The archive cannot reproduce publication delays or data revisions.

Two baselines expose the value of recent context. The first repeats the reading 168 hours ago. The stronger **weekly ramp** baseline starts from the last observed value and adds the change recorded at this time last week.

```text
weekly ramp[t] = observed[t-1] + observed[t-168] - observed[t-169]
error[t]       = observed[t] - expected[t]
alert[t]       = |error[t]| > model-specific cutoff
```

Each cutoff is the empirical 99th percentile of that model’s absolute 2024 errors, using the higher order statistic. A percentile reflects the calibration year. Seasonal changes and serial dependence can move the 2025 alert rate away from 1%. The model stays fixed through calibration and replay.

## 2025 results

| Method | Mean absolute error, MWh | Cutoff, MWh | Hours flagged | Episodes | Synthetic ±3,000 MWh detection |
|---|---:|---:|---:|---:|---:|
| Previous week | 2,615.20 | 15,934.75 | 90 | 20 | 0.43% |
| Weekly ramp | 584.11 | 2,650.50 | 114 | 74 | 71.55% |
| Gradient boosting | 537.34 | 2,242.43 | 104 | 65 | 89.04% |

**How to read the last column.** All three detectors left 8,537 hours unflagged. At each of these hours, the stress test adds 3,000 MWh in one trial and subtracts 3,000 MWh in another. This gives 17,074 isolated trials with the same original history. The percentages measure sensitivity to those injected changes on this subset. They cannot establish real incident recall, precision or a false alarm rate.

**What the headline misses.** The boosted detector caught only 3.07% of the smaller ±1,000 MWh shifts. Lowering its cutoff to the 97.5th percentile creates 164 episodes instead of 65. The sample of jointly unflagged hours changes with each cutoff, so compare sensitivity across models at the same cutoff.

### Investigating the busiest month

January contains 47 of the boosted model’s 104 flagged hours. On 8 January from 04:00 through 09:00 UTC, the model underestimated load for six consecutive hours. At 05:00 the actual value was 62,868.50 MWh against an estimate of 57,023.30 MWh. The weekly reference for that hour came from 1 January and was only 43,176 MWh.

This makes holiday timing a plausible explanation to test. The model has weekday and month features but no holiday or weather indicators. A follow-up experiment could add a holiday feature, freeze the revised model and evaluate it on a fresh period. The current record alone cannot identify the cause of the spike.

## Inspect the evidence

- [Hourly estimates and flags](results/hourly.csv) and [episode queue](results/episodes.csv) use the default 99th percentile.
- [Metrics](results/metrics.json) include the 97.5th, 99th and 99.5th percentiles and four injected shift sizes. Monthly summaries use the default cutoff.
- `results/monitor.sqlite` is rebuilt locally. The `readings` table backs the `monthly` and `episodes` views. SQLite window functions identify the first flagged hour of each run, assign episode numbers and preserve the signed peak error. Ties use the earliest hour.

```sql
SELECT month, boosted_hours, ramp_hours, boosted_mae
FROM monthly
ORDER BY boosted_hours DESC;

SELECT start_hour, last_hour, hours, peak_hour, round(peak_error_mwh, 2)
FROM episodes
ORDER BY abs(peak_error_mwh) DESC
LIMIT 5;
```

## Verification

The 11 automated tests cover incomplete inputs, duplicate timestamps, daylight saving time, feature leakage, calibration, common stress-test samples, SQL episode grouping and an offline rebuild. The optional browser check exercises three viewport sizes, all model and threshold combinations, the episode queue, month filters and slider.

```sh
python -m pip install playwright
python -m playwright install chromium
python check_browser.py
```

Use `python check_browser.py --channel chrome` with an existing Chrome installation. Add `--screenshot` to refresh the desktop preview.

## License

[MIT](LICENSE) for code. Data and derived material retain [SMARD attribution and CC BY 4.0 terms](data/README.md).
