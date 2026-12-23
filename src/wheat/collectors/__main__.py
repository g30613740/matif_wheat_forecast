"""Collect public monthly and annual series into SQLite."""

import argparse
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

from wheat.collectors.download import download
from wheat.collectors.macro import read_gdp_forecast, read_population_forecast, read_wdi
from wheat.collectors.market import (
    MarketRow,
    read_cmo_forecasts,
    read_fed_rate,
    read_pink_sheet,
    read_steo_brent,
    read_usd_rub,
    read_usd_rub_forecast,
)
from wheat.config import (
    CBR_SURVEY_URL,
    CBR_URL,
    CMO_FORECAST_URL,
    FED_FUNDS_URL,
    IMF_GDP_URL,
    PINK_SHEET_URL,
    RAW_DATA_DIR,
    SERIES,
    STEO_URL,
    UN_POPULATION_URL,
    WDI_URL,
)
from wheat.db.schema import DB_PATH, OBSERVATION_COLUMNS, upsert_observations


def collect(
    raw_dir: Path,
    db_path: Path,
    *,
    refresh: bool = False,
    cbr_as_of: date | None = None,
) -> int:
    loaded_at = datetime.now(UTC)
    cbr_reference_date = cbr_as_of or loaded_at.date()
    last_complete_month = cbr_reference_date.replace(day=1) - timedelta(days=1)
    cbr_query = urlencode(
        {
            "date_req1": "01/01/1998",
            "date_req2": last_complete_month.strftime("%d/%m/%Y"),
            "VAL_NM_RQ": "R01235",
        }
    )
    metadata = {series.series_id: series for series in SERIES}
    records = []

    def save_records(rows: list[MarketRow], url: str) -> None:
        if not rows:
            raise ValueError(f"Empty dataset from {url}")
        records.extend(
            (key, period, value, metadata[key].unit, forecast, url, loaded_at)
            for key, period, value, forecast in rows
        )

    sources = (
        (PINK_SHEET_URL, "pink-sheet-monthly.xlsx", read_pink_sheet),
        (CMO_FORECAST_URL, "cmo-october-2026.xlsx", read_cmo_forecasts),
        (STEO_URL, "eia-steo.xlsx", read_steo_brent),
        (CBR_SURVEY_URL, "cbr-survey.xlsx", read_usd_rub_forecast),
        (f"{CBR_URL}?{cbr_query}", f"usd-rub-{last_complete_month}.xml", read_usd_rub),
        (FED_FUNDS_URL, "fedfunds.html", read_fed_rate),
    )
    for url, filename, read in sources:
        save_records(read(download(url, raw_dir / filename, refresh=refresh)), url)

    for series_id, indicator, forecast_url, forecast_file, read_forecast in (
        ("gdp", "NY.GDP.MKTP.CD", IMF_GDP_URL, "imf-gdp.json", read_gdp_forecast),
        (
            "population",
            "SP.POP.TOTL",
            UN_POPULATION_URL,
            "un-wpp2024-medium.csv.gz",
            read_population_forecast,
        ),
    ):
        history_url = f"{WDI_URL}{indicator}?format=json&per_page=100"
        history = download(
            history_url, raw_dir / f"wdi-{series_id}.json", refresh=refresh
        )
        history_rows = read_wdi(history, series_id, indicator)
        save_records(history_rows, history_url)
        cutoff = max(period.year for _, period, _, _ in history_rows)
        forecast = download(forecast_url, raw_dir / forecast_file, refresh=refresh)
        save_records(read_forecast(forecast, cutoff), forecast_url)

    observations = pd.DataFrame.from_records(records, columns=OBSERVATION_COLUMNS)
    if observations.duplicated(["series_id", "date", "is_forecast"]).any():
        raise ValueError("Duplicate period and status in the public data sources")
    harvested_series = [metadata[key] for key in observations["series_id"].unique()]
    upsert_observations(observations, db_path, series_metadata=harvested_series)
    return len(observations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DATA_DIR / "external")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument(
        "--cbr-as-of",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="use the preceding complete month as the end of the CBR exchange-rate series",
    )
    parser.add_argument(
        "--refresh", action="store_true", help="Download fresh copies of source files."
    )
    args = parser.parse_args()
    count = collect(args.raw_dir, args.db, refresh=args.refresh, cbr_as_of=args.cbr_as_of)
    print(f"Загружено {count} внешних наблюдений в {args.db}.")


if __name__ == "__main__":
    main()
