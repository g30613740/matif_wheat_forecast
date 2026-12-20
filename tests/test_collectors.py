from datetime import date

from openpyxl import Workbook

from wheat.collectors.market import read_cmo_forecasts, read_usd_rub


def test_usd_rub_uses_currency_nominal_and_monthly_mean(tmp_path):
    source = tmp_path / "cbr.xml"
    source.write_text(
        """
    <ValCurs>
      <Record Date="10.01.2026"><Nominal>1</Nominal><Value>90,00</Value></Record>
      <Record Date="11.01.2026"><Nominal>2</Nominal><Value>220,00</Value></Record>
      <Record Date="01.02.2026"><Nominal>1</Nominal><Value>98,00</Value></Record>
    </ValCurs>
    """,
        encoding="utf-8",
    )
    assert read_usd_rub(source) == [
        ("usd_rub", date(2026, 1, 1), 100.0, False),
        ("usd_rub", date(2026, 2, 1), 98.0, False),
    ]


def test_cmo_reads_published_annual_prices_and_skips_change_columns(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Forecast vs CMO"
    sheet.append(["Commodity", None, "Unit", None, 2025, "2026f", None, "2026f"])
    sheet.append([None, "Maize", "$/mt", None, 200, 220, None, 10])
    source = tmp_path / "forecast.xlsx"
    workbook.save(source)
    workbook.close()
    assert read_cmo_forecasts(source) == [
        ("corn_annual", date(2025, 1, 1), 200.0, False),
        ("corn_annual", date(2026, 1, 1), 220.0, True),
    ]
