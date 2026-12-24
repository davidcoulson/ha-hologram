"""An update that adds a platform or an entity name loads without a restart."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.translation import (
    async_get_cached_translations,
    async_get_translations,
)
from homeassistant.loader import async_get_integration, async_get_loaded_integration

import custom_components
from custom_components.hologram import hot_reload
from custom_components.hologram.const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import Account

PACKAGE = f"custom_components.{DOMAIN}"
NAME = f"component.{DOMAIN}.entity.sensor.modem.name"


@pytest.fixture(autouse=True)
def keep_modules() -> Generator[None]:
    """Put back the modules the other tests imported."""
    package = sys.modules[PACKAGE]
    before = {n: m for n, m in sys.modules.items() if n.startswith(PACKAGE)}
    yield
    for name in [n for n in sys.modules if n.startswith(PACKAGE)]:
        del sys.modules[name]
    sys.modules.update(before)
    custom_components.hologram = package


async def test_new_platform_and_name(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Home Assistant's file list and names from before the update are dropped."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # As if this Home Assistant had started before the update added these.
    integration = await async_get_integration(hass, DOMAIN)
    integration._top_level_files = integration._top_level_files - {"binary_sensor.py"}  # noqa: SLF001
    names = await async_get_translations(hass, "en", "entity", {DOMAIN})
    assert names[NAME] == "Modem"
    hass.data["translation_flatten_cache"].cache_data.cache["en"]["entity"][DOMAIN].pop(
        NAME
    )
    assert NAME not in async_get_cached_translations(hass, "en", "entity", DOMAIN)

    # Other parts of Home Assistant look the integration up during the reload.
    import_code = hot_reload._import_code  # noqa: SLF001

    def look_up_and_import() -> None:
        async_get_loaded_integration(hass, DOMAIN)
        import_code()

    monkeypatch.setattr(hot_reload, "_import_code", look_up_and_import)

    await hass.services.async_call(DOMAIN, "reload_code", blocking=True)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("binary_sensor.boat_connected").state == "on"
    assert async_get_cached_translations(hass, "en", "entity", DOMAIN)[NAME] == "Modem"


async def test_rollback_keeps_the_record(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Code that does not load leaves the running version's record in place."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    running = async_get_loaded_integration(hass, DOMAIN)

    def fail() -> None:
        msg = "broken update"
        raise ImportError(msg)

    monkeypatch.setattr(hot_reload, "_import_code", fail)
    with pytest.raises(HomeAssistantError, match="previous code is running"):
        await hass.services.async_call(DOMAIN, "reload_code", blocking=True)
    assert entry.state is ConfigEntryState.LOADED
    assert async_get_loaded_integration(hass, DOMAIN) is running


async def test_update_home_assistant_refuses(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A manifest a restart would refuse is not loaded; nothing is touched."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    async def nothing(_hass: HomeAssistant) -> dict:
        return {}

    monkeypatch.setattr(hot_reload, "async_get_custom_components", nothing)
    with pytest.raises(HomeAssistantError, match="running code is unchanged"):
        await hass.services.async_call(DOMAIN, "reload_code", blocking=True)
    assert entry.runtime_data is coordinator
