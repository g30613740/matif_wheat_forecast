"""Import the supplied monthly workbook into SQLite."""

import argparse
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from wheat.config import SUPPORT_SERIES, SUPPORT_WORKBOOK
from wheat.db.schema import DB_PATH, OBSERVATION_COLUMNS, upsert_observations

_SHEET = "data"
_MONTH_HEADER = "Месяц"
_SERIES_IDS = {
    "Matif, US$/т": "matif_wheat",
    "DXY, пункты": "dxy",
    "Карбамид, US$/т": "urea",
    "Индекс ФАО, 2014–2016 = 100": "fao_food_price_index",
    "EUR/USD": "eur_usd",
}
_FORECAST_COLOR = "FFF1BF"


def _is_forecast(cell) -> bool:
    fill = cell.fill
    if fill.patternType is None:
        return False
    if (
        fill.patternType == "solid"
        and fill.fgColor.type == "rgb"
        and fill.fgColor.rgb[-6:].upper() == _FORECAST_COLOR
    ):
        return True
    raise ValueError(f"Unsupported forecast marking at {_SHEET}!{cell.coordinate}")


def _read_observations(workbook_path: Path, loaded_at: datetime) -> pd.DataFrame:
    series_by_id = {series.series_id: series for series in SUPPORT_SERIES}
    source_url = workbook_path.as_uri()
    records = []
    seen_months = set()

    with closing(load_workbook(workbook_path, read_only=True)) as workbook:
        if _SHEET not in workbook.sheetnames:
            raise ValueError(f"Missing worksheet: {_SHEET}")
        rows = workbook[_SHEET].iter_rows()
        headers = [cell.value for cell in next(rows, ())]
        expected = {_MONTH_HEADER, *_SERIES_IDS}
        if len(headers) != len(expected) or set(headers) != expected:
            raise ValueError(f"Unexpected headers in worksheet {_SHEET}: {headers!r}")

        month_index = headers.index(_MONTH_HEADER)
        series_columns = [
            (headers.index(header), series_by_id[series_id])
            for header, series_id in _SERIES_IDS.items()
        ]
        for row_number, row in enumerate(rows, start=2):
            if all(cell.value is None for cell in row):
                continue
            month_cell = row[month_index]
            month = month_cell.value
            if isinstance(month, datetime):
                month = month.date()
            if not isinstance(month, date) or month.day != 1:
                raise ValueError(
                    f"Expected a month-start date at {_SHEET} row {row_number}"
                )
            if month in seen_months:
                raise ValueError(f"Duplicate month in {_SHEET}: {month}")
            seen_months.add(month)
            is_forecast = _is_forecast(month_cell)

            for column_index, series in series_columns:
                cell = row[column_index]
                if cell.value is None:
                    continue
                if cell.data_type != "n":
                    raise ValueError(f"Expected a number at {_SHEET}!{cell.coordinate}")
                if _is_forecast(cell) != is_forecast:
                    raise ValueError(
                        f"Forecast marking disagrees at {_SHEET}!{cell.coordinate}"
                    )
                records.append(
                    (
                        series.series_id,
                        month,
                        cell.value,
                        series.unit,
                        is_forecast,
                        source_url,
                        loaded_at,
                    )
                )

    observations = pd.DataFrame.from_records(records, columns=OBSERVATION_COLUMNS)
    missing = series_by_id.keys() - set(observations["series_id"])
    if missing:
        raise ValueError(f"No values for: {', '.join(sorted(missing))}")
    return observations


def load_support(
    workbook_path: str | Path = SUPPORT_WORKBOOK, db_path: str | Path = DB_PATH
) -> int:
    """Load a workbook and return the number of observations processed."""
    path = Path(workbook_path).resolve(strict=True)
    observations = _read_observations(path, datetime.now(UTC))
    upsert_observations(observations, db_path, series_metadata=SUPPORT_SERIES)
    return len(observations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", nargs="?", type=Path, default=SUPPORT_WORKBOOK)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    try:
        count = load_support(args.workbook, args.db)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Загружено {count} наблюдений из {args.workbook} в {args.db}.")


if __name__ == "__main__":
    main()
