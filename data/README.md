# German hourly grid load

**Source and required attribution** — [Bundesnetzagentur | SMARD.de](https://www.smard.de/en/datennutzung), licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

The attribution covers the input data and derived material in the reports, CSV files, SQLite database, plots and dashboard. Preserve this credit and indicate your own changes if redistributing the data. The MIT license in the repository root applies to the implementation.

[SMARD's description of electricity consumption](https://www.smard.de/page/home/wiki-article/520/2556) explains the scope of total grid load. It excludes some forms of consumption, such as electricity supplied within closed distribution networks.

## Rebuilding the snapshot

The [market data portal](https://www.smard.de/en/downloadcenter/download-market-data/) and its chart files provide the underlying series. The [community API reference](https://github.com/bundesAPI/smard-api) describes the chart path conventions.

- Filter `410` for actual total grid load, country `DE`, `hour` resolution.
- [Index](https://www.smard.de/app/chart_data/410/DE/index_hour.json) contains weekly start times in Unix milliseconds. The file names follow `410_DE_hour_<start>.json` in the same folder.
- `python fetch.py` combines the corresponding weekly files, filters to 2023–2025 UTC and writes UTF-8 CSV with LF newlines. It refuses to overwrite the previous snapshot on gaps, duplicate observations, nonpositive readings, nulls or misaligned timestamps.
- `utc` identifies the interval start. `mwh` is the published energy for the hour. No interpolation or scaling is applied.
- The checked-in snapshot contains 26,304 readings. Its SHA-256 digest is `8c9db2d187ba734719a2cbcd7cdb1f5776d5d49946139b2bf6c0fc204243e0bf`. Source revisions may change this digest and the results.
- Derived fields include calendar features, lagged readings, predicted load, residuals, alerts, episode summaries and synthetic sensitivity estimates.

The source does not label incidents or endorse the analysis.
