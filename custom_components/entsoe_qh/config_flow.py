from __future__ import annotations

from math import isfinite
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CURRENCY,
    CONF_CURRENCY_RATE,
    CONF_DOMAIN,
    CONF_ENERGY_UNIT,
    CONF_SECURITY_TOKEN,
    CONF_VAT,
    DEFAULT_CURRENCY,
    DEFAULT_DOMAIN,
    DEFAULT_ENERGY_UNIT,
    DOMAIN,
    ENTSOE_DOMAIN_CHOICES,
    SUPPORTED_CURRENCIES,
    SUPPORTED_ENERGY_UNITS,
)
from .shared.api import EntsoeApiClient, EntsoeApiError, EntsoeAuthError, EntsoeNoDataError


DOMAIN_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[
            selector.SelectOptionDict(value=code, label=f"{country} ({code})")
            for country, code in ENTSOE_DOMAIN_CHOICES
        ],
        mode=selector.SelectSelectorMode.DROPDOWN,
        custom_value=False,
    )
)


def _settings_schema(values: dict[str, Any], *, token_required: bool) -> vol.Schema:
    token_field = vol.Required if token_required else vol.Optional
    return vol.Schema(
        {
            token_field(CONF_SECURITY_TOKEN): str,
            vol.Required(CONF_DOMAIN, default=values.get(CONF_DOMAIN, DEFAULT_DOMAIN)): DOMAIN_SELECTOR,
            vol.Required(CONF_CURRENCY, default=values.get(CONF_CURRENCY, DEFAULT_CURRENCY)): vol.In(
                SUPPORTED_CURRENCIES
            ),
            vol.Required(
                CONF_ENERGY_UNIT, default=values.get(CONF_ENERGY_UNIT, DEFAULT_ENERGY_UNIT)
            ): vol.In(SUPPORTED_ENERGY_UNITS),
            vol.Optional(CONF_CURRENCY_RATE, default=values.get(CONF_CURRENCY_RATE, 1.0)): vol.Coerce(float),
            vol.Optional(CONF_VAT, default=values.get(CONF_VAT, 0.0)): vol.Coerce(float),
        }
    )


def _normalize_settings(values: dict[str, Any], errors: dict[str, str]) -> dict[str, Any]:
    token = values.get(CONF_SECURITY_TOKEN, "").strip()
    if not token:
        errors[CONF_SECURITY_TOKEN] = "required"

    currency = values.get(CONF_CURRENCY, DEFAULT_CURRENCY)
    rate = values.get(CONF_CURRENCY_RATE, 1.0)
    if currency == "EUR":
        rate = 1.0
    elif rate is None or not isfinite(rate) or rate <= 0:
        errors[CONF_CURRENCY_RATE] = "invalid_number"

    vat = values.get(CONF_VAT, 0.0)
    if vat is None or not isfinite(vat) or vat < 0:
        errors[CONF_VAT] = "invalid_number"

    return {
        CONF_SECURITY_TOKEN: token,
        CONF_DOMAIN: values.get(CONF_DOMAIN, DEFAULT_DOMAIN),
        CONF_CURRENCY: currency,
        CONF_ENERGY_UNIT: values.get(CONF_ENERGY_UNIT, DEFAULT_ENERGY_UNIT),
        CONF_VAT: vat,
        CONF_CURRENCY_RATE: rate,
    }


async def _async_validate_connection(hass: Any, values: dict[str, Any]) -> str | None:
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    client = EntsoeApiClient(
        session=async_get_clientsession(hass),
        security_token=values[CONF_SECURITY_TOKEN],
        domain=values[CONF_DOMAIN],
        currency=values[CONF_CURRENCY],
        energy_unit=values[CONF_ENERGY_UNIT],
        vat=values[CONF_VAT],
        currency_rate=values[CONF_CURRENCY_RATE],
    )
    try:
        await client.fetch_market_data()
    except EntsoeAuthError:
        return "invalid_auth"
    except EntsoeNoDataError:
        # A valid request can precede market publication.
        return None
    except (EntsoeApiError, TimeoutError):
        return "cannot_connect"
    return None


class EntsoeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _normalize_settings(user_input, errors)
            if not errors:
                await self.async_set_unique_id(data[CONF_DOMAIN])
                self._abort_if_unique_id_configured()
                if error := await _async_validate_connection(self.hass, data):
                    errors["base"] = error
                else:
                    return self.async_create_entry(title="ENTSO-E", data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=_settings_schema(user_input or {}, token_required=True),
            errors=errors,
        )

    async def async_step_reauth(self, _entry_data: dict[str, Any]):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            data = _normalize_settings({**entry.data, **user_input}, errors)
            if not errors:
                if error := await _async_validate_connection(self.hass, data):
                    errors["base"] = error
                else:
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_SECURITY_TOKEN: data[CONF_SECURITY_TOKEN]}
                    )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_SECURITY_TOKEN): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(_config_entry: config_entries.ConfigEntry):
        return EntsoeOptionsFlow()


class EntsoeOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        entry = self.config_entry
        values = {**entry.data, **(user_input or {})}
        errors: dict[str, str] = {}
        if user_input is not None:
            values[CONF_SECURITY_TOKEN] = (
                user_input.get(CONF_SECURITY_TOKEN, "").strip() or entry.data[CONF_SECURITY_TOKEN]
            )
            data = _normalize_settings(values, errors)
            domain = data[CONF_DOMAIN]
            entries = self.hass.config_entries
            if any(
                candidate.entry_id != entry.entry_id and candidate.unique_id == domain
                for candidate in entries.async_entries(DOMAIN)
            ):
                errors[CONF_DOMAIN] = "already_configured"
            if not errors:
                if error := await _async_validate_connection(self.hass, data):
                    errors["base"] = error
                else:
                    if entries.async_update_entry(entry, data=data, unique_id=domain):
                        await entries.async_reload(entry.entry_id)
                    return self.async_create_entry(title="", data={})
        return self.async_show_form(
            step_id="init", data_schema=_settings_schema(values, token_required=False), errors=errors
        )
