from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_PRICE_FIELDS,
    ATTR_SERIES,
    ATTR_UPDATED_AT,
    DOMAIN,
)
from .shared.attributes import compact_series_attributes
from .coordinator import EntsoeCoordinator


@dataclass
class EntsoeSensorDescription:
    key: str
    translation_key: str
    series_key: str
    period_label: str
    object_id_suffix: str

    @property
    def translation_placeholders(self) -> dict[str, str]:
        return {"period": self.period_label}

    @property
    def entity_name(self) -> str:
        return f"ENTSO-E Energy Prices {self.period_label}"


SENSOR_DESCRIPTIONS: dict[str, EntsoeSensorDescription] = {
    "quarter_hour": EntsoeSensorDescription(
        key="quarter_hour",
        translation_key="quarter_hour_price",
        series_key="quarter_hour",
        period_label="15 min",
        object_id_suffix="15min",
    ),
    "half_hour": EntsoeSensorDescription(
        key="half_hour",
        translation_key="half_hour_price",
        series_key="half_hour",
        period_label="30 min",
        object_id_suffix="30min",
    ),
    "hour": EntsoeSensorDescription(
        key="hour",
        translation_key="hour_price",
        series_key="hour",
        period_label="1 h",
        object_id_suffix="1h",
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: EntsoeCoordinator = hass.data[DOMAIN][entry.entry_id]
    registry = er.async_get(hass)
    registered_series = {
        key
        for key in SENSOR_DESCRIPTIONS
        if registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")
    }
    added: set[str] = set()

    @callback
    def async_add_available_prices() -> None:
        observations = (coordinator.data or {}).get(ATTR_SERIES, {})
        available = registered_series | {
            key for key, value in observations.items() if isinstance(value, dict)
        }
        new_keys = [
            key for key in SENSOR_DESCRIPTIONS
            if key in (available or {"hour"}) and key not in added
        ]
        if new_keys:
            added.update(new_keys)
            async_add_entities(
                EntsoePriceSensor(coordinator, SENSOR_DESCRIPTIONS[key], entry)
                for key in new_keys
            )

    async_add_entities([EntsoeScheduleSensor(coordinator, entry)])
    async_add_available_prices()
    entry.async_on_unload(coordinator.async_add_listener(async_add_available_prices))


class _EntsoeSensor(CoordinatorEntity[EntsoeCoordinator], SensorEntity):
    _attr_device_class = None
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = False

    def __init__(self, coordinator: EntsoeCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry

    @property
    def native_unit_of_measurement(self) -> str | None:
        return (self.coordinator.data or {}).get("unit")

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name="ENTSO-E Energy Prices",
            manufacturer="ENTSO-E",
        )


class EntsoeScheduleSensor(_EntsoeSensor):
    """The native market price and both days of delivery intervals."""

    _attr_name = "ENTSO-E Energy Price Schedule"
    _attr_suggested_object_id = "entso_e_energy_price_schedule"
    _unrecorded_attributes = frozenset({"schedule_days"})

    def __init__(self, coordinator: EntsoeCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_schedule"

    @property
    def native_value(self) -> float | None:
        value = (self.coordinator.data or {}).get("current")
        return None if value is None else float(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return {
            "schedule_timezone": data.get("schedule_timezone"),
            "schedule_days": data.get("schedule_days", {}),
            "resolution_minutes": data.get("resolution_minutes"),
            "fetch_status": data.get("fetch_status"),
            "last_success": data.get("last_success"),
        }


class EntsoePriceSensor(_EntsoeSensor):

    def __init__(
        self,
        coordinator: EntsoeCoordinator,
        description: EntsoeSensorDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self.description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_name = description.entity_name
        self._attr_suggested_object_id = (
            f"entso_e_energy_prices_{description.object_id_suffix}"
        )

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        if data is None:
            return None
        series = (data.get(ATTR_SERIES) or {}).get(self.description.series_key, {})
        value = series.get("current")
        return None if value is None else float(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        series = (data.get(ATTR_SERIES) or {}).get(self.description.series_key, {})
        attributes: dict[str, Any] = {
            ATTR_UPDATED_AT: data.get(ATTR_UPDATED_AT),
            ATTR_PRICE_FIELDS: data.get(ATTR_PRICE_FIELDS, []),
            ATTR_PRICES_TODAY: compact_series_attributes(
                series.get(ATTR_PRICES_TODAY)
            ),
            ATTR_PRICES_TOMORROW: compact_series_attributes(
                series.get(ATTR_PRICES_TOMORROW)
            ),
        }
        if self.description.key == "hour":
            attributes["current_is_derived"] = series.get("current_is_derived")
        return attributes

