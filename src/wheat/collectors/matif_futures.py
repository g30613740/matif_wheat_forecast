"""Load AHDB's Paris wheat settlements by delivery month for local research."""

import argparse
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd
import requests
from openpyxl.utils.exceptions import InvalidFileException

from wheat.collectors.download import download
from wheat.config import RAW_DATA_DIR, Series
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH, upsert_observations

AHDB_PAGE = "https://ahdb.org.uk/cereals-oilseeds/futures-prices"
EXPORT_URL = "https://ahdb.org.uk/FuturesCustomReportExport/API"
RAW_DIR = RAW_DATA_DIR / "matif_futures"
SERIES_PREFIX = "matif_futures_"
UNIT = "EUR/t"
MONTHS = {
    name: index
    for index, name in enumerate(
        [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ],
        start=1,
    )
}


def export_url(start: date, end: date) -> str:
    params = urlencode(
        {
            "id": 84399,
            "currency": 17,
            "timescale": "Daily",
            "startDate": start,
            "endDate": end,
            "commodityKey": 98,
            "convertToTonnes": "false",
        }
    )
    return f"{EXPORT_URL}?{params}"


def read_settlements(path: Path) -> pd.DataFrame:
    """Unpivot expiry columns, keeping explicit prices and excluding Nearby."""
    sheet = pd.read_excel(path, header=None, engine="openpyxl")
    if (
        not sheet.iloc[:5, :]
        .astype(str)
        .apply(lambda values: values.str.contains("for Paris Wheat", regex=False))
        .to_numpy()
        .any()
    ):
        raise ValueError(f"{path}: не найден заголовок Paris Wheat")
    header = sheet.index[sheet.eq("Date").any(axis=1)]
    if len(header) != 1:
        raise ValueError(f"{path}: не найден заголовок с датами")
    columns = sheet.loc[header[0]]
    contracts = {}
    for column, title in columns.items():
        if match := re.fullmatch(r"([A-Z][a-z]{2})\s+(\d{4})", str(title).strip()):
            contracts[column] = date(int(match[2]), MONTHS[match[1]], 1)
    date_column = columns.index[columns.eq("Date")][0]
    currency_column = columns.index[columns.eq("Export currency")][0]
    values = sheet.iloc[header[0] + 1 :].copy()
    dates = pd.to_datetime(values[date_column], errors="coerce")
    values = values.loc[dates.notna()]
    if not contracts or not values[currency_column].eq("EUR").all():
        raise ValueError(f"{path}: нет контрактов или неверная валюта котировок")
    prices = values.loc[:, list(contracts)].rename(columns=contracts)
    prices.index = dates.loc[values.index].rename("date")
    settlements = prices.reset_index().melt(
        id_vars="date", var_name="delivery", value_name="value"
    )
    settlements["value"] = pd.to_numeric(settlements["value"], errors="coerce")
    settlements = settlements.dropna(subset=["value"])
    if settlements.empty or settlements["date"].lt("1999-01-01").any():
        raise ValueError(f"{path}: не найдено дневных расчётных цен в евро")
    return settlements


def collect(start: date, end: date, db: Path, cache: Path) -> int:
    snapshots = []
    while start <= end:
        # The public export accepts at most 730 days between the two dates.
        upper = min(start + timedelta(days=729), end)
        url = export_url(start, upper)
        path = download(url, cache / f"{start}_{upper}.xlsx")
        rows = read_settlements(path)
        if not rows["date"].between(pd.Timestamp(start), pd.Timestamp(upper)).all():
            raise ValueError(f"{path}: даты котировок выходят за границы запроса")
        rows["source_url"] = url
        rows["loaded_at"] = datetime.fromtimestamp(
            path.stat().st_mtime, UTC
        ).isoformat()
        snapshots.append(rows)
        start = upper + timedelta(days=1)

    observations = pd.concat(snapshots, ignore_index=True)
    observations["series_id"] = observations["delivery"].map(
        lambda delivery: f"{SERIES_PREFIX}{delivery:%Y_%m}"
    )
    observations["unit"] = UNIT
    observations["is_forecast"] = False
    metadata = [
        Series(key, f"MATIF wheat futures {delivery:%Y-%m}", UNIT, "daily", AHDB_PAGE)
        for key, delivery in observations[["series_id", "delivery"]]
        .drop_duplicates()
        .itertuples(index=False, name=None)
    ]
    upsert_observations(observations, db, series_metadata=metadata)
    return len(observations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--cache", type=Path, default=RAW_DIR)
    parser.add_argument("--start", type=date.fromisoformat, default=date(1999, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        end = args.end
        if end is None:
            latest = load_matif_prices(args.db).last_valid_index()
            if latest is None:
                raise ValueError("В базе отсутствует история MATIF")
            end = (latest + pd.offsets.MonthEnd(0)).date()
        if not date(1999, 1, 1) <= args.start <= end:
            raise ValueError("Начало должно быть между 1999 годом и концом периода")
        count = collect(args.start, end, args.db, args.cache)
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        requests.RequestException,
        InvalidFileException,
    ) as error:
        parser.error(str(error))
    print(f"Дневные котировки MATIF по контрактам в SQLite — {count}")


if __name__ == "__main__":
    main()
