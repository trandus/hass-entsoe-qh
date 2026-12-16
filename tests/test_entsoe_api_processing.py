from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import pytest

from custom_components.entsoe_qh.shared.api import (
    EntsoeApiClient,
    EntsoeApiError,
    EntsoeAuthError,
    EntsoeNoDataError,
    EntsoeRateLimitError,
    PricePoint,
)
from custom_components.entsoe_qh.shared.constants import (
    ATTR_DURATION_MINUTES,
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_PRICE_FIELDS,
    ATTR_PRICE_ID,
    ATTR_PRICE_START,
    ATTR_RAW_PRICE,
    ATTR_SERIES,
    ATTR_UPDATED_AT,
    ATTR_VALUE,
    DEFAULT_CURRENCY,
    DEFAULT_DOMAIN,
    DEFAULT_ENERGY_UNIT,
)
from assertpy import assert_that


SAMPLE_XML = """
<Publication_MarketDocument xmlns="urn:entsoe.eu:wgedi:schema">
  <TimeSeries>
    <Period>
      <timeInterval>
        <start>2024-01-01T00:00Z</start>
        <end>2024-01-01T01:00Z</end>
      </timeInterval>
      <resolution>PT15M</resolution>
      <Point>
        <position>1</position>
        <price.amount>100</price.amount>
      </Point>
      <Point>
        <position>2</position>
        <price.amount>200</price.amount>
      </Point>
      <Point>
        <position>3</position>
        <price.amount>300</price.amount>
      </Point>
      <Point>
        <position>4</position>
        <price.amount>400</price.amount>
      </Point>
    </Period>
    <Period>
      <timeInterval>
        <start>2024-01-02T00:00Z</start>
        <end>2024-01-02T01:00Z</end>
      </timeInterval>
      <resolution>PT15M</resolution>
      <Point>
        <position>1</position>
        <price.amount>500</price.amount>
      </Point>
      <Point>
        <position>2</position>
        <price.amount>600</price.amount>
      </Point>
      <Point>
        <position>3</position>
        <price.amount>700</price.amount>
      </Point>
      <Point>
        <position>4</position>
        <price.amount>800</price.amount>
      </Point>
    </Period>
  </TimeSeries>
</Publication_MarketDocument>
""".strip()


def _expected_value(price: int, rate: Decimal, vat: Decimal) -> float:
    value = (Decimal(price) / Decimal("1000")) * rate
    value *= (Decimal("1") + vat / Decimal("100"))
    value = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return float(value)


def _client(**options) -> EntsoeApiClient:
    return EntsoeApiClient(**{
        "session": None,
        "security_token": "fixture",
        "domain": DEFAULT_DOMAIN,
        "currency": DEFAULT_CURRENCY,
        "energy_unit": DEFAULT_ENERGY_UNIT,
        "vat": 0.0,
        "currency_rate": 1.0,
        **options,
    })


def test_get_converted_prices_returns_expected_structure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    captured: dict[str, str] = {}

    async def fake_fetch(self: EntsoeApiClient, start: str, end: str) -> str:
        captured["start"] = start
        captured["end"] = end
        return SAMPLE_XML

    monkeypatch.setattr(EntsoeApiClient, "_fetch_prices_xml", fake_fetch)
    vat = Decimal("21")
    rate = Decimal("0.5")
    client = _client(currency="PLN", vat=float(vat), currency_rate=float(rate))

    now = datetime(2024, 1, 1, 0, 30, tzinfo=timezone.utc)

    # Act
    data = asyncio.run(client.get_converted_prices(now))

    # Assert
    assert_that(captured["start"]).is_equal_to("202312312300")
    assert_that(captured["end"]).is_equal_to("202401022300")
    assert_that(data["unit"]).is_equal_to("PLN/kWh")
    assert_that(data).contains(ATTR_UPDATED_AT)

    series = data[ATTR_SERIES]
    assert_that(series).is_instance_of(dict)
    assert_that(series).contains("quarter_hour")
    assert_that(series).contains("hour")
    assert_that(series).is_length(2)

    quarter_series = series["quarter_hour"]
    assert_that(quarter_series).is_instance_of(dict)
    today_prices = quarter_series[ATTR_PRICES_TODAY]
    tomorrow_prices = quarter_series[ATTR_PRICES_TOMORROW]
    assert_that(today_prices[ATTR_DURATION_MINUTES]).is_equal_to(15)
    assert_that(tomorrow_prices[ATTR_DURATION_MINUTES]).is_equal_to(15)

    expected_today = [
        _expected_value(item, rate, vat) for item in (100, 200, 300, 400)
    ]
    expected_tomorrow = [
        _expected_value(item, rate, vat) for item in (500, 600, 700, 800)
    ]

    assert_that(today_prices[ATTR_VALUE]).is_equal_to(expected_today)
    assert_that(tomorrow_prices[ATTR_VALUE]).is_equal_to(expected_tomorrow)
    assert_that(today_prices[ATTR_PRICE_START][0]).is_equal_to("2024-01-01T00:00:00+00:00")
    assert_that(tomorrow_prices[ATTR_PRICE_START][0]).is_equal_to("2024-01-02T00:00:00+00:00")
    assert_that(today_prices[ATTR_PRICE_ID]).is_length(4)
    assert_that(tomorrow_prices[ATTR_PRICE_ID]).is_length(4)

    hour_series = series["hour"]
    assert_that(hour_series).is_instance_of(dict)
    assert_that(hour_series[ATTR_PRICES_TODAY][ATTR_VALUE]).is_equal_to([
        _expected_value(250, rate, vat)
    ])
    assert_that(hour_series[ATTR_PRICES_TOMORROW][ATTR_VALUE]).is_equal_to([
        _expected_value(650, rate, vat)
    ])
    assert_that(hour_series["current"]).is_equal_to(
        _expected_value(250, rate, vat)
    )
    assert_that(hour_series["current_is_derived"]).is_true()
    assert_that(quarter_series["current"]).is_equal_to(expected_today[2])
    assert data["current"] == expected_today[2]
    assert data["schedule_days"]["today"]["status"] == "partial"

    assert_that("half_hour" in series).is_false()

    fields = data[ATTR_PRICE_FIELDS]
    assert_that(fields).is_equal_to([
        ATTR_PRICE_ID,
        ATTR_PRICE_START,
        ATTR_VALUE,
        ATTR_RAW_PRICE,
    ])


SAMPLE_HOURLY_XML = """
<Publication_MarketDocument xmlns="urn:entsoe.eu:wgedi:schema">
  <TimeSeries>
    <Period>
      <timeInterval>
        <start>2024-01-01T00:00Z</start>
        <end>2024-01-01T02:00Z</end>
      </timeInterval>
      <resolution>PT60M</resolution>
      <Point>
        <position>1</position>
        <price.amount>120</price.amount>
      </Point>
      <Point>
        <position>2</position>
        <price.amount>180</price.amount>
      </Point>
    </Period>
  </TimeSeries>
</Publication_MarketDocument>
""".strip()


def test_get_converted_prices_with_hourly_resolution_returns_only_hour_series(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    async def fake_fetch(self: EntsoeApiClient, start: str, end: str) -> str:  # noqa: ARG001
        return SAMPLE_HOURLY_XML

    monkeypatch.setattr(EntsoeApiClient, "_fetch_prices_xml", fake_fetch)
    client = _client(currency_rate=4.2)

    now = datetime(2024, 1, 1, 0, 30, tzinfo=timezone.utc)

    # Act
    data = asyncio.run(client.get_converted_prices(now))

    # Assert
    series = data[ATTR_SERIES]
    assert_that(series).contains("hour")
    assert_that(series).is_length(1)
    assert_that("quarter_hour" in series).is_false()
    assert_that("half_hour" in series).is_false()

    hour_series = series["hour"]
    today_values = hour_series[ATTR_PRICES_TODAY][ATTR_VALUE]
    assert_that(today_values).is_equal_to([0.12, 0.18])
    assert_that(hour_series["current"]).is_equal_to(0.12)
    assert_that(hour_series["current_is_derived"]).is_false()


def test_get_converted_prices_without_values_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    async def fake_fetch(self: EntsoeApiClient, start: str, end: str) -> str:  # noqa: ARG001
        return "<Publication_MarketDocument></Publication_MarketDocument>"

    monkeypatch.setattr(EntsoeApiClient, "_fetch_prices_xml", fake_fetch)
    with pytest.raises(EntsoeApiError, match="no matching series"):
        asyncio.run(_client().get_converted_prices(datetime(2024, 1, 1, tzinfo=timezone.utc)))


def _period(start, end, positions, resolution="PT15M"):
    points = []
    for position, price in positions:
        value = f"<price.amount>{price}</price.amount>" if price is not None else ""
        points.append(f"<Point><position>{position}</position>{value}</Point>")
    return f"""
        <Period>
            <timeInterval><start>{start}</start><end>{end}</end></timeInterval>
            <resolution>{resolution}</resolution>
            {''.join(points)}
        </Period>
    """


def _document(
    *periods, curve="A03", revision=1, currency="EUR", unit="MWH",
    document_id="fixture", domain=DEFAULT_DOMAIN, contract="A01",
):
    return f"""
        <Publication_MarketDocument xmlns="urn:market">
            <mRID>{document_id}</mRID><revisionNumber>{revision}</revisionNumber>
            <TimeSeries>
                <in_Domain.mRID>{domain}</in_Domain.mRID>
                <out_Domain.mRID>{domain}</out_Domain.mRID>
                <contract_MarketAgreement.type>{contract}</contract_MarketAgreement.type>
                <currency_Unit.name>{currency}</currency_Unit.name>
                <price_Measure_Unit.name>{unit}</price_Measure_Unit.name>
                <curveType>{curve}</curveType>
                {''.join(periods)}
            </TimeSeries>
        </Publication_MarketDocument>
    """


def test_variable_blocks_preserve_repeated_prices_zero_and_real_gaps(monkeypatch):
    period = _period(
        "2025-10-01T22:00Z", "2025-10-02T00:00Z",
        [(1, "-0.012"), (3, None), (6, "0"), (0, "9"), (9, "9")],
    )

    async def fetch(*_):
        return _document(period, unit="KWH")

    monkeypatch.setattr(EntsoeApiClient, "_fetch_prices_xml", fetch)
    client = _client()
    gap = datetime.fromisoformat("2025-10-01T22:30Z")
    data = asyncio.run(client.get_converted_prices(gap))
    today = data["schedule_days"]["today"]
    assert today["date"] == "2025-10-02"
    assert today["status"] == "partial"
    assert [point[2] for point in today["intervals"]] == [-0.012, -0.012, 0, 0, 0]
    assert today["intervals"][-1][1] == "2025-10-02T00:00:00+00:00"
    assert data["current"] is None
    raw = asyncio.run(client.fetch_market_data(gap))
    assert client.build_payload(raw, gap - timedelta(minutes=15))["current"] == -0.012
    assert client.build_payload(raw, gap + timedelta(minutes=45))["current"] == 0


def test_fixed_slots_do_not_fill_missing_position():
    period = _period(
        "2025-10-01T22:00Z", "2025-10-01T23:00Z", [(1, "10"), (3, "NaN"), (4, "0")],
    )
    points = _client()._parse_prices(_document(period, curve="A01"))
    assert [point.price_eur_mwh for point in points] == [Decimal(10), None, None, Decimal(0)]


def test_duplicate_blocks_and_newest_document_revision():
    start, end = "2025-10-01T22:00Z", "2025-10-01T23:00Z"
    old = _document(_period(start, end, [(1, "20")]))
    new = _document(_period(start, end, [(1, "30")]), revision=2)
    other = _document(_period(start, end, [(1, "30"), (4, "40")]), document_id="other")
    values = _client()._parse_prices(f"<Envelope>{old}{new}{new}{other}</Envelope>")
    assert [point.price_eur_mwh for point in values] == [Decimal(30)] * 3 + [None]


def test_unrelated_contract_or_zone_does_not_conflict_with_selected_market():
    start, end = "2025-10-01T22:00Z", "2025-10-01T23:00Z"
    expected = _document(_period(start, end, [(1, "20")]))
    intraday = _document(_period(start, end, [(1, "50")]), document_id="intraday", contract="A07")
    other_zone = _document(
        _period(start, end, [(1, "70")]), document_id="other", domain="10YBE----------2",
    )
    points = _client()._parse_prices(f"<Envelope>{expected}{intraday}{other_zone}</Envelope>")
    assert [point.price_eur_mwh for point in points] == [Decimal(20)] * 4


def test_explicit_non_eur_price_is_rejected_without_using_an_inapplicable_rate():
    period = _period("2025-10-01T22:00Z", "2025-10-01T23:00Z", [(1, "10")])
    with pytest.raises(EntsoeApiError, match="no matching series priced in EUR"):
        _client(currency="PLN", currency_rate=4.2)._parse_prices(_document(period, currency="GBP"))


@pytest.mark.parametrize(
    ("market_day", "count", "start", "end"),
    [
        ("2025-03-30", 92, "2025-03-29T23:00Z", "2025-03-30T22:00Z"),
        ("2025-07-14", 96, "2025-07-13T22:00Z", "2025-07-14T22:00Z"),
        ("2025-10-26", 100, "2025-10-25T22:00Z", "2025-10-26T23:00Z"),
    ],
)
def test_full_market_days_cover_local_midnight_and_both_dst_transitions(
    market_day, count, start, end, monkeypatch,
):
    market_date = date.fromisoformat(market_day)
    lower, upper = datetime.fromisoformat(start), datetime.fromisoformat(end)
    previous_start = lower - timedelta(hours=1)
    xml = _document(
        _period(previous_start.isoformat(), lower.isoformat(), [(1, 10)]),
        _period(start, end, [(1, 20)]),
    )

    async def fetch(*_):
        return xml

    monkeypatch.setattr(EntsoeApiClient, "_fetch_prices_xml", fetch)
    client = _client()
    assert client.market_day_bounds(market_date) == (lower, upper)
    assert client.market_date(lower) == market_date
    assert client.market_date(lower - timedelta(seconds=1)) != market_date
    raw = asyncio.run(client.fetch_market_data(lower))
    assert len(raw) == count  # Prices before the requested midnight are trimmed.
    result = client.build_payload(raw, lower)
    assert result["schedule_timezone"] == "Europe/Warsaw"
    assert result["schedule_days"]["today"]["status"] == "complete"
    assert result["schedule_days"]["tomorrow"]["status"] == "no_data"
    assert result["schedule_days"]["today"]["intervals"][-1][1] == upper.isoformat()


def test_market_calendar_fallback_resolves_each_midnight_independently():
    client = _client()
    client._market_timezone = None
    lower, upper = client.market_day_bounds(date(2025, 10, 26))
    assert upper - lower == timedelta(hours=25)
    assert client.market_date(lower) == date(2025, 10, 26)
    assert client.market_date(upper) == date(2025, 10, 27)


def test_hourly_fallback_uses_complete_single_resolution_and_fills_other_native_hours():
    start = datetime.fromisoformat("2025-10-02T00:00Z")
    raw = [PricePoint(start, Decimal(400), 60)]
    raw += [
        PricePoint(start + timedelta(minutes=minute), Decimal(value), resolution)
        for minute, value, resolution in (
            (60, 100, 15), (75, 200, 15), (90, 300, 15), (105, 400, 15),
            (60, 900, 30), (90, 900, 30),  # Overlap must not skew the 15 minute average.
            (120, 100, 15), (150, 100, 30),  # But these do not cover a full hour.
            (180, 90, 20), (200, 120, 20), (220, 150, 20),
        )
    ]
    client = _client()
    data = client.build_payload(raw, start + timedelta(minutes=60))
    assert data[ATTR_SERIES]["hour"][ATTR_PRICES_TODAY][ATTR_VALUE] == [0.4, 0.25, 0.12]
    assert data[ATTR_SERIES]["hour"]["current"] == 0.25
    assert data[ATTR_SERIES]["hour"]["current_is_derived"] is True
    assert client.build_payload(raw, start + timedelta(minutes=150))[ATTR_SERIES]["hour"]["current"] is None


def test_no_matching_data_is_distinct_from_an_invalid_xml_response():
    client = _client()
    with pytest.raises(EntsoeNoDataError):
        client._parse_prices(
            '<Acknowledgement_MarketDocument xmlns="urn:ack">'
            '<Reason><code>999</code></Reason></Acknowledgement_MarketDocument>'
        )
    with pytest.raises(EntsoeApiError, match="invalid XML"):
        client._parse_prices("<unexpected")


def test_http_errors_distinguish_auth_rate_limiting_and_unavailable():
    client = _client()
    with pytest.raises(EntsoeAuthError):
        client._check_status(401, None)
    with pytest.raises(EntsoeRateLimitError) as throttled:
        client._check_status(429, "120")
    assert throttled.value.retry_after == 120
    with pytest.raises(EntsoeApiError, match="503"):
        client._check_status(503, None)
