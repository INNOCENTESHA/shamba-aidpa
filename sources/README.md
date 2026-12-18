# Data sources for the advisor's tools

Shamba AI's tools read these CSV files. They ship **empty (header row only) on purpose**:
the advisor must never quote a product, price or forecast that a person has not entered from an
official source. When a file has no matching row, the tool says so and the advisor tells the
farmer where to check instead.

| File | Fill it from | Used by tool |
|---|---|---|
| `tphpa_register.csv` | The TPHPA (Tanzania Plant Health and Pesticides Authority) register of registered pesticides | `check_tphpa_register` |
| `market_prices.csv` | Ministry of Agriculture / market price bulletins, cooperative (AMCOS) prices; one row per crop, market and date | `get_market_price` |
| `seasonal_forecast.csv` | The TMA (Tanzania Meteorological Authority) seasonal outlook (masika, vuli, msimu) for each region | `get_rain_forecast` |

Rules:
- Always fill the `source` column (bulletin name and date, or a URL) and, for prices, the `date` column.
- Prices older than 30 days are shown to the farmer as possibly out of date.
- No restart is needed: each tool call reads the file fresh.
