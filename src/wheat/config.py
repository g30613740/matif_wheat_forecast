"""Expected units and frequencies for the series catalog."""

from dataclasses import dataclass
from pathlib import Path

SUPPORT_WORKBOOK = Path("support_data_v4.xlsx")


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
    Series("brent", "Brent crude oil price", "USD/bbl", "monthly"),
    Series("natural_gas", "Natural gas price", "USD/MMBtu", "monthly"),
    Series("corn", "Corn price", "USD/t", "monthly"),
    Series("soybeans", "Soybean price", "USD/t", "monthly"),
    Series("usd_rub", "USD/RUB exchange rate", "RUB/USD", "monthly"),
    Series("fed_rate", "Federal Reserve policy rate", "%", "monthly"),
    Series("gdp", "Gross domestic product", "USD", "annual"),
    Series("population", "Population", "people", "annual"),
    # WASDE is released monthly and reports this ratio by crop year.
    Series("wheat_stocks_to_use", "Wheat stocks-to-use ratio", "%", "annual"),
    Series("corn_stocks_to_use", "Corn stocks-to-use ratio", "%", "annual"),
)

SERIES = SUPPORT_SERIES + COLLECT_SERIES
