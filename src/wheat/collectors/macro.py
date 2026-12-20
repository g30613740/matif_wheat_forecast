"""Read World Bank historical data and IMF and UN projections."""

import csv
import gzip
import json
from datetime import date
from pathlib import Path

from wheat.collectors.market import MarketRow


def read_wdi(path: Path, series_id: str, indicator: str) -> list[MarketRow]:
    metadata, rows = json.loads(path.read_bytes())
    if metadata["pages"] != 1:
        raise ValueError(f"Incomplete WDI response for {indicator}")
    if any(
        row["countryiso3code"] != "WLD" or row["indicator"]["id"] != indicator
        for row in rows
    ):
        raise ValueError(f"Unexpected WDI world series for {indicator}")
    return [
        (series_id, date(int(row["date"]), 1, 1), float(row["value"]), False)
        for row in rows
        if row["value"] is not None
    ]


def read_gdp_forecast(path: Path, after_year: int) -> list[MarketRow]:
    # WEO publishes nominal GDP in billions of US dollars.
    rows = json.loads(path.read_bytes())["values"]["NGDPD"]["WEOWORLD"]
    return [
        ("gdp", date(int(year), 1, 1), float(value) * 1_000_000_000, True)
        for year, value in rows.items()
        if int(year) > after_year and value is not None
    ]


def read_population_forecast(path: Path, after_year: int) -> list[MarketRow]:
    # WPP reports the population on July 1 in thousands of people.
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as source:
        return [
            (
                "population",
                date(int(row["Time"]), 1, 1),
                float(row["TPopulation1July"]) * 1_000,
                True,
            )
            for row in csv.DictReader(source)
            if row["LocID"] == "900"
            and row["Variant"] == "Medium"
            and int(row["Time"]) > after_year
            and row["TPopulation1July"]
        ]
