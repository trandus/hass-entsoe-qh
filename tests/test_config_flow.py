from __future__ import annotations

import asyncio
import sys
from types import ModuleType, SimpleNamespace

from assertpy import assert_that


class DummyModule(ModuleType):
    """Simple module that allows attribute updates through init."""

    def __init__(self, name: str, **attributes):
        super().__init__(name)
        for key, value in attributes.items():
            setattr(self, key, value)


if "voluptuous" not in sys.modules:
    def _coerce(_type):
        def _converter(value):
            return value

        return _converter

    class _Schema:
        def __init__(self, schema):
            self.schema = schema

    vol_module = DummyModule(
        "voluptuous",
        Schema=_Schema,
        Required=lambda key, default=None: key,
        Optional=lambda key, default=None: key,
        Coerce=_coerce,
        In=lambda choices: choices,
    )
    sys.modules["voluptuous"] = vol_module


if "homeassistant" not in sys.modules:
    ha_module = DummyModule("homeassistant")
    ha_module.__path__ = []  # type: ignore[attr-defined]

    class ConfigEntry:  # type: ignore[too-few-public-methods]
        def __init__(self) -> None:
            self.data: dict[str, object] = {}

    class ConfigFlow:  # type: ignore[too-few-public-methods]
        VERSION = 1

        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

        async def async_set_unique_id(self, _unique_id: str) -> None:
            return None

        def _abort_if_unique_id_configured(self) -> None:
            return None

        def async_create_entry(self, title: str, data: dict[str, object]):
            return {"title": title, "data": data}

        def async_show_form(self, **kwargs):
            return kwargs

    class OptionsFlow:  # type: ignore[too-few-public-methods]
        hass = DummyModule("hass", config_entries=DummyModule("manager"))

        def async_show_form(self, **kwargs):
            return kwargs

        def async_create_entry(self, title: str, data: dict[str, object]):
            return {"title": title, "data": data}

    config_entries_module = DummyModule(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigFlow=ConfigFlow,
        OptionsFlow=OptionsFlow,
    )

    class HomeAssistant:  # type: ignore[too-few-public-methods]
        pass

    core_module = DummyModule(
        "homeassistant.core",
        callback=lambda function: function,
        HomeAssistant=HomeAssistant,
    )

    class SelectSelectorMode:
        DROPDOWN = "dropdown"

    class SelectOptionDict(dict):
        def __init__(self, value: str, label: str) -> None:
            super().__init__(value=value, label=label)

    class SelectSelectorConfig:  # type: ignore[too-few-public-methods]
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    class SelectSelector:  # type: ignore[too-few-public-methods]
        def __init__(self, config: SelectSelectorConfig) -> None:
            self.config = config

    selector_module = DummyModule(
        "homeassistant.helpers.selector",
        SelectSelector=SelectSelector,
        SelectSelectorConfig=SelectSelectorConfig,
        SelectOptionDict=SelectOptionDict,
        SelectSelectorMode=SelectSelectorMode,
    )

    helpers_module = DummyModule("homeassistant.helpers")
    helpers_module.selector = selector_module

    sys.modules["homeassistant"] = ha_module
    sys.modules["homeassistant.config_entries"] = config_entries_module
    sys.modules["homeassistant.core"] = core_module
    sys.modules["homeassistant.helpers"] = helpers_module
    sys.modules["homeassistant.helpers.selector"] = selector_module


from custom_components.entsoe_qh import config_flow  # noqa: E402


SETTINGS = {
    "security_token": "fixture",
    "domain": "10YPL-AREA-----S",
    "currency": "EUR",
    "energy_unit": "kWh",
    "currency_rate": 4.3,
    "vat": 0.0,
}


def test_async_get_options_flow_provides_options_handler():
    options_flow = config_flow.EntsoeConfigFlow.async_get_options_flow(SimpleNamespace())

    assert_that(options_flow).is_instance_of(config_flow.EntsoeOptionsFlow)


def test_setup_does_not_save_rejected_token(monkeypatch):
    async def reject_token(_hass, data):
        assert data["security_token"] == "fixture"
        return "invalid_auth"

    monkeypatch.setattr(config_flow, "_async_validate_connection", reject_token)
    flow = config_flow.EntsoeConfigFlow()
    flow.hass = object()

    result = asyncio.run(flow.async_step_user({**SETTINGS, "security_token": " fixture "}))

    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_auth"}


def test_options_keep_existing_token_and_await_reload(monkeypatch):
    events = []
    entry = SimpleNamespace(entry_id="entry", unique_id=SETTINGS["domain"], data=SETTINGS.copy())

    async def validate(_hass, data):
        events.append("validated")
        assert data["security_token"] == "fixture"
        assert data["currency_rate"] == 1.0
        return None

    def update_entry(updated, *, data, unique_id):
        assert updated is entry
        assert unique_id == SETTINGS["domain"]
        events.append("saved")
        entry.data = data
        return True

    async def reload_entry(entry_id):
        assert entry_id == entry.entry_id
        events.append("reloaded")

    monkeypatch.setattr(config_flow, "_async_validate_connection", validate)
    flow = config_flow.EntsoeOptionsFlow()
    flow.config_entry = entry
    flow.hass = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_entries=lambda _domain: [entry],
            async_update_entry=update_entry,
            async_reload=reload_entry,
        )
    )

    result = asyncio.run(flow.async_step_init({**SETTINGS, "security_token": "", "vat": 23.0}))

    assert result == {"title": "", "data": {}}
    assert events == ["validated", "saved", "reloaded"]
    assert entry.data["vat"] == 23.0


def test_configuration_rejects_nonfinite_rate_and_vat():
    errors = {}
    config_flow._normalize_settings(
        {**SETTINGS, "currency": "PLN", "currency_rate": float("inf"), "vat": float("nan")},
        errors,
    )
    assert errors == {"currency_rate": "invalid_number", "vat": "invalid_number"}
