from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

from custom_components.entsoe_qh.shared.api import PricePoint


def _utc(hour: int, minute: int = 0, day: int = 3) -> datetime:
    return datetime(2026, 1, day, hour, minute, tzinfo=timezone.utc)


def _point(hour: int, minute: int, amount: int, day: int = 3) -> PricePoint:
    return PricePoint(_utc(hour, minute, day), Decimal(amount), 15)


@pytest.fixture
def runtime(monkeypatch):
    """Stub the HA lifecycle boundary and run the actual coordinator and parser."""
    clock = SimpleNamespace(now=_utc(10, 7), timer=None)
    persisted = {}
    reauth_requests = []

    class Store:
        def __init__(self, _hass, _version, key):
            self.key = key

        async def async_load(self):
            return deepcopy(persisted.get(self.key))

        async def async_save(self, payload):
            persisted[self.key] = deepcopy(payload)

    class Coordinator:
        @classmethod
        def __class_getitem__(cls, _type):
            return cls

        def __init__(self, hass, _logger, *, config_entry, name, update_interval):
            self.hass = hass
            self.data = None
            self.notifications = []

        def async_update_listeners(self):
            self.notifications.append(self.data)

    def track_boundary(_hass, listener, boundary):
        assert clock.timer is None
        clock.timer = (listener, boundary)

        def cancel():
            clock.timer = None

        return cancel

    def advance_clock(moment):
        clock.now = moment
        if clock.timer is not None and clock.timer[1] <= moment:
            listener, scheduled = clock.timer
            clock.timer = None
            listener(scheduled)

    def stub(name, **values):
        module = ModuleType(name)
        vars(module).update(values)
        monkeypatch.setitem(sys.modules, name, module)

    stub("aiohttp", ClientSession=object)
    stub("homeassistant.config_entries", ConfigEntry=object)
    stub("homeassistant.core", HomeAssistant=object, callback=lambda fn: fn)
    stub("homeassistant.exceptions", HomeAssistantError=RuntimeError)
    stub("homeassistant.helpers.event", async_track_point_in_utc_time=track_boundary)
    stub("homeassistant.helpers.storage", Store=Store)
    stub("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=Coordinator)
    stub("homeassistant.util", dt=SimpleNamespace(utcnow=lambda: clock.now))

    component_file = (
        Path(__file__).resolve().parents[1]
        / "custom_components" / "entsoe_qh" / "coordinator.py"
    )
    spec = importlib.util.spec_from_file_location(
        "custom_components.entsoe_qh.coordinator_under_test", component_file
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def create(*, currency="EUR"):
        return module.EntsoeCoordinator(
            hass=object(),
            entry=SimpleNamespace(entry_id="test", async_start_reauth=reauth_requests.append),
            session=None,
            security_token="synthetic",
            domain="10YPL-AREA-----S",
            currency=currency,
            energy_unit="kWh",
            vat=0,
            currency_rate=1,
            update_interval=timedelta(minutes=30),
        )

    return SimpleNamespace(
        create=create,
        advance=advance_clock,
        clock=clock,
        module=module,
        persisted=persisted,
        reauth_requests=reauth_requests,
    )


def test_local_price_changes_and_expires_without_polling(runtime):
    coordinator = runtime.create()
    fetches = []

    async def fetch(*, now):
        fetches.append(now)
        return [_point(10, 0, 100), _point(10, 15, -100)]

    coordinator.api_client.fetch_market_data = fetch
    assert asyncio.run(coordinator._async_update_data())["current"] == 0.1
    coordinator.async_start_clock()
    assert runtime.clock.timer[1] == _utc(10, 15)

    runtime.advance(_utc(10, 15))
    assert coordinator.data["current"] == -0.1
    runtime.advance(_utc(10, 30))
    assert coordinator.data["current"] is None
    assert fetches == [_utc(10, 7)]

    obsolete_listener, scheduled = runtime.clock.timer
    notifications = len(coordinator.notifications)
    coordinator.async_stop_clock()
    obsolete_listener(scheduled)
    assert runtime.clock.timer is None
    assert len(coordinator.notifications) == notifications


def test_clock_moves_tomorrows_prices_to_today_at_market_midnight(runtime):
    coordinator = runtime.create()
    runtime.advance(_utc(22, 55))

    async def fetch(*, now):
        return [_point(22, 45, 50), _point(23, 0, 0)]

    coordinator.api_client.fetch_market_data = fetch
    asyncio.run(coordinator._async_update_data())
    coordinator.async_start_clock()
    assert coordinator.data["schedule_days"]["tomorrow"]["date"] == "2026-01-04"

    runtime.advance(_utc(23))
    assert coordinator.data["current"] == 0
    assert coordinator.data["schedule_days"]["today"]["date"] == "2026-01-04"
    assert coordinator.data["schedule_days"]["tomorrow"]["intervals"] == []


def test_restart_during_outage_recovers_only_matching_cache(runtime):
    coordinator = runtime.create()

    async def fetch(*, now):
        return [_point(10, 0, 100), _point(10, 15, 200)]

    coordinator.api_client.fetch_market_data = fetch
    original = asyncio.run(coordinator._async_update_data())
    assert "synthetic" not in repr(runtime.persisted)
    runtime.advance(_utc(10, 16))

    async def unavailable(*, now):
        raise runtime.module.EntsoeApiError("API down")

    restarted = runtime.create()
    restarted.api_client.fetch_market_data = unavailable
    asyncio.run(restarted.async_load_schedule())
    recovered = asyncio.run(restarted._async_update_data())
    assert recovered["current"] == 0.2
    assert recovered["last_success"] == original["last_success"]
    assert recovered["fetch_status"] == "error"

    changed = runtime.create(currency="PLN")
    changed.api_client.fetch_market_data = unavailable
    asyncio.run(changed.async_load_schedule())
    assert asyncio.run(changed._async_update_data())["current"] is None

    runtime.advance(_utc(10, 16, day=5))
    asyncio.run(restarted.async_load_schedule())
    assert asyncio.run(restarted._async_update_data())["current"] is None


def test_new_partial_day_replaces_removed_slots_without_erasing_other_day(runtime):
    coordinator = runtime.create()

    async def fetch(*, now):
        return [_point(10, 0, 100), _point(10, 15, 200), _point(23, 0, 300)]

    coordinator.api_client.fetch_market_data = fetch
    asyncio.run(coordinator._async_update_data())
    runtime.advance(_utc(10, 16))

    async def corrected(*, now):
        return [_point(10, 0, 150), PricePoint(_utc(10, 15), None, 15)]

    coordinator.api_client.fetch_market_data = corrected
    data = asyncio.run(coordinator._async_update_data())
    assert data["current"] is None
    assert data["schedule_days"]["today"]["status"] == "partial"
    assert data["schedule_days"]["tomorrow"]["intervals"][0][2] == 0.3


def test_invalid_token_only_starts_one_reauth_without_hiding_cached_price(runtime):
    coordinator = runtime.create()

    async def fetch(*, now):
        return [_point(10, 0, 100)]

    coordinator.api_client.fetch_market_data = fetch
    asyncio.run(coordinator._async_update_data())

    async def unauthenticated(*, now):
        raise runtime.module.EntsoeAuthError("invalid token")

    coordinator.api_client.fetch_market_data = unauthenticated
    for _ in range(2):
        state = asyncio.run(coordinator._async_update_data())
        assert state["current"] == 0.1
        assert state["fetch_status"] == "auth_error"
    assert runtime.reauth_requests == [coordinator.hass]

    coordinator.api_client.fetch_market_data = fetch
    asyncio.run(coordinator._async_update_data())
    coordinator.api_client.fetch_market_data = unauthenticated
    asyncio.run(coordinator._async_update_data())
    assert len(runtime.reauth_requests) == 2


def test_rate_limit_defers_network_without_deferring_clock_updates(runtime):
    coordinator = runtime.create()
    fetches = []

    async def limited(*, now):
        fetches.append(now)
        if len(fetches) == 1:
            return [_point(10, 0, 100), _point(10, 15, 200)]
        raise runtime.module.EntsoeRateLimitError(retry_after=3600)

    coordinator.api_client.fetch_market_data = limited
    asyncio.run(coordinator._async_update_data())
    coordinator.async_start_clock()
    assert asyncio.run(coordinator._async_update_data())["fetch_status"] == "rate_limited"

    runtime.advance(_utc(10, 16))
    assert coordinator.data["current"] == 0.2
    assert asyncio.run(coordinator._async_update_data())["fetch_status"] == "rate_limited"
    assert fetches == [_utc(10, 7), _utc(10, 7)]

    runtime.advance(_utc(11, 8))
    asyncio.run(coordinator._async_update_data())
    assert fetches[-1] == _utc(11, 8)
