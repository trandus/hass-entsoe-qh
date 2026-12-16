from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import logging
from typing import Any

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import ATTR_UPDATED_AT, DOMAIN
from .shared.api import (
    EntsoeApiClient,
    EntsoeApiError,
    EntsoeAuthError,
    EntsoeNoDataError,
    EntsoeRateLimitError,
    PricePoint,
)

_LOGGER = logging.getLogger(__name__)
_CACHE_VERSION = 1


def schedule_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, _CACHE_VERSION, f"{DOMAIN}.{entry_id}.schedule")


class EntsoeCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: ClientSession,
        security_token: str,
        domain: str,
        currency: str,
        energy_unit: str,
        vat: float,
        currency_rate: float,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="ENTSO-E Energy Prices",
            update_interval=update_interval,
        )
        self.api_client = EntsoeApiClient(
            session=session,
            security_token=security_token,
            domain=domain,
            currency=currency,
            energy_unit=energy_unit,
            vat=vat,
            currency_rate=currency_rate,
        )
        self._store = schedule_store(hass, entry.entry_id)
        self._entry = entry
        self._fingerprint = [domain, currency, energy_unit, vat, currency_rate]
        self._prices: list[PricePoint] = []
        self._last_success: str | None = None
        self._fetch_status = "no_data"
        self._retry_after: datetime | None = None
        self._reauth_requested = False
        self._clock_running = False
        self._cancel_boundary: Callable[[], None] | None = None

    async def async_load_schedule(self) -> None:
        try:
            cached = await self._store.async_load()
            if not isinstance(cached, dict) or cached.get("fingerprint") != self._fingerprint:
                return
            prices: list[PricePoint] = []
            for start, amount, minutes in cached["prices"]:
                timestamp = self._parse_cached_time(start)
                price = Decimal(amount) if amount is not None else None
                if type(minutes) is not int or not 1 <= minutes <= 60 or (
                    price is not None and not price.is_finite()
                ):
                    raise ValueError("Invalid cached price point")
                prices.append(PricePoint(timestamp, price, minutes))
            self._prices = self._merge_days([], prices, dt_util.utcnow())
            self._last_success = self._parse_cached_time(cached["last_success"]).isoformat()
        except (HomeAssistantError, OSError, TypeError, ValueError, KeyError, InvalidOperation):
            self._prices = []
            self._last_success = None
            _LOGGER.warning("Could not load the saved ENTSO-E price schedule")

    @staticmethod
    def _parse_cached_time(value: str) -> datetime:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise ValueError("Cached timestamp has no timezone")
        return result.astimezone(timezone.utc)

    def _merge_days(
        self, cached: list[PricePoint], incoming: list[PricePoint], now: datetime
    ) -> list[PricePoint]:
        today = self.api_client.market_date(now)
        window = {today, today + timedelta(days=1)}
        replaced = {self.api_client.market_date(point.timestamp) for point in incoming}
        retained = [
            point for point in cached
            if self.api_client.market_date(point.timestamp) not in replaced
        ]
        return [
            point for point in retained + incoming
            if self.api_client.market_date(point.timestamp) in window
        ]

    async def _async_save_schedule(self) -> None:
        try:
            await self._store.async_save(
                {
                    "fingerprint": self._fingerprint,
                    "last_success": self._last_success,
                    "prices": [
                        [
                            point.timestamp.isoformat(),
                            str(point.price_eur_mwh) if point.price_eur_mwh is not None else None,
                            point.resolution_minutes,
                        ]
                        for point in self._prices
                    ],
                }
            )
        except (HomeAssistantError, OSError):
            _LOGGER.warning("Could not save the ENTSO-E price schedule")

    def _set_fetch_status(self, status: str) -> None:
        if status != self._fetch_status and status not in {"ok", "no_data"}:
            _LOGGER.warning("Could not refresh ENTSO-E prices (%s)", status)
        self._fetch_status = status

    async def _async_update_data(self) -> dict[str, Any]:
        started = dt_util.utcnow()
        if self._retry_after is None or started >= self._retry_after:
            self._retry_after = None
            try:
                incoming = await self.api_client.fetch_market_data(now=started)
            except EntsoeAuthError:
                self._set_fetch_status("auth_error")
                if not self._reauth_requested:
                    self._reauth_requested = True
                    self._entry.async_start_reauth(self.hass)
            except EntsoeNoDataError:
                self._set_fetch_status("no_data")
                self._reauth_requested = False
            except EntsoeRateLimitError as error:
                self._set_fetch_status("rate_limited")
                if error.retry_after is not None:
                    self._retry_after = dt_util.utcnow() + timedelta(
                        seconds=min(error.retry_after, 86_400)
                    )
            except (EntsoeApiError, TimeoutError):
                self._set_fetch_status("error")
            else:
                self._reauth_requested = False
                if incoming:
                    now = dt_util.utcnow()
                    self._prices = self._merge_days(self._prices, incoming, now)
                    self._last_success = now.isoformat()
                    self._set_fetch_status("ok")
                    await self._async_save_schedule()
                else:
                    self._set_fetch_status("no_data")

        now = dt_util.utcnow()
        self._schedule_boundary(now)
        return self._build_state(now)

    def _build_state(self, now: datetime) -> dict[str, Any]:
        payload = self.api_client.build_payload(self._prices, now=now)
        payload[ATTR_UPDATED_AT] = self._last_success
        payload["last_success"] = self._last_success
        payload["fetch_status"] = self._fetch_status
        return payload

    @callback
    def async_start_clock(self) -> None:
        self._clock_running = True
        self._update_clock()

    @callback
    def async_stop_clock(self) -> None:
        self._clock_running = False
        self._cancel_clock()

    @callback
    def _cancel_clock(self) -> None:
        if self._cancel_boundary is not None:
            self._cancel_boundary()
            self._cancel_boundary = None

    @callback
    def _update_clock(self) -> None:
        now = dt_util.utcnow()
        # Updating listeners directly leaves the coordinator's network poll in place.
        self.data = self._build_state(now)
        self.async_update_listeners()
        self._schedule_boundary(now)

    @callback
    def _on_boundary(self, _scheduled_at: datetime) -> None:
        self._cancel_boundary = None
        if self._clock_running:
            self._update_clock()

    @callback
    def _schedule_boundary(self, now: datetime) -> None:
        if not self._clock_running:
            return
        self._cancel_clock()
        _, local_midnight = self.api_client.market_day_bounds(self.api_client.market_date(now))
        next_boundary = local_midnight
        for point in self._prices:
            point_end = point.timestamp + timedelta(minutes=point.resolution_minutes)
            for boundary in (point.timestamp, point_end):
                if now < boundary < next_boundary:
                    next_boundary = boundary
        self._cancel_boundary = async_track_point_in_utc_time(
            self.hass, self._on_boundary, next_boundary
        )
