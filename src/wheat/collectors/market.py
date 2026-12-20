"""Read commodity prices, official USD/RUB rates, and the federal funds rate."""

import re
from calendar import month_abbr
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from itertools import chain
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree

from openpyxl import load_workbook

MarketRow = tuple[str, date, float, bool]

_COMMODITIES = {
    "Crude oil, Brent": ("brent", "$/bbl"),
    "Natural gas, Europe": ("natural_gas", "$/mmbtu"),
    "Maize": ("corn", "$/mt"),
    "Soybeans": ("soybeans", "$/mt"),
}
_MONTH = re.compile(r"(\d{4})M(\d{2})")


def read_pink_sheet(path: Path) -> list[MarketRow]:
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        rows = book["Monthly Prices"].values
        header = next(row for row in rows if "Crude oil, Brent" in row)
        units = next(rows)
        columns = [
            (header.index(label), key, unit)
            for label, (key, unit) in _COMMODITIES.items()
        ]
        for column, key, unit in columns:
            if units[column] != f"({unit})":
                raise ValueError(
                    f"Unexpected Pink Sheet unit for {key}: {units[column]}"
                )
        return [
            (key, date(int(period[1]), int(period[2]), 1), float(row[column]), False)
            for row in rows
            if (period := _MONTH.fullmatch(str(row[0])))
            for column, key, _ in columns
            if row[column] not in (None, "…", "...", "")
        ]


def read_cmo_forecasts(path: Path) -> list[MarketRow]:
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        rows = book["Forecast vs CMO"].values
        header = next(row for row in rows if row[0] == "Commodity")
        year_columns = []
        for column, cell in enumerate(
            header[header.index("Unit") + 1 :], header.index("Unit") + 1
        ):
            if match := re.fullmatch(r"(\d{4})(f?)", str(cell)):
                year_columns.append((column, int(match[1]), bool(match[2])))
            elif year_columns:
                break
        result = []
        for row in rows:
            labels = [
                re.sub(r"\s+\d+$", "", str(cell).strip())
                for cell in row[: header.index("Unit")]
            ]
            commodity = next((label for label in labels if label in _COMMODITIES), None)
            if commodity is None:
                continue
            series_id, unit = _COMMODITIES[commodity]
            if row[header.index("Unit")] != unit:
                raise ValueError(f"Unexpected CMO unit for {commodity}")
            result.extend(
                (f"{series_id}_annual", date(year, 1, 1), float(row[column]), forecast)
                for column, year, forecast in year_columns
            )
        return result


def read_steo_brent(path: Path) -> list[MarketRow]:
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        last_month = next(
            row[3]
            for row in book["Dates"].values
            if str(row[0]).startswith("Last Historical Month")
        )
        cutoff = datetime.strptime(str(last_month), "%Y%m").date()
        rows = book["2tab"].values
        years = next(row for row in rows if row[0] == "Forecast date:")
        months = next(rows)
        prices = next(
            row for row in rows if row[:2] == ("BREPUUS", "Brent Spot Average")
        )
        result = []
        year = None
        for header_year, month, value in zip(
            years[2:], months[2:], prices[2:], strict=True
        ):
            if header_year is not None:
                year = int(header_year)
            if year is None or month not in month_abbr[1:]:
                continue
            period = date(year, month_abbr[1:].index(month) + 1, 1)
            if period > cutoff and value is not None:
                result.append(("brent", period, float(value), True))
        return result


def read_usd_rub(path: Path) -> list[MarketRow]:
    month_rates = defaultdict(list)
    for row in ElementTree.parse(path).getroot().findall("Record"):
        day = datetime.strptime(row.attrib["Date"], "%d.%m.%Y").date()
        value = row.findtext("Value").replace(",", ".")
        nominal = row.findtext("Nominal").replace(",", ".")
        month_rates[day.replace(day=1)].append(float(value) / float(nominal))
    return [
        ("usd_rub", period, mean(values), False)
        for period, values in sorted(month_rates.items())
    ]


def read_usd_rub_forecast(path: Path) -> list[MarketRow]:
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        rows = book["11"].values
        if not any("RUB per USD, average for the year" in str(row[1]) for row in rows):
            raise ValueError("Missing annual USD/RUB rate heading in the CBR survey")
        header = next(row for row in rows if "Прогнозный период" in row)
        period_column = header.index("Прогнозный период")
        vintage, column = max(
            (value, index)
            for index, value in enumerate(header)
            if isinstance(value, datetime)
        )
        first = next(row for row in rows if "Median" in row)
        label_column = first.index("Median")
        result = []
        for row in chain((first,), rows):
            if row[label_column] not in ("Median", None):
                break
            period, value = row[period_column], row[column]
            if (
                isinstance(period, datetime)
                and period.year >= vintage.year
                and value not in (None, "-")
            ):
                result.append(
                    ("usd_rub_annual", date(period.year, 1, 1), float(value), True)
                )
        return result


def read_fed_rate(path: Path) -> list[MarketRow]:
    # FRED also publishes the entire series as an HTML table.
    html = path.read_text(encoding="utf-8")
    table = html.split('<table id="data-table-observations"', 1)[1].split(
        "</table>", 1
    )[0]
    observations = re.findall(
        r">(\d{4}-\d{2}-\d{2})</th>\s*<td[^>]*>\s*([^<]+)</td>", table
    )
    return [
        ("fed_rate", date.fromisoformat(day), float(value), False)
        for day, value in observations
        if value.strip() not in ("", ".")
    ]
