"""Read explicit dates and shocks from a question without inventing arguments."""

import re

from wheat.agent.answers import ForecastRequest, Intent

MONTH_NAMES = (
    "январ",
    "феврал",
    "март",
    "апрел",
    "май|мая|мае",
    "июн",
    "июл",
    "август",
    "сентябр",
    "октябр",
    "ноябр",
    "декабр",
)
YEAR = re.compile(r"\b[0-9]{4}\b")
ISO_MONTH = re.compile(r"\b[0-9]{4}-[0-9]{2}\b")
PERCENT = re.compile(r"([+\-−]?\s*[0-9]+(?:[.,][0-9]+)?)\s*(?:%|процент\w*|percent\b)")
END_DATE = re.compile(r"\b(?:до|through|until)\b")
NEXT_MONTH = re.compile(r"\b(?:следующ\w* месяц\w*|next month)\b")
BRENT = re.compile(r"\b(?:brent|брент[а-я]*)\b")
AVERAGE = re.compile(r"\b(?:средн(?:яя|юю|ей|ее|ем)|average|mean)\b")
NAIVE = re.compile(r"\b(?:наивн\w*|naive)\b")
WHEAT = re.compile(r"\b(?:matif|пшениц\w*|wheat)\b")
PRICE = re.compile(r"\b(?:цен\w*|стоить|стоит|price)\b")
SHOCK = re.compile(r"\b(?:если|what if|shock)\b")
OTHER_COMMODITY = re.compile(r"\b(?:кукуруз\w*|corn|maize|соя|сои|soybeans)\b")
DECLINE = re.compile(
    r"\b(?:упад\w*|сни[жз]\w*|подешев\w*|пада\w*|паден\w*|упал\w*|falls?|drops?|decreas\w*)\b"
)


def grounded_request(question: str, selected: Intent) -> ForecastRequest:
    text = question.lower()
    years = set(YEAR.findall(text))
    year = int(next(iter(years))) if len(years) == 1 else None
    amounts = PERCENT.findall(text)
    has_brent = bool(BRENT.search(text))
    if OTHER_COMMODITY.search(text) or (amounts and not has_brent):
        return ForecastRequest(intent="unsupported")
    if has_brent and (SHOCK.search(text) or amounts or selected == "brent"):
        shock = None
        if len(amounts) == 1:
            amount = "".join(amounts[0].split()).replace("−", "-").replace(",", ".")
            shock = float(amount)
            if not amount.startswith(("+", "-")) and DECLINE.search(text):
                shock = -shock
        return ForecastRequest(intent="brent", shock_percent=shock)

    named_month = next(
        (
            number
            for number, name in enumerate(MONTH_NAMES, 1)
            if re.search(rf"\b(?:{name})\w*\b", text)
        ),
        None,
    )
    iso_month = ISO_MONTH.search(text)
    through = END_DATE.search(text)
    explicit_monthly = through or named_month or iso_month or NEXT_MONTH.search(text)
    naive = bool(NAIVE.search(text))
    if AVERAGE.search(text) or (selected == "annual" and not explicit_monthly and not naive):
        return ForecastRequest(intent="annual", year=year, naive=naive)
    dated_wheat_price = explicit_monthly and WHEAT.search(text) and PRICE.search(text)
    if (
        selected == "unsupported"
        and not dated_wheat_price
        and not re.search(r"\b(?:прогноз\w*|forecast)\b", text)
    ):
        return ForecastRequest(intent="unsupported")

    month = None
    if iso_month is not None:
        month = iso_month[0]
    elif year is not None:
        month = f"{year:04d}-{named_month or 12:02d}"
    elif named_month is not None or through or len(years) > 1:
        raise ValueError("Укажите год и, если нужен конкретный месяц, его название.")

    return ForecastRequest(
        intent="monthly",
        month=month,
        single_month=bool(named_month or iso_month) and not through,
        naive=naive,
    )
