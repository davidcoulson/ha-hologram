"""Config flow for Hologram."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import HologramAuthError, HologramClient, HologramError
from .const import DOMAIN, LOGGER

if TYPE_CHECKING:
    from collections.abc import Mapping

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class HologramConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for an API key and check it."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up an account, or give an existing one a new key."""
        errors: dict[str, str] = {}
        reauth = self.source == SOURCE_REAUTH
        if user_input is not None:
            data = {CONF_API_KEY: user_input[CONF_API_KEY].strip()}
            client = HologramClient(
                async_get_clientsession(self.hass), data[CONF_API_KEY]
            )
            try:
                account_id = await client.account_id()
            except HologramAuthError:
                errors["base"] = "invalid_auth"
            except HologramError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                LOGGER.exception("Unexpected answer from Hologram")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(account_id)
                if reauth:
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(), data_updates=data
                    )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Hologram", data=data)
        return self.async_show_form(
            step_id="reauth_confirm" if reauth else "user",
            data_schema=SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(
        self, _entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Hologram refused the key."""
        return await self.async_step_user()

    async_step_reauth_confirm = async_step_user
