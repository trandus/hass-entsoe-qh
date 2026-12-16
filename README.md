# ENTSO-E energy prices for Home Assistant

A custom integration distributed through HACS. It displays wholesale day-ahead electricity prices from the ENTSO-E Transparency Platform for a selected bidding zone. A household tariff may have other charges and a different pricing formula.

## Installation and options

1. Use Home Assistant 2025.1 or later. Add this repository to HACS as a custom integration and install **ENTSO-E Energy Prices**.
2. Open **Settings → Devices & services → Add integration** and select **ENTSO-E Energy Prices**.
3. Enter your ENTSO-E API token, bidding zone, currency, energy unit and optional VAT. Poland is the default zone. For PLN, enter the number of PLN per EUR. EUR uses a rate of 1.
4. To change the settings, open **Settings → Devices & services → ENTSO-E Energy Prices → Configure**. Leave the token field blank to keep the current token.

The integration checks the API before saving changes. The price includes the configured currency conversion and VAT. The source price is EUR/MWh; for a kWh price the integration divides it by 1,000. PLN conversion uses the configured rate.

## Schedule and current price

The integration requests day-ahead A44 data at startup and every 30 minutes. It decodes variable price blocks and uses the market calendar to split delivery days. Poland uses Europe/Warsaw. Other bidding zones use the existing Europe/Brussels calendar. Intervals have explicit UTC start and end times. For Poland, a complete 15-minute day contains 92, 96 or 100 intervals depending on daylight saving time.

The current price changes at a delivery boundary using the locally saved schedule. If a download fails, a cached price remains usable while its delivery interval covers the current time. Without a covering interval the sensor state is unknown. The cache is scoped to the entry and pricing settings.

For a new English-language setup, look for **ENTSO-E Energy Price Schedule** (default entity ID `sensor.entso_e_energy_price_schedule`). An existing entity registry or multiple entries can affect entity IDs. The state is the current native market price in the configured unit. Use these attributes for a dashboard:

| Attribute | Meaning |
|---|---|
| `schedule_timezone` | IANA timezone used for delivery dates |
| `schedule_days.today`, `schedule_days.tomorrow` | Delivery `date` (YYYY-MM-DD), completeness `status` (complete, partial or no_data), and full `intervals` |
| `intervals` | Ordered triples `[start UTC, end UTC, price]` in the sensor's unit, with the end excluded |
| `resolution_minutes` | Native market interval length when available |
| `fetch_status` | Last fetch result (ok, no_data, auth_error, error or rate_limited) |
| `last_success` | UTC timestamp of the last successful price download |

Use the full schedule for a calendar-day chart. For ApexCharts Card 3.0, use `graph_span: 2d` with `span.start: day` in the market timezone, and a `data_generator` that builds the series from the interval boundaries. Use a step line that breaks at gaps. Read the unit from the schedule sensor and allow negative prices. When today's data is available and tomorrow's list is empty following a successful fetch, display a message that tomorrow's prices are not yet published. Keep the latest fetch result visible to distinguish this from a failed refresh.

The bulk schedule is excluded from Recorder. Existing 15-, 30- and 60-minute price sensors retain their entity IDs and their compact `prices_today` / `prices_tomorrow` samples of up to 10 values per day. Use the schedule entity for new charts. The hourly price may be a time-weighted average of a complete set of shorter intervals.

## Dashboard example

This example reproduces the Climate dashboard's Polish-language status, two-day chart, and 90-day history chart. Install [ApexCharts Card](https://github.com/RomRider/apexcharts-card) 3.0, [stack-in-card](https://github.com/custom-cards/stack-in-card), and [card-mod](https://github.com/thomasloven/lovelace-card-mod) with HACS and add their dashboard resources. Add the YAML below to a dashboard using the card editor's **Show code editor**. Replace every occurrence of `sensor.entso_e_energy_price_schedule` with your actual schedule entity ID.

Set the Home Assistant and browser timezones to the market timezone (for Poland, `Europe/Warsaw`); the two-day axis starts at local midnight. The chart uses the entity's configured currency and unit, supports negative prices, and leaves gaps where prices are missing. The status card distinguishes unpublished tomorrow prices from download failures. Labels are in Polish and can be translated.

The vertical marker separates tomorrow from today. The green and red labels mark the lowest and highest available prices across both days, rounded to two decimal places. They include both series even if one is hidden using the legend.

The light gray shading marks night, using `sun.sun` for the next sunrise and sunset. Adjacent days reuse those times approximately. To disable the shading, replace `sun.sun` with an empty string in each `sunEntity` declaration; to use another compatible entity, replace it with that entity ID. All declarations must use the same value. If the entity or its next sunrise or sunset is unavailable, the shading is hidden.

The history chart uses Recorder's long-term daily minimum, mean and maximum statistics for the schedule sensor. Today's values cover only the data recorded so far. The chart only shows statistics recorded since the sensor was available; it does not fetch earlier prices from ENTSO-E. Missing data can leave gaps, and the daily statistics do not show when each extreme occurred.

```yaml
type: custom:stack-in-card
cards:
- type: markdown
  entity_id: sensor.entso_e_energy_price_schedule
  content: |-
    {%- set source = 'sensor.entso_e_energy_price_schedule' -%}
    {%- set price = states(source) -%}
    {%- set unit = state_attr(source, 'unit_of_measurement') -%}
    {%- set days = state_attr(source, 'schedule_days') or {} -%}
    {%- set fetch = state_attr(source, 'fetch_status') -%}
    {%- set success = as_datetime(state_attr(source, 'last_success'), none) -%}
    Cena bieżąca:&nbsp;{%- if is_number(price) and unit -%}**{{ price }} {{ unit }}**{%- else -%}brak danych{%- endif -%}
    {%- if fetch == 'auth_error' -%}
    <br>ENTSO-E odrzuciło dane logowania.
    {%- elif fetch == 'rate_limited' -%}
    <br>ENTSO-E ograniczyło liczbę zapytań.
    {%- elif fetch == 'error' -%}
    <br>Nie udało się odświeżyć cen z ENTSO-E.
    {%- elif fetch == 'no_data' -%}
    <br>ENTSO-E nie zwróciło cen przy ostatnim pobraniu.
    {%- endif -%}
    {%- if days.get('today', {}).get('status') == 'partial' -%}
    <br>Dziś dostępna jest tylko część cen.
    {%- elif days.get('today', {}).get('status') == 'no_data' -%}
    <br>Brak cen na dziś.
    {%- endif -%}
    {%- if days.get('tomorrow', {}).get('status') == 'complete' and days.get('tomorrow', {}).get('date') == (now().date() + timedelta(days=1)).isoformat() -%}
    <br>**Ceny na jutro są już dostępne.**
    {%- elif days.get('tomorrow', {}).get('status') == 'partial' -%}
    <br>Jutro dostępna jest tylko część cen.
    {%- elif days.get('tomorrow', {}).get('status') == 'no_data' -%}
    <br>{%- if fetch == 'ok' -%}Jutrzejsze ceny nie zostały jeszcze opublikowane.{%- else -%}Brak cen na jutro.{%- endif -%}
    {%- endif -%}
    {%- if success -%}
    <br>Ostatnie udane pobranie: **{{ as_local(success).strftime('%d.%m.%Y %H:%M') }}**.
    {%- endif -%}
  title: Ceny hurtowe · dziś i jutro
- type: custom:apexcharts-card
  header:
    show: false
  locale: pl
  hours_12: false
  graph_span: 2d
  span:
    start: day
  update_interval: 1min
  now:
    show: true
    label: Teraz
  modern_tooltip:
    custom: |-
      [[[
        const bounds = rows[0]?.point?.[2];
        if (!bounds) return;
        const formatter = new Intl.DateTimeFormat('pl-PL', {
          timeZone: hass.states['sensor.entso_e_energy_price_schedule']?.attributes?.schedule_timezone,
          day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
          hourCycle: 'h23', timeZoneName: 'shortOffset',
        });
        return `<div class="apexcharts-tooltip-title">${formatter.format(bounds.from)} – ${formatter.format(bounds.to)}</div>`
          + rows.map(row => row.html).join('');
      ]]]
  yaxis:
  - decimals: 3
    apex_config:
      title:
        text: '[[[ return states[''sensor.entso_e_energy_price_schedule'']?.attributes?.unit_of_measurement ?? '''';
          ]]]'
  apex_config:
    legend:
      show: true
    annotations:
      points: |-
        [[[
          const schedule = states['sensor.entso_e_energy_price_schedule']?.attributes;
          if (!schedule?.schedule_timezone) return [];
          const start = new Date();
          start.setHours(0, 0, 0, 0);
          const calendarDate = new Intl.DateTimeFormat('sv-SE', { timeZone: schedule.schedule_timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(start);
          const date = new Date(`${calendarDate}T00:00:00Z`);
          const intervals = [];
          for (const [index, name] of ['today', 'tomorrow'].entries()) {
            const day = schedule.schedule_days?.[name];
            if (day?.date === date.toISOString().slice(0, 10)) {
              for (const [fromText, toText, price] of day.intervals ?? []) {
                const from = Date.parse(fromText);
                const to = Date.parse(toText);
                if (Number.isFinite(from) && Number.isFinite(to) && to > from && Number.isFinite(price)) {
                  intervals.push({ x: from + (to - from) / 2, y: price, seriesIndex: index });
                }
              }
            }
            date.setUTCDate(date.getUTCDate() + 1);
          }
          if (!intervals.length) return [];
          const min = intervals.reduce((a, b) => b.y < a.y ? b : a);
          const max = intervals.reduce((a, b) => b.y > a.y ? b : a);
          return [min, max].map((point, index) => ({
            ...point,
            marker: { size: 3, fillColor: '#ffffff', strokeColor: point.seriesIndex ? '#ff9800' : '#1976d2' },
            label: {
              text: point.y.toFixed(2), offsetX: 20, offsetY: 18,
              borderColor: 'var(--card-background-color)', borderWidth: 2,
              style: { background: index ? '#9b1c1c' : '#176b3a', color: '#ffffff' },
            },
          }));
        ]]]
      xaxis: |-
        [[[
          const graphStart = new Date();
          graphStart.setHours(0, 0, 0, 0);
          const graphEnd = new Date(graphStart);
          graphEnd.setDate(graphEnd.getDate() + 2);
          graphEnd.setMilliseconds(graphEnd.getMilliseconds() - 1);
          const sun = states['sun.sun']?.attributes;
          const sunset = sun?.next_setting ? new Date(sun.next_setting) : new Date(NaN);
          const sunrise = sun?.next_rising ? new Date(sun.next_rising) : new Date(NaN);
          const ranges = [];
          if (Number.isFinite(sunset.getTime()) && Number.isFinite(sunrise.getTime())) {
            // Approximate neighbouring nights using the next sunset and sunrise.
            if (sunrise <= sunset) sunrise.setDate(sunrise.getDate() + 1);
            for (const offset of [-3, -2, -1, 0, 1]) {
              const start = new Date(sunset), end = new Date(sunrise);
              start.setDate(start.getDate() + offset);
              end.setDate(end.getDate() + offset);
              const x = start.getTime(), x2 = end.getTime();
              if (x2 > graphStart.getTime() && x < graphEnd.getTime()) ranges.push({ x, x2,
                fillColor: '#e1e4e9', opacity: 0.25, borderColor: 'transparent' });
            }
          }
          const midnight = new Date(graphStart);
          midnight.setDate(midnight.getDate() + 1);
          ranges.push({ x: midnight.getTime(), borderColor: '#b7bec7', strokeDashArray: 3,
            label: { text: 'Jutro', offsetX: 14, borderColor: 'var(--card-background-color)',
              borderWidth: 2, style: { color: '#ff9800', background: '#e5e7eb' } } });
          return ranges;
        ]]]
  all_series_config:
    type: line
    curve: stepline
    extend_to: false
    float_precision: 4
    show:
      legend_value: false
  series:
  - entity: sensor.entso_e_energy_price_schedule
    name: Dziś
    color: '#1976d2'
    data_generator: |-
      const schedule = entity?.attributes;
      const day = schedule?.schedule_days?.today;
      if (!day?.intervals?.length || !schedule.schedule_timezone) return [];

      // Match the chart's delivery date, even if an old state survives midnight.
      const calendarDate = new Intl.DateTimeFormat('sv-SE', {
        timeZone: schedule.schedule_timezone, year: 'numeric', month: '2-digit', day: '2-digit',
      }).format(start);
      const expectedDay = new Date(`${calendarDate}T00:00:00Z`);
      expectedDay.setUTCDate(expectedDay.getUTCDate() + 0);
      if (day.date !== expectedDay.toISOString().slice(0, 10)) return [];

      const intervals = day.intervals
        .map(([from, to, price]) => [Date.parse(from), Date.parse(to), price])
        .filter(([from, to, price]) => Number.isFinite(from) && Number.isFinite(to) && to > from && Number.isFinite(price))
        .sort(([first], [second]) => first - second);

      const points = [];
      for (const [index, [from, to, price]] of intervals.entries()) {
        const previousEnd = intervals[index - 1]?.[1];
        if (previousEnd === undefined || from - 1 > previousEnd) {
          points.push([from - 1, null]);
        }
        // The tooltip picks the nearest sample, so bracket both ends of each price.
        const bounds = { from, to };
        points.push([from, price, bounds], [to - 1, price, bounds]);
        if (intervals[index + 1]?.[0] !== to) {
          points.push([to, null]);
        }
      }
      return points;
  - entity: sensor.entso_e_energy_price_schedule
    name: Jutro
    color: '#ff9800'
    data_generator: |-
      const schedule = entity?.attributes;
      const day = schedule?.schedule_days?.tomorrow;
      if (!day?.intervals?.length || !schedule.schedule_timezone) return [];

      // Match the chart's delivery date, even if an old state survives midnight.
      const calendarDate = new Intl.DateTimeFormat('sv-SE', {
        timeZone: schedule.schedule_timezone, year: 'numeric', month: '2-digit', day: '2-digit',
      }).format(start);
      const expectedDay = new Date(`${calendarDate}T00:00:00Z`);
      expectedDay.setUTCDate(expectedDay.getUTCDate() + 1);
      if (day.date !== expectedDay.toISOString().slice(0, 10)) return [];

      const intervals = day.intervals
        .map(([from, to, price]) => [Date.parse(from), Date.parse(to), price])
        .filter(([from, to, price]) => Number.isFinite(from) && Number.isFinite(to) && to > from && Number.isFinite(price))
        .sort(([first], [second]) => first - second);

      const points = [];
      for (const [index, [from, to, price]] of intervals.entries()) {
        const previousEnd = intervals[index - 1]?.[1];
        if (previousEnd === undefined || from - 1 > previousEnd) {
          points.push([from - 1, null]);
        }
        // The tooltip picks the nearest sample, so bracket both ends of each price.
        const bounds = { from, to };
        points.push([from, price, bounds], [to - 1, price, bounds]);
        if (intervals[index + 1]?.[0] !== to) {
          points.push([to, null]);
        }
      }
      return points;
- type: heading
  heading: Historia cen · ostatnie 90 dni
  card_mod:
    style: |-
      ha-card {
        border: 0;
        box-sizing: border-box;
        padding-inline: 20px !important;
      }
      ha-card > .container {
        gap: 8px;
        padding: 16px 0 4px !important;
      }
      .container .content:not(:only-child) {
        flex: 1 1 auto;
        max-width: none;
        min-width: 0;
      }
      .content.title {
        font-size: 18px;
      }
      .badges {
        flex: 0 0 auto;
        padding: 3px 9px;
        border-radius: 999px;
        background: color-mix(in srgb, var(--primary-text-color) 7%, transparent);
      }
      .badges-row {
        font-size: 13px;
      }
- type: custom:apexcharts-card
  graph_span: 90d
  locale: pl
  header:
    show: false
  series:
  - entity: sensor.entso_e_energy_price_schedule
    name: Minimum
    color: '#176b3a'
    stroke_width: 2
    statistics:
      type: min
      period: day
      align: start
    extend_to: false
    float_precision: 3
    show:
      legend_value: false
  - entity: sensor.entso_e_energy_price_schedule
    name: Średnia
    color: '#5078d7'
    stroke_width: 3
    statistics:
      type: mean
      period: day
      align: start
    extend_to: false
    float_precision: 3
    show:
      legend_value: false
  - entity: sensor.entso_e_energy_price_schedule
    name: Maksimum
    color: '#9b1c1c'
    stroke_width: 2
    statistics:
      type: max
      period: day
      align: start
    extend_to: false
    float_precision: 3
    show:
      legend_value: false
  yaxis:
  - min: '|-0.01|'
    max: '|+0.01|'
    decimals: 3
  apex_config:
    markers:
      size: 3
    legend:
      show: true
```

## How to test

Run the local suite from the integration repository in a Python environment with pytest, assertpy and tzdata. This command uses only synthetic data and does not need a token or a Home Assistant instance:

```console
python -m pip install pytest==8.4.2 assertpy==1.1 tzdata==2025.2
python -m pytest -m "not integration"
```

The suite covers A03 gaps and repeated prices, local delivery days including daylight saving time, price conversion, configuration validation, and cached prices across a delivery boundary and a restart. Runtime tests use controlled substitutes for HA services. Tests that require Home Assistant may be skipped when it is absent.

For an optional live smoke test, provide a valid token through the local `ENTSOE_API_KEY` environment variable and run `python -m pytest -m integration tests/test_entsoe_api_integration.py`. This contacts ENTSO-E for the Polish zone. The larger suite in `tests/test_entsoe_api_live.py` queries every listed zone and depends on its data being available.

After installing the new integration on a test HA instance, open the device under **Settings → Devices & services → ENTSO-E Energy Prices** and identify its schedule entity. Check that the dashboard shows the same unit and current price, that the first and last published intervals match the ENTSO-E delivery day, and that tomorrow appears only when published. For the Polish chart, set the HA and browser timezones to Europe/Warsaw when checking daylight saving time. Verify that brief loss of connectivity keeps a valid interval visible with a download error, and that actual gaps remain empty. Compare a negative price against the source rather than relying on the shape of the chart alone.

## Preparing an update

Prepare every integration update as a coherent release so that HACS can detect it and users can understand what changed:

1. Review the complete changes since the previous published release, including changes in both repositories. Keep `custom_components/entsoe_qh` identical in this repository and the `ha-config` copy. Check Home Assistant compatibility, migration of existing installations, and changes to entities, attributes or dashboard examples.
2. Select a new version and set the same version in `custom_components/entsoe_qh/manifest.json` and the new entry in `CHANGELOG.md`. Replace an `unreleased` heading when releasing; keep existing release history. Explain user-visible changes, fixes, breaking changes, required migration steps, and compatibility requirements where applicable. Include the whole release, not just the last iteration.
3. Run the relevant offline tests described above and the applicable integration and Home Assistant validation checks. Report skipped checks and their limits. Verify the committed release content contains the integration directory, manifest and documentation, without secrets or generated files.
4. Prepare a GitHub Release for the exact commit to publish, using a version tag matching the manifest and changelog. Include clear release notes based on the complete changelog entry, particularly upgrade and breaking-change instructions. A Git tag alone is not a GitHub Release. The repository owner performs Git commits, tags, pushes and release publication.
5. After publication, confirm that HACS sees the intended release and version. Install it on a test Home Assistant instance when available, restart Home Assistant as needed, and confirm the integration loads, existing configuration and entities remain available, and prices update. Distinguish a verified installation from a release that has only been prepared or published.

HACS can also follow the default branch and display a short commit ID when there are no GitHub releases. Published releases provide named versions and release notes; creating a release may change what HACS offers as the latest version. Check the installed version and release selection before switching an existing installation. See the [HACS integration publishing requirements](https://hacs.xyz/docs/publish/integration/) and [versioning rules](https://hacs.xyz/docs/publish/start/#versions).

## License

Released under the MIT License.
