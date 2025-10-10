# ENTSO-E energy price integration

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)

Home Assistant integration distributed through HACS that retrieves quarter-hour electricity prices from the ENTSO-E API.

**Current version:** 0.3.4

## Features

- Automatic download of the A44 document for the current and next day (CET/CEST) every 30 minutes.
- Support for PT15M resolution (96 points per day) and calculation of an hourly average.
- Conversion of EUR/MWh prices to the selected currency (EUR or PLN) and energy unit (kWh or MWh).
- Optional VAT markup and custom exchange rate configuration.
- Two sensors available:
  - `15-minute energy price` – current price for the ongoing 15-minute slot.
  - `Hourly energy price` – average price for the current hour (four quarter-hour points).
- Sensor attributes expose compact price lists for today and tomorrow in the `[timestamp, value, price_eur_mwh]` format via
  the `prices_today`, `prices_tomorrow`, `hour_prices_today` and `hour_prices_tomorrow` keys. The booleans
  `raw_prices_included` and `tomorrow_prices_included` indicate whether the raw ENTSO-E values and next-day dataset are
  present in the payload.

## Installation

1. Add this repository to HACS as a custom repository.
2. Install the `ENTSO-E Energy Prices` integration.
3. In Home Assistant, go to `Settings → Devices & Services → Add Integration` and select `ENTSO-E Energy Prices`.

   ![ENTSO-E integration add window](images/add_integration_window.png)
4. Provide your ENTSO-E API token (required) and configure the remaining parameters (area, currency, exchange rate, VAT).

## Configuration

| Field | Description |
| ----- | ----------- |
| API token | Required security token obtained from the ENTSO-E portal. |
| Area (country and tariff) | Select the ENTSO-E bidding zone from the dropdown list. The default is `10YPL-AREA-----S` for Poland. |
| Price currency | EUR or PLN. |
| Energy unit | kWh or MWh. |
| Exchange rate versus EUR | Required when using a currency other than EUR. |
| VAT rate (%) | Optional VAT percentage added to the calculated price. |

## Price charts

The `prices_today` / `hour_prices_today` and `prices_tomorrow` / `hour_prices_tomorrow` attributes provide price points in the
`[timestamp, value, price_eur_mwh]` format, where `timestamp` represents the UTC epoch. The order of the fields is described by
the `prices_fields` and `hour_price_fields` attributes. When the Home Assistant attribute size limit (16 KiB) is reached, the
integration automatically removes the raw price column, drops the next-day payload or trims the list and marks the response with
`data_truncated = true`. The lists can be consumed by `statistics-graph`, `apexcharts-card` or any other visualization tool to
display price history and forecasts.

## License

Released under the MIT License.
