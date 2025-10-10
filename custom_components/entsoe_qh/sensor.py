from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_HOURLY_PRICE_FIELDS,
    ATTR_HOURLY_PRICES_TODAY,
    ATTR_HOURLY_PRICES_TOMORROW,
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_PRICE_FIELDS,
    DOMAIN,
)
from .coordinator import EntsoeCoordinator
from .shared.attributes import build_price_attributes


@dataclass
class EntsoeSensorDescription:
    key: str
    translation_key: str
    attribute_key: str
    fields_attribute_key: str
    prices_today_key: str
    prices_tomorrow_key: str


SENSOR_DESCRIPTIONS = (
    EntsoeSensorDescription(
        key="quarter_hour",
        translation_key="quarter_hour_price",
        attribute_key="current_price",
        fields_attribute_key=ATTR_PRICE_FIELDS,
        prices_today_key=ATTR_PRICES_TODAY,
        prices_tomorrow_key=ATTR_PRICES_TOMORROW,
    ),
    EntsoeSensorDescription(
        key="hour",
        translation_key="hour_price",
        attribute_key="hour_price",
        fields_attribute_key=ATTR_HOURLY_PRICE_FIELDS,
        prices_today_key=ATTR_HOURLY_PRICES_TODAY,
        prices_tomorrow_key=ATTR_HOURLY_PRICES_TOMORROW,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: EntsoeCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        EntsoePriceSensor(coordinator=coordinator, description=description, entry=entry)
        for description in SENSOR_DESCRIPTIONS
    ]
    async_add_entities(entities)


class EntsoePriceSensor(CoordinatorEntity[EntsoeCoordinator], SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: EntsoeCoordinator,
        description: EntsoeSensorDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.description = description
        self._entry = entry
        self._attr_has_entity_name = True
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_translation_key = description.translation_key

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        if data is None:
            return None
        value = data.get(self.description.attribute_key)
        return None if value is None else float(value)

    @property
    def native_unit_of_measurement(self) -> str | None:
        data = self.coordinator.data
        if data is None:
            return None
        return data.get("unit")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return build_price_attributes(
            data=data,
            fields_key=self.description.fields_attribute_key,
            today_key=self.description.prices_today_key,
            tomorrow_key=self.description.prices_tomorrow_key,
        )

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name="ENTSO-E Energy Prices",
            manufacturer="ENTSO-E",
        )

    @property
    def should_poll(self) -> bool:
        return False
