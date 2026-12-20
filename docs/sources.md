# Источники данных

Для выданной книги указан лист `data`. Время загрузки каждого значения хранится
в поле `observations.loaded_at` в UTC. Первичные поставщики и даты публикации
отдельных значений в книге не указаны.

| Ссылка | Ряд | Единица | Частота | Факт или прогноз | Дата загрузки |
| --- | --- | --- | --- | --- | --- |
| [support_data_v4.xlsx](../support_data_v4.xlsx) | Цена пшеницы MATIF | US$/т | Месячная | Факт | 2026-12-19 (UTC) |
| [support_data_v4.xlsx](../support_data_v4.xlsx) | DXY | Пункты индекса | Месячная | Факт и прогноз | 2026-12-19 (UTC) |
| [support_data_v4.xlsx](../support_data_v4.xlsx) | EUR/USD | Доллары США за евро | Месячная | Факт и прогноз | 2026-12-19 (UTC) |
| [support_data_v4.xlsx](../support_data_v4.xlsx) | Цена карбамида | US$/т | Месячная | Факт и прогноз | 2026-12-19 (UTC) |
| [support_data_v4.xlsx](../support_data_v4.xlsx) | Индекс продовольственных цен ФАО | Пункты, 2014–2016 = 100 | Месячная | Факт и прогноз | 2026-12-19 (UTC) |

Прогнозный блок выделен жёлтой заливкой и охватывает сентябрь 2026 — декабрь
2030 года. В ряду карбамида отсутствуют значения за март — июнь 2016 года.

## Внешние ряды

Даты ниже соответствуют проверенной загрузке. Команда `make collect` сохраняет
исходные выгрузки в `data/raw/external/`.

| Ссылка | Ряд | Единица | Частота | Факт или прогноз | Дата загрузки |
| --- | --- | --- | --- | --- | --- |
| [Pink Sheet, Всемирный банк](https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx) | Brent, природный газ в Европе, кукуруза, соевые бобы | USD/баррель, USD/млн БТЕ, USD/т, USD/т | Месячная | Факт, 1960-01 — 2026-11 | 2026-12-20 (UTC) |
| [Short-Term Energy Outlook, EIA](https://www.eia.gov/outlooks/steo/xls/STEO_m.xlsx) | Brent | USD/баррель | Месячная | Прогноз, 2026-12 — 2027-12 | 2026-12-20 (UTC) |
| [Commodity Markets Outlook, Всемирный банк](https://thedocs.worldbank.org/en/doc/2ac43f46629cf90c2ea5b8929a343593-0050012026/related/CMO-October-2026-Forecasts.xlsx) | Brent, природный газ в Европе, кукуруза, соевые бобы | USD/баррель, USD/млн БТЕ, USD/т, USD/т | Годовая | Факт, 2024–2025. Прогноз, 2026–2028 | 2026-12-20 (UTC) |
| [Банк России](https://www.cbr.ru/scripts/XML_dynamic.asp?date_req1=01%2F01%2F1998&date_req2=30%2F11%2F2026&VAL_NM_RQ=R01235) | Официальный курс USD/RUB | RUB/USD | Месячная | Факт, 1998-01 — 2026-11 | 2026-12-20 (UTC) |
| [Агрегированные результаты макроэкономического опроса Банка России](https://www.cbr.ru/Content/Document/File/144490/full.xlsx) | USD/RUB в среднем за год, медиана опроса декабря 2026 | RUB/USD | Годовая | Прогноз, 2026–2029 | 2026-12-20 (UTC) |
| [FRED, FEDFUNDS](https://fred.stlouisfed.org/data/FEDFUNDS) | Эффективная ставка по федеральным фондам | % | Месячная | Факт, 1954-07 — 2026-11 | 2026-12-20 (UTC) |
| [World Development Indicators](https://api.worldbank.org/v2/country/WLD/indicator/NY.GDP.MKTP.CD?format=json&per_page=100) | Мировой ВВП в текущих ценах | USD | Годовая | Факт, 1960–2025 | 2026-12-20 (UTC) |
| [World Economic Outlook, МВФ](https://www.imf.org/external/datamapper/api/v1/NGDPD/WEOWORLD) | Мировой ВВП в текущих ценах | USD | Годовая | Оценка и прогноз, 2026–2031 | 2026-12-20 (UTC) |
| [World Development Indicators](https://api.worldbank.org/v2/country/WLD/indicator/SP.POP.TOTL?format=json&per_page=100) | Население мира | Человек | Годовая | Факт, 1960–2025 | 2026-12-20 (UTC) |
| [World Population Prospects 2024, ООН](https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/CSV_FILES/WPP2024_Demographic_Indicators_Medium.csv.gz) | Население мира на 1 июля, средний вариант | Человек | Годовая | Прогноз, 2026–2100 | 2026-12-20 (UTC) |

Курс USD/RUB усреднён по опубликованным наблюдениям каждого завершённого месяца.
Годовые прогнозы котировок и курса доступны под идентификаторами с суффиксом
`_annual`. Для ставки ФРС в базе пока есть история. Прогнозы ФРС по
целевому диапазону на конец года измеряют другую величину, чем средняя за месяц
эффективная ставка FEDFUNDS. [Прогнозы ФРС, декабрь 2026](https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20261209.htm)

## USDA WASDE

| Ссылка | Ряд | Единица | Частота | Факт или прогноз | Дата загрузки |
| --- | --- | --- | --- | --- | --- |
| [Архив USDA WASDE](https://esmis.nal.usda.gov/publication/world-agricultural-supply-and-demand-estimates) | Мировые запасы пшеницы к потреблению | % | Год по сезону, выпуск ежемесячный | Факт и оценки прошлых сезонов, 1992/93 — 2025/26. Прогнозы, 1994/95 — 2026/27 | 2026-12-20 (UTC) |
| [Архив USDA WASDE](https://esmis.nal.usda.gov/publication/world-agricultural-supply-and-demand-estimates) | Мировые запасы кукурузы к потреблению | % | Год по сезону, выпуск ежемесячный | Факт и оценки прошлых сезонов, 1992/93 — 2025/26. Прогнозы, 1994/95 — 2026/27 | 2026-12-20 (UTC) |

Отношение рассчитано как мировые конечные запасы (`Ending Stocks`), делённые на
мировое внутреннее потребление (`Domestic Total`) и умноженные на 100. Например,
в сезоне 2026/27 октябрьский выпуск по пшенице даёт `276,04 / 827,90 × 100 = 33,34%`.
[Октябрь 2026, Excel](https://esmis.nal.usda.gov/sites/default/release-files/796099/wasde1026.xls)

Загружены 383 даты выпуска с 12 января 1995 по 10 декабря 2026 года. В этой
выборке отсутствуют октябрь 2013, январь 2019 и октябрь 2025. Импорт начинается
с текстовых выпусков 1995 года. Исторический формат виден в апрельском выпуске
2008 года. [Апрель 2008, текст](https://esmis.nal.usda.gov/sites/default/release-files/3t945q76s/d504rk670/td96k281z/wasde-04-09-2008.txt)

В `wasde_releases` сохранены исходные запасы и потребление в миллионах тонн,
статус USDA (`actual`, `estimated`, `projected`) и дата выпуска `issued_on`.
В `observations` дата `YYYY-01-01` служит меткой начала сезона `YYYY/YY`.
Для исторической проверки модели версии следует отбирать по `issued_on`.
