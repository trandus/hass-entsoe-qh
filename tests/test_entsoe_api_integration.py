import asyncio
import os
from datetime import datetime, timedelta

import pytest

pytest.importorskip("aiohttp")
pytest.importorskip("homeassistant", reason="Brak biblioteki Home Assistant")
from aiohttp import ClientSession

from custom_components.entsoe_qh.const import (
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_RAW_PRICE,
    ATTR_UPDATED_AT,
    DEFAULT_CURRENCY,
    DEFAULT_ENERGY_UNIT,
    DEFAULT_IN_DOMAIN,
    DEFAULT_OUT_DOMAIN,
)
from custom_components.entsoe_qh.coordinator import EntsoeCoordinator


class DummyHass:
    def __init__(self, loop):
        self.loop = loop


@pytest.mark.integration
@pytest.mark.asyncio
async def test_entsoe_coordinator_real_api_returns_prices():
    security_token = os.getenv("ENTSOE_API_KEY")
    if security_token is None or security_token.strip() == "":
        pytest.skip("Brak ustawionego klucza ENTSOE_API_KEY")

    hass = DummyHass(asyncio.get_running_loop())

    async with ClientSession() as session:
        coordinator = EntsoeCoordinator(
            hass,
            session,
            security_token,
            DEFAULT_IN_DOMAIN,
            DEFAULT_OUT_DOMAIN,
            DEFAULT_CURRENCY,
            DEFAULT_ENERGY_UNIT,
            vat=0.0,
            currency_rate=1.0,
            update_interval=timedelta(minutes=15),
        )

        data = await coordinator._async_update_data()

    assert data["unit"] == f"{DEFAULT_CURRENCY}/{DEFAULT_ENERGY_UNIT}"
    assert ATTR_UPDATED_AT in data

    prices = data["prices"]
    assert isinstance(prices, list)
    assert len(prices) > 0

    first_point = prices[0]
    assert "timestamp" in first_point
    assert isinstance(first_point["timestamp"], datetime)
    assert isinstance(first_point["value"], float)
    assert isinstance(first_point[ATTR_RAW_PRICE], float)

    today_prices = data[ATTR_PRICES_TODAY]
    assert isinstance(today_prices, list)
    assert len(today_prices) > 0

    today_timestamps = {item["timestamp"] for item in today_prices}
    price_timestamps = {item["timestamp"] for item in prices}
    assert today_timestamps.issubset(price_timestamps)

    assert ATTR_PRICES_TOMORROW in data

    current_price = data["current_price"]
    assert current_price is None or isinstance(current_price, float)

    hour_price = data["hour_price"]
    assert hour_price is None or isinstance(hour_price, float)
