import sqlite3
from contextlib import closing
from datetime import date

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill

from wheat.parsers.support import load_support


@pytest.fixture
def support_workbook(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "data"
    sheet.append(
        [
            "Месяц",
            "Matif, US$/т",
            "DXY, пункты",
            "Карбамид, US$/т",
            "Индекс ФАО, 2014–2016 = 100",
            "EUR/USD",
        ]
    )
    sheet.append([date(2010, 1, 1), 200, 96, 340, 100, 1.15])
    sheet.append([date(2010, 2, 1), 202, 97, None, 102, 1.16])
    sheet.append([date(2010, 3, 1), None, 98, 350, 104, 1.17])
    forecast_fill = PatternFill(patternType="solid", fgColor="FFF1BF")
    for cell in sheet[4]:
        if cell.value is not None:
            cell.fill = forecast_fill
    path = tmp_path / "support.xlsx"
    workbook.save(path)
    workbook.close()
    return path


def test_load_support_preserves_flags_and_skips_empty_cells(tmp_path, support_workbook):
    db_path = tmp_path / "wheat.sqlite3"
    assert load_support(support_workbook, db_path) == 13
    assert load_support(support_workbook, db_path) == 13

    with closing(sqlite3.connect(db_path)) as connection:
        assert connection.execute("SELECT count(*) FROM series").fetchone() == (5,)
        assert connection.execute("""
            SELECT category, unit FROM series WHERE series_id = 'matif_wheat'
        """).fetchone() == ("target", "USD/t")
        assert connection.execute("SELECT count(*) FROM observations").fetchone() == (
            13,
        )
        assert connection.execute("""
            SELECT date, value, is_forecast FROM observations
            WHERE series_id = 'urea' ORDER BY date
        """).fetchall() == [("2010-01-01", 340.0, 0), ("2010-03-01", 350.0, 1)]
        assert connection.execute("""
            SELECT DISTINCT source_url FROM observations
        """).fetchall() == [(support_workbook.as_uri(),)]


def test_load_support_rejects_inconsistent_forecast_mark(tmp_path, support_workbook):
    with closing(load_workbook(support_workbook)) as workbook:
        workbook["data"]["C4"].fill = PatternFill()
        workbook.save(support_workbook)

    db_path = tmp_path / "wheat.sqlite3"
    with pytest.raises(ValueError, match="Forecast marking disagrees at data!C4"):
        load_support(support_workbook, db_path)
    assert not db_path.exists()
