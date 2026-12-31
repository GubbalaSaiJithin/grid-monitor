"""Replay a German electricity load monitor on a fixed, unseen year."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from fetch import DATA, ROOT

RESULTS = ROOT / "results"
QUANTILES = (0.975, 0.99, 0.995)
DEFAULT = 0.99
SHOCKS = (1000, 3000, 5000, 10000)
TRAIN_END = pd.Timestamp("2024-01-01", tz="UTC")
TEST_START = pd.Timestamp("2025-01-01", tz="UTC")
STOP = pd.Timestamp("2026-01-01", tz="UTC")


def load_series(path: Path = DATA) -> pd.Series:
    raw = pd.read_csv(path)
    idx = pd.DatetimeIndex(pd.to_datetime(raw.utc, format="%Y-%m-%dT%HZ", utc=True))
    expected = pd.date_range(pd.Timestamp("2023-01-01", tz="UTC"), STOP, freq="h", inclusive="left")
    if not idx.equals(expected):
        raise ValueError("Hours must be unique, complete and ordered from 2023 to 2025 UTC")
    y = pd.Series(raw.mwh.to_numpy(dtype=float), index=idx, name="actual")
    if not np.isfinite(y).all() or (y <= 0).any():
        raise ValueError("Expected finite, positive hourly loads")
    return y


def features(y: pd.Series) -> pd.DataFrame:
    """Each row t is available *before* observing y[t]."""
    local = y.index.tz_convert("Europe/Berlin")
    x = pd.DataFrame(index=y.index)
    x["hour"] = local.hour
    x["weekday"] = local.dayofweek
    x["month"] = local.month
    for lag in (1, 2, 24, 168, 336):
        x[f"lag_{lag}"] = y.shift(lag)
    for lag in (24, 168):
        x[f"change_{lag}"] = y.shift(lag) - y.shift(lag + 1)
    x["recent_mean"] = y.shift(1).rolling(24).mean()
    return x


def estimate(y: pd.Series) -> tuple[pd.DataFrame, int]:
    x = features(y).dropna()
    train = x.loc[x.index < TRAIN_END]
    holdout = x.loc[x.index >= TRAIN_END]
    model = HistGradientBoostingRegressor(
        loss="squared_error", learning_rate=0.075, max_iter=160,
        max_leaf_nodes=15, min_samples_leaf=30, early_stopping=False, random_state=17,
    )
    with threadpool_limits(limits=1):
        model.fit(train, y.loc[train.index])
        predicted = model.predict(holdout)
    return pd.DataFrame({
        "actual": y.loc[holdout.index],
        "weekly": holdout.lag_168,
        "ramp": holdout.lag_1 + holdout.change_168,
        "boosted": predicted,
    }), len(train)


def calibrate(errors: np.ndarray, q: float) -> float:
    values = np.asarray(errors, dtype=float)
    if not (0 < q < 1 and values.size and np.isfinite(values).all()):
        raise ValueError("Calibration requires finite residuals and 0 < q < 1")
    return float(np.quantile(np.abs(values), q, method="higher"))


def events(flags: np.ndarray) -> list[tuple[int, int]]:
    """Inclusive start and exclusive stop positions of consecutive exceedances."""
    edges = np.diff(np.r_[0, np.asarray(flags, dtype=int), 0])
    starts, stops = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    return [(int(left), int(right)) for left, right in zip(starts, stops)]


def assess(predictions: pd.DataFrame, quantile: float):
    replay = predictions.loc[predictions.index >= TEST_START].copy()
    calibration = predictions.loc[predictions.index < TEST_START]
    metrics, residuals = {}, {}
    clean = np.ones(len(replay), dtype=bool)
    for name in ("weekly", "ramp", "boosted"):
        threshold = calibrate(calibration.actual - calibration[name], quantile)
        error = (replay.actual - replay[name]).to_numpy()
        flags = np.abs(error) > threshold
        replay[name + "_alert"] = flags.astype(int)
        clean &= ~flags
        residuals[name] = error
        metrics[name] = {
            "threshold_mwh": threshold, "mae_mwh": float(np.abs(error).mean()),
            "alert_hours": int(flags.sum()), "episodes": len(events(flags)),
            "alert_rate": float(flags.mean()),
        }
    # Reuse the same quiet hours for each detector. Perturb one observation at
    # a time, with its history held fixed, rather than polluting later features.
    if not clean.any():
        raise ValueError("No common quiet hours available for the stress test")
    for name, error in residuals.items():
        shock_rates = {}
        for shock in SHOCKS:
            stressed = error[clean, None] + np.array([-shock, shock])
            shock_rates[str(shock)] = float((np.abs(stressed) > metrics[name]["threshold_mwh"]).mean())
        metrics[name]["shock_detection"] = shock_rates
    return replay, {"quiet_hours": int(clean.sum()), "models": metrics}


def persist(db: sqlite3.Connection, replay: pd.DataFrame) -> list[dict]:
    rows = replay.copy()
    rows.index = rows.index.strftime("%Y-%m-%dT%H:00Z")
    rows.to_sql("readings", db, if_exists="replace", index_label="utc")
    db.execute("CREATE UNIQUE INDEX hour_idx ON readings(utc)")
    db.execute("DROP VIEW IF EXISTS monthly")
    db.execute("DROP VIEW IF EXISTS episodes")
    db.execute("""
        CREATE VIEW episodes AS
        WITH markers AS (
            SELECT utc, actual - boosted AS error, boosted_alert,
                   CASE WHEN boosted_alert = 1 AND
                        lag(boosted_alert, 1, 0) OVER (ORDER BY utc) = 0
                        THEN 1 ELSE 0 END AS starts_here
            FROM readings
        ), numbered AS (
            SELECT utc, error, sum(starts_here) OVER (ORDER BY utc) AS episode
            FROM markers WHERE boosted_alert = 1
        ), ranked AS (
            SELECT *, row_number() OVER (PARTITION BY episode ORDER BY abs(error) DESC, utc) AS rank
            FROM numbered
        )
        SELECT episode, min(utc) AS start_hour, max(utc) AS last_hour,
               count(*) AS hours, max(CASE WHEN rank=1 THEN utc END) AS peak_hour,
               max(CASE WHEN rank=1 THEN error END) AS peak_error_mwh
        FROM ranked GROUP BY episode
    """)
    db.execute("""
        CREATE VIEW monthly AS
        SELECT substr(utc, 1, 7) AS month, count(*) AS hours,
               sum(boosted_alert) AS boosted_hours,
               sum(weekly_alert) AS weekly_hours,
               sum(ramp_alert) AS ramp_hours,
               round(avg(abs(actual - ramp)), 2) AS ramp_mae,
               round(avg(abs(actual - boosted)), 2) AS boosted_mae,
               round(avg(abs(actual - weekly)), 2) AS weekly_mae
        FROM readings GROUP BY 1
    """)
    cursor = db.execute("SELECT * FROM monthly ORDER BY month")
    cols = [description[0] for description in cursor.description]
    return [dict(zip(cols, row)) for row in cursor]


def build_report(folder=RESULTS, source=DATA):
    folder.mkdir(parents=True, exist_ok=True)
    y = load_series(source)
    predictions, train_n = estimate(y)
    evaluation = {
        "source": "Bundesnetzagentur | SMARD.de · CC BY 4.0 · DE 410 hourly",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "train_rows": train_n, "calibration_hours": int((predictions.index < TEST_START).sum()),
        "replay_hours": int((predictions.index >= TEST_START).sum()),
        "default_quantile": DEFAULT, "quantiles": {},
    }
    for q in QUANTILES:
        scores, metrics = assess(predictions, q)
        evaluation["quantiles"][str(q)] = metrics
        if q == DEFAULT:
            replay = scores
    with closing(sqlite3.connect(folder / "monitor.sqlite")) as db, db:
        evaluation["monthly"] = persist(db, replay)
        pd.read_sql_query("SELECT * FROM episodes ORDER BY episode", db).to_csv(
            folder / "episodes.csv", index=False, lineterminator="\n"
        )
    replay.to_csv(folder / "hourly.csv", index_label="utc", date_format="%Y-%m-%dT%H:00Z",
                  lineterminator="\n")
    (folder / "metrics.json").write_text(json.dumps(evaluation, indent=2, allow_nan=False) + "\n",
                                          encoding="utf-8")
    payload = {
        "metrics": evaluation, "start": replay.index[0].isoformat(),
        **{key: replay[key].tolist() for key in ("actual", "boosted", "ramp", "weekly")},
    }
    docs = folder.parent / "docs"
    docs.mkdir(exist_ok=True)
    template = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    template = template.replace("/*STYLE*/", (ROOT / "dashboard.css").read_text(encoding="utf-8"))
    template = template.replace("/*SCRIPT*/", (ROOT / "dashboard.js").read_text(encoding="utf-8"))
    content = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    (docs / "index.html").write_text(template.replace("/*DATA*/null", content), encoding="utf-8")
    return evaluation


if __name__ == "__main__":
    report = build_report()
    print(json.dumps(report["quantiles"][str(DEFAULT)], indent=2))
    print("Open docs/index.html for the offline replay.")
