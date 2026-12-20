import sqlite3
from contextlib import closing
from datetime import date

import pytest
from openpyxl import Workbook

from wheat.db.wasde import Vintage, store_wasde
from wheat.parsers.wasde import Balance, read_report


def test_excel_report_uses_the_world_row_for_the_issue_month(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([None, "World Wheat Supply and Use 1/ (Cont'd.)"])
    sheet.append(
        [
            None,
            "2026/27 Proj.",
            None,
            "Beginning\nStocks",
            "Domestic\nTotal 2/",
            "Ending\nStocks",
        ]
    )
    sheet.append([None, "World 3/", "Sep", 50, 200, 55])
    sheet.append([None, None, "Oct", 50, 210, 62])
    sheet.append([None, "World Less China", "Oct", 25, 100, 25])
    path = tmp_path / "wasde.xlsx"
    workbook.save(path)
    workbook.close()

    assert read_report(path, date(2026, 10, 9)) == [
        Balance("wheat_stocks_to_use", 2026, "projected", 62, 210)
    ]


def test_text_report_reads_domestic_total_instead_of_exports(tmp_path):
    path = tmp_path / "wasde.txt"
    path.write_text(
        """
        World Corn Supply and Use 1/
        (Million Metric Tons)
             : 2006/07 (Estimated)
World 3/     : 100 200 300 400 500 600 700
        WASDE-457-23
        World Corn Supply and Use 1/ (Cont'd.)
             : 2007/08 (Projected)
World 3/     :
       March : 100 200 300 400 500 600 700
       April : 100 200 300 400 510 600 700
    """,
        encoding="ascii",
    )
    assert read_report(path, date(2008, 4, 9)) == [
        Balance("corn_stocks_to_use", 2006, "estimated", 700, 500),
        Balance("corn_stocks_to_use", 2007, "projected", 700, 510),
    ]


def test_wasde_keeps_revisions_and_projects_latest_season_values(tmp_path):
    db_path = tmp_path / "wheat.sqlite3"
    source = "https://example.org/wasde"
    loaded_at = "2026-11-15 00:00:00.000000"
    older = Vintage(
        "wheat_stocks_to_use",
        2026,
        "2026-09-10",
        "projected",
        25,
        100,
        source,
        loaded_at,
    )
    newer = older._replace(issued_on="2026-10-10", ending_stocks_mmt=30)
    store_wasde([older, newer], db_path)
    store_wasde([older], db_path)

    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT count(*) FROM wasde_releases").fetchone() == (2,)
        assert db.execute(
            "SELECT value FROM observations WHERE is_forecast = 1"
        ).fetchone()[0] == pytest.approx(30)
