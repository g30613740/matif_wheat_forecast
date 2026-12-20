"""Extract global wheat and corn balance sheets from WASDE reports."""

import re
from collections.abc import Iterable
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from typing import NamedTuple

import xlrd
from openpyxl import load_workbook


class Balance(NamedTuple):
    series_id: str
    crop_year: int
    status: str
    ending_stocks_mmt: float
    domestic_use_mmt: float


_TITLE = re.compile(r"^World (Wheat|Corn) Supply and Use\b", re.IGNORECASE)
_CROP_YEAR = re.compile(r"^(\d{4})[/-]\d{2,4}\b")
_WORLD = re.compile(r"World(?:\s+\d+\s*/)?", re.IGNORECASE)
_PAGE = re.compile(r"^WASDE\s*-\s*\d+\s*-\s*\d+\b", re.IGNORECASE)
_MONTHS = (
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "nov",
    "dec",
)


def _text(cell: object) -> str:
    return " ".join(str(cell).split()) if cell is not None else ""


def _season(label: str) -> tuple[int, str] | None:
    match = _CROP_YEAR.match(label)
    if match is None:
        return None
    remainder = label[match.end() :].lower()
    status = "actual"
    if "proj" in remainder or "forecast" in remainder:
        status = "projected"
    elif "est" in remainder:
        status = "estimated"
    return int(match[1]), status


def _balance(
    commodity: str, season: tuple[int, str], stocks: str, use: str, *, monthly: bool
) -> Balance:
    year, status = season
    if monthly and status == "actual":
        # Some releases label current projections only with comparison months.
        status = "projected"
    ending_stocks = float(stocks.replace(",", ""))
    domestic_use = float(use.replace(",", ""))
    if not (ending_stocks >= 0 and domestic_use > 0):
        raise ValueError(f"Invalid stocks or use for {commodity} {year}")
    return Balance(
        f"{commodity.lower()}_stocks_to_use", year, status, ending_stocks, domestic_use
    )


@contextmanager
def _sheets(path: Path):
    if path.suffix.lower() == ".xlsx":
        with closing(load_workbook(path, data_only=True, read_only=True)) as book:
            yield (sheet.values for sheet in book.worksheets)
        return

    book = xlrd.open_workbook(path, on_demand=True)
    try:
        yield (
            (sheet.row_values(index) for index in range(sheet.nrows))
            for sheet in book.sheets()
        )
    finally:
        book.release_resources()


def read_excel_report(path: Path, issued_on: date) -> list[Balance]:
    month = _MONTHS[issued_on.month - 1]
    result = []
    with _sheets(path) as sheets:
        for rows in sheets:
            commodity = None
            season = None
            in_world_rows = False
            for raw in rows:
                row = [_text(cell) for cell in raw]
                if commodity is None:
                    title = next(
                        (match for cell in row if (match := _TITLE.match(cell))), None
                    )
                    if title:
                        commodity = title[1]
                    continue

                header_season = next(
                    (candidate for cell in row if (candidate := _season(cell))), None
                )
                if header_season is not None:
                    start_column = next(
                        (
                            i
                            for i, cell in enumerate(row)
                            if cell.lower().startswith("beginning stocks")
                        ),
                        None,
                    )
                    stock_column = next(
                        (
                            i
                            for i, cell in enumerate(row)
                            if cell.lower().startswith("ending stocks")
                        ),
                        None,
                    )
                    use_column = next(
                        (
                            i
                            for i, cell in enumerate(row)
                            if cell.lower().startswith("domestic total")
                        ),
                        None,
                    )
                    season = (
                        header_season
                        if None not in (start_column, use_column, stock_column)
                        else None
                    )
                    in_world_rows = False
                    continue
                if season is None:
                    continue

                prefix = [cell for cell in row[:start_column] if cell]
                is_world = bool(prefix and _WORLD.fullmatch(prefix[0]))
                if is_world:
                    in_world_rows = True
                else:
                    if not prefix:
                        continue
                    if len(prefix) != 1 or prefix[0].lower()[:3] not in _MONTHS:
                        in_world_rows = False
                    if not in_world_rows:
                        continue

                labels = prefix[1:] if is_world else prefix
                comparison_month = labels[0].lower()[:3] if labels else None
                if comparison_month is not None and comparison_month not in _MONTHS:
                    in_world_rows = False
                if comparison_month not in (None, month):
                    continue
                result.append(
                    _balance(
                        commodity,
                        season,
                        row[stock_column],
                        row[use_column],
                        monthly=bool(comparison_month),
                    )
                )
                season = None
                in_world_rows = False
    return result


def _text_report(lines: Iterable[str], month: str) -> list[Balance]:
    result = []
    commodity = None
    season = None
    in_world_rows = False
    for raw in lines:
        line = raw.strip()
        if title := _TITLE.match(line):
            commodity = title[1]
            season = None
        elif _PAGE.match(line):
            commodity = None
        if commodity is None:
            continue

        if header_season := _season(line.strip(" :")):
            season = header_season
            in_world_rows = False
        if season is None or ":" not in line:
            continue

        label, _, tail = line.partition(":")
        label = label.strip()
        is_world = bool(_WORLD.fullmatch(label))
        if is_world:
            in_world_rows = True
        else:
            comparison_month = label.lower()[:3]
            if comparison_month not in _MONTHS:
                in_world_rows = False
            if not in_world_rows or comparison_month != month:
                continue

        # The seven text columns end with domestic total, exports, and ending stocks.
        values = tail.split()
        if len(values) == 7:
            result.append(
                _balance(commodity, season, values[6], values[4], monthly=not is_world)
            )
            season = None
            in_world_rows = False
    return result


def read_text_report(path: Path, issued_on: date) -> list[Balance]:
    report = path.read_text(encoding="cp1252", errors="replace")
    return _text_report(report.splitlines(), _MONTHS[issued_on.month - 1])


def read_report(path: Path, issued_on: date) -> list[Balance]:
    if path.suffix.lower() == ".txt":
        return read_text_report(path, issued_on)
    return read_excel_report(path, issued_on)
