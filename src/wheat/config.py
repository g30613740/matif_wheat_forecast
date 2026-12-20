"""Expected units and frequencies for the series catalog."""

from dataclasses import dataclass, replace
from pathlib import Path

SUPPORT_WORKBOOK = Path("support_data_v4.xlsx")
RAW_DATA_DIR = Path("data/raw")
PINK_SHEET_URL = (
    "https://thedocs.worldbank.org/en/doc/"
    "74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"
)
CMO_FORECAST_URL = (
    "https://thedocs.worldbank.org/en/doc/"
    "2ac43f46629cf90c2ea5b8929a343593-0050012026/related/CMO-October-2026-Forecasts.xlsx"
)
STEO_URL = "https://www.eia.gov/outlooks/steo/xls/STEO_m.xlsx"
CBR_URL = "https://www.cbr.ru/scripts/XML_dynamic.asp"
CBR_SURVEY_URL = "https://www.cbr.ru/Content/Document/File/144490/full.xlsx"
FED_FUNDS_URL = "https://fred.stlouisfed.org/data/FEDFUNDS"
WDI_URL = "https://api.worldbank.org/v2/country/WLD/indicator/"
IMF_GDP_URL = "https://www.imf.org/external/datamapper/api/v1/NGDPD/WEOWORLD"
UN_POPULATION_URL = (
    "https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/"
    "CSV_FILES/WPP2024_Demographic_Indicators_Medium.csv.gz"
)
WASDE_ARCHIVE_URL = "https://esmis.nal.usda.gov/api/v1/release/findByPubId/1659"


@dataclass(frozen=True)
class Series:
    series_id: str
    name: str
    unit: str
    frequency: str
    source: str = "TODO"
    category: str = "feature"
    description: str | None = None


TARGET = Series(
    "matif_wheat",
    "MATIF wheat price",
    "USD/t",
    "monthly",
    source=SUPPORT_WORKBOOK.name,
    category="target",
)

SUPPORT_SERIES = (
    TARGET,
    Series(
        "dxy",
        "US Dollar Index (DXY)",
        "index points",
        "monthly",
        source=SUPPORT_WORKBOOK.name,
    ),
    Series(
        "eur_usd",
        "EUR/USD exchange rate",
        "USD/EUR",
        "monthly",
        source=SUPPORT_WORKBOOK.name,
    ),
    Series("urea", "Urea price", "USD/t", "monthly", source=SUPPORT_WORKBOOK.name),
    Series(
        "fao_food_price_index",
        "FAO Food Price Index",
        "index points",
        "monthly",
        source=SUPPORT_WORKBOOK.name,
        description="Base period: 2014–2016 = 100.",
    ),
)

COLLECT_SERIES = (
    Series("brent", "Brent crude oil spot price", "USD/bbl", "monthly", PINK_SHEET_URL),
    Series(
        "natural_gas",
        "European natural gas price",
        "USD/MMBtu",
        "monthly",
        PINK_SHEET_URL,
    ),
    Series("corn", "Maize benchmark price", "USD/t", "monthly", PINK_SHEET_URL),
    Series("soybeans", "Soybean benchmark price", "USD/t", "monthly", PINK_SHEET_URL),
    Series(
        "usd_rub",
        "USD/RUB official rate",
        "RUB/USD",
        "monthly",
        CBR_URL,
        description="Monthly average of published Bank of Russia observations.",
    ),
    Series("fed_rate", "Effective federal funds rate", "%", "monthly", FED_FUNDS_URL),
    Series(
        "gdp",
        "World GDP at current prices",
        "USD",
        "annual",
        f"{WDI_URL}NY.GDP.MKTP.CD",
    ),
    Series(
        "population", "World population", "people", "annual", f"{WDI_URL}SP.POP.TOTL"
    ),
    # WASDE is released monthly and reports this ratio by crop year.
    Series(
        "wheat_stocks_to_use",
        "World wheat stocks-to-use ratio",
        "%",
        "annual",
        WASDE_ARCHIVE_URL,
    ),
    Series(
        "corn_stocks_to_use",
        "World corn stocks-to-use ratio",
        "%",
        "annual",
        WASDE_ARCHIVE_URL,
    ),
)

ANNUAL_COMMODITY_SERIES = tuple(
    replace(
        series,
        series_id=f"{series.series_id}_annual",
        name=f"{series.name} (annual average)",
        frequency="annual",
        source=CMO_FORECAST_URL,
    )
    for series in COLLECT_SERIES
    if series.source == PINK_SHEET_URL
)

USD_RUB_ANNUAL = Series(
    "usd_rub_annual",
    "USD/RUB annual average",
    "RUB/USD",
    "annual",
    CBR_SURVEY_URL,
    description="Median analyst forecast in the latest Bank of Russia survey.",
)

SERIES = SUPPORT_SERIES + COLLECT_SERIES + ANNUAL_COMMODITY_SERIES + (USD_RUB_ANNUAL,)
