"""Adding an account and replacing its key."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY
from homeassistant.data_entry_flow import FlowResultType

from custom_components.hologram.api import BASE_URL
from custom_components.hologram.const import DOMAIN

from .conftest import API_KEY, BAD_KEY

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

    from .conftest import Account


async def test_add_account(hass: HomeAssistant, account: Account) -> None:
    """A good key makes an entry; the same account again does not."""
    for expected in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT):
        flow = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        assert flow["type"] is FlowResultType.FORM
        assert flow["step_id"] == "user"
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {CONF_API_KEY: f" {API_KEY} "}
        )
        await hass.async_block_till_done()
        assert result["type"] is expected
    assert result["reason"] == "already_configured"
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.unique_id == "42"
    assert entry.data == {CONF_API_KEY: API_KEY}


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 403, "json": BAD_KEY}, "invalid_auth"),
        ({"status": 401}, "invalid_auth"),
        (
            {"status": 403, "json": {"error": "API key lacks a permission"}},
            "cannot_connect",
        ),
        ({"status": 429, "json": {"error": "API rate limit"}}, "cannot_connect"),
        ({"status": 502, "text": "<html>"}, "cannot_connect"),
        ({"exc": aiohttp.ClientError()}, "cannot_connect"),
        ({"exc": TimeoutError()}, "cannot_connect"),
        ({"json": {"success": True, "data": {}}}, "unknown"),
    ],
)
async def test_errors_then_success(
    hass: HomeAssistant,
    account: Account,
    aioclient_mock: AiohttpClientMocker,
    reply: dict[str, Any],
    error: str,
) -> None:
    """Every failure is explained, and the form can be sent again."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/users/me", **reply)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["errors"] == {"base": error}
    account.apply()
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_KEY: API_KEY}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("unique_id", "reason", "key"),
    [
        ("42", "reauth_successful", "new-key"),
        ("7", "unique_id_mismatch", API_KEY),
    ],
)
async def test_reauth(  # noqa: PLR0913
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    unique_id: str,
    reason: str,
    key: str,
) -> None:
    """A refused key asks for a new one, which must be the same account's."""
    hass.config_entries.async_update_entry(entry, unique_id=unique_id)
    account.failures["/organizations"] = (403, BAD_KEY)
    account.apply()
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"

    account.failures.clear()
    account.apply()
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_KEY: "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    assert entry.data[CONF_API_KEY] == key
