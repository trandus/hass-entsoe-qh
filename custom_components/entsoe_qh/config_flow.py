from __future__ import annotations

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
    CONF_IN_DOMAIN,
    CONF_OUT_DOMAIN,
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


def _resolve_domain(data: dict[str, Any]) -> str:
    domain = data.get(CONF_DOMAIN)
    if domain is not None:
        return domain
    in_domain = data.get(CONF_IN_DOMAIN)
    out_domain = data.get(CONF_OUT_DOMAIN)
    if in_domain is not None and in_domain == out_domain:
        return in_domain
    if out_domain is not None:
        return out_domain
    if in_domain is not None:
        return in_domain
    return DEFAULT_DOMAIN


class EntsoeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            currency = user_input[CONF_CURRENCY]
            currency_rate = user_input.get(CONF_CURRENCY_RATE)
            if currency != "EUR" and (currency_rate is None or currency_rate <= 0):
                errors[CONF_CURRENCY_RATE] = "required"
            if not errors:
                domain = user_input[CONF_DOMAIN]
                unique_id = f"{domain}_{domain}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="ENTSO-E", data=user_input)

        data_schema = vol.Schema(
            {
                vol.Required(CONF_SECURITY_TOKEN): str,
                vol.Required(CONF_DOMAIN, default=DEFAULT_DOMAIN): DOMAIN_SELECTOR,
                vol.Required(CONF_CURRENCY, default=DEFAULT_CURRENCY): vol.In(SUPPORTED_CURRENCIES),
                vol.Required(CONF_ENERGY_UNIT, default=DEFAULT_ENERGY_UNIT): vol.In(
                    SUPPORTED_ENERGY_UNITS
                ),
                vol.Optional(CONF_CURRENCY_RATE, default=1.0): vol.Coerce(float),
                vol.Optional(CONF_VAT, default=0.0): vol.Coerce(float),
            }
        )
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    @callback
    def async_get_options_flow(self, config_entry: config_entries.ConfigEntry):
        return EntsoeOptionsFlow(config_entry)


class EntsoeOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        return await self.async_step_options(user_input)

    async def async_step_options(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            currency = user_input[CONF_CURRENCY]
            currency_rate = user_input.get(CONF_CURRENCY_RATE)
            if currency != "EUR" and (currency_rate is None or currency_rate <= 0):
                errors[CONF_CURRENCY_RATE] = "required"
            if not errors:
                return self.async_create_entry(title="", data=user_input)

        entry_data = self.config_entry.data
        default_domain = _resolve_domain(entry_data)
        options_schema = vol.Schema(
            {
                vol.Required(CONF_SECURITY_TOKEN, default=entry_data[CONF_SECURITY_TOKEN]): str,
                vol.Required(CONF_DOMAIN, default=default_domain): DOMAIN_SELECTOR,
                vol.Required(CONF_CURRENCY, default=entry_data.get(CONF_CURRENCY, DEFAULT_CURRENCY)): vol.In(
                    SUPPORTED_CURRENCIES
                ),
                vol.Required(
                    CONF_ENERGY_UNIT,
                    default=entry_data.get(CONF_ENERGY_UNIT, DEFAULT_ENERGY_UNIT),
                ): vol.In(SUPPORTED_ENERGY_UNITS),
                vol.Optional(
                    CONF_CURRENCY_RATE,
                    default=entry_data.get(CONF_CURRENCY_RATE, 1.0),
                ): vol.Coerce(float),
                vol.Optional(CONF_VAT, default=entry_data.get(CONF_VAT, 0.0)): vol.Coerce(float),
            }
        )
        return self.async_show_form(
            step_id="options",
            data_schema=options_schema,
            errors=errors,
        )

    async def async_create_entry(self, title: str, data: dict[str, Any]):
        new_data = {**self.config_entry.data, **data}
        domain = _resolve_domain(new_data)
        new_data[CONF_DOMAIN] = domain
        new_data.pop(CONF_IN_DOMAIN, None)
        new_data.pop(CONF_OUT_DOMAIN, None)
        self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
        await self.hass.config_entries.async_reload(self.config_entry.entry_id)
        return super().async_create_entry(title=title, data={})
