from datetime import date, datetime

from openpyxl import Workbook

from wheat.collectors.market import (
    read_cmo_forecasts,
    read_usd_rub,
    read_usd_rub_forecast,
)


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


def test_cbr_forecast_uses_latest_survey_medians(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "11"
    sheet.append([None, "USD / RUB rate\n(RUB per USD, average for the year)"])
    sheet.append(
        [
            None,
            None,
            None,
            "Прогнозный период",
            datetime(2026, 10, 1),
            datetime(2026, 12, 1),
        ]
    )
    sheet.append([None, None, "Median", datetime(2026, 12, 31), 80, 79.5])
    sheet.append([None, None, None, datetime(2027, 12, 31), 89.4, 88])
    sheet.append([None, None, "Average", datetime(2026, 12, 31), 81, 80])
    source = tmp_path / "survey.xlsx"
    workbook.save(source)
    workbook.close()

    assert read_usd_rub_forecast(source) == [
        ("usd_rub_annual", date(2026, 1, 1), 79.5, True),
        ("usd_rub_annual", date(2027, 1, 1), 88.0, True),
    ]
