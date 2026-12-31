"""Rebuild the redistributable hourly SMARD snapshot, in UTC."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import time
from urllib.request import urlopen
from urllib.error import URLError

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "de_load.csv"
BASE = "https://www.smard.de/app/chart_data/410/DE/"
HOUR = 3600_000
START = int(datetime(2023, 1, 1, tzinfo=timezone.utc).timestamp()) * 1000
END = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()) * 1000


def get_json(name):
    for attempt in range(3):
        try:
            with urlopen(BASE + name, timeout=30) as reply:
                return json.load(reply)
        except (URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def collect(chunks, start=START, end=END):
    readings = {}
    for chunk in chunks:
        for stamp, value in chunk:
            if not start <= stamp < end:
                continue
            if stamp % HOUR or value is None or value <= 0 or not math.isfinite(value):
                raise ValueError(f"Invalid record: {(stamp, value)}")
            if stamp in readings:
                raise ValueError(f"Repeated UTC hour: {stamp}")
            readings[stamp] = value
    expected = range(start, end, HOUR)
    if len(readings) != len(expected):
        raise ValueError(f"Expected {len(expected)} hours, received {len(readings)}")
    return [(datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%dT%HZ"),
             readings[t]) for t in expected]


def download():
    stamps = sorted(get_json("index_hour.json")["timestamps"])
    for stamp, following in zip(stamps, stamps[1:]):
        if following <= START or stamp >= END:
            continue
        yield get_json(f"410_DE_hour_{stamp}.json")["series"]
        time.sleep(0.1)


def main():
    rows = collect(download())
    DATA.parent.mkdir(exist_ok=True)
    tmp = DATA.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["utc", "mwh"])
        writer.writerows(rows)
    tmp.replace(DATA)
    print(f"{len(rows):,} hourly observations  SHA256: {hashlib.sha256(DATA.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
