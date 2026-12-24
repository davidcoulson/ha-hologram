"""SIMs, their sensors, and what happens when Hologram misbehaves."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.hologram import async_remove_config_entry_device
from custom_components.hologram.api import BASE_URL, HologramClient, HologramError
from custom_components.hologram.const import DOMAIN
from custom_components.hologram.diagnostics import async_get_config_entry_diagnostics

from .conftest import API_KEY, BAD_KEY, device, location, usage

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
    from yarl import URL

    from .conftest import Account

DATA = "sensor.boat_data_used"
REFUSED = (403, {"success": False, "error": "You need billing_visible"})


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set the entry up."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def poll(
    hass: HomeAssistant, account: Account, freezer: FrozenDateTimeFactory
) -> None:
    """Let the next poll see the account as it is now."""
    account.apply()
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


def used(hass: HomeAssistant, entity_id: str = DATA) -> float:
    """Return the data sensor's megabytes."""
    return float(hass.states.get(entity_id).state)


async def test_sensors(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry
) -> None:
    """The total includes the open session, and times are read as UTC."""
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    states = {state.entity_id: state.state for state in hass.states.async_all()}
    states.pop("zone.home")  # the map brings it in
    assert float(states.pop(DATA)) == 1.5
    assert states == {
        "sensor.boat_last_usage_report": "2026-12-24T14:59:43+00:00",
        "sensor.boat_status": "LIVE",
        "sensor.boat_network": "Example Wireless",
        "sensor.boat_last_connected": "2026-12-24T12:59:43+00:00",
        "sensor.boat_billing_period_end": "2027-01-18T19:26:00+00:00",
        "sensor.boat_data_limit": "500.0",
        "sensor.boat_radio_type": "LTE",
        "sensor.boat_modem": "Example Modem",
        "sensor.boat_imei": "350000000000001",
        "binary_sensor.boat_connected": "on",
    }
    attributes = hass.states.get(DATA).attributes
    assert attributes["unit_of_measurement"] == "MB"
    assert attributes["state_class"] == "total_increasing"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_sim_without_history(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry
) -> None:
    """A SIM that never connected has unknown values, not wrong ones."""
    account.devices[100] = [
        {
            **device(
                1,
                "Boat",
                last_connect_time="0000-00-00 00:00:00",
                last_network_used=None,
                data_limit_bytes=None,
            ),
            "imei": "",
            "model": "Unknown",
            "lastsession": None,
        },
        {"id": 9, "name": "No SIM", "links": {"cellular": []}},
    ]
    account.usage[1] = usage(0, period_end=None)
    account.usage[1]["data"]["most_recent_sessions"] = []
    account.apply()
    await setup(hass, entry)
    assert used(hass) == 0
    for key in (
        "last_usage_report",
        "network",
        "last_connected",
        "billing_period_end",
        "data_limit",
        "radio_type",
        "modem",
        "imei",
    ):
        assert hass.states.get(f"sensor.boat_{key}").state == STATE_UNKNOWN
    assert hass.states.get("binary_sensor.boat_connected").state == STATE_UNKNOWN
    assert len(dr.async_get(hass).devices) == 1


async def test_location(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The location is off until the user turns it on, and never stops the rest."""
    await setup(hass, entry)
    tracker = "device_tracker.boat_location"
    registry = er.async_get(hass)
    disabled_by = registry.async_get(tracker).disabled_by
    assert disabled_by is er.RegistryEntryDisabler.INTEGRATION
    registry.async_update_entity(tracker, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(tracker)
    assert state.state == "not_home"
    assert state.attributes["latitude"] == 10.123
    assert state.attributes["longitude"] == -20.456
    assert state.attributes["gps_accuracy"] == 1500

    for nowhere in ([location(1, "", "", "")], [], [None], None):
        account.locations[100] = nowhere
        await poll(hass, account, freezer)
        assert hass.states.get(tracker).state == STATE_UNKNOWN
        assert used(hass) == 1.5

    account.locations[100] = [location(1, 10.123, -20.456, "")]
    await poll(hass, account, freezer)
    assert hass.states.get(tracker).attributes["gps_accuracy"] == 0

    for failure in (REFUSED, (503, {})):
        account.failures["/devices/locations/100"] = failure
        await poll(hass, account, freezer)
        assert hass.states.get(tracker).state == STATE_UNKNOWN
        assert used(hass) == 1.5
    assert "the locations of organization 100" in caplog.text


async def test_one_unreadable_location(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """It costs only that SIM its location, and is not written to the log."""
    account.devices[100].append(device(2, "Van"))
    account.locations[100].insert(0, location(2, "10.987 N", 20.456, 1))
    account.apply()
    await setup(hass, entry)
    sims = entry.runtime_data.data
    assert sims["1"].location.latitude == 10.123
    assert sims["2"].location is None
    assert "10.987" not in caplog.text


@pytest.mark.parametrize("session", ["0", ["odd"], {"active": "0"}])
async def test_odd_device_values(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry, session: Any
) -> None:
    """Values we cannot read are unknown, and the rest still works."""
    odd = {**device(1, "Boat", data_limit_bytes=""), "lastsession": session}
    account.devices[100] = [odd]
    account.apply()
    await setup(hass, entry)
    assert used(hass) == 1.5
    assert hass.states.get("binary_sensor.boat_connected").state == "unknown"
    assert hass.states.get("sensor.boat_data_limit").state == "unknown"


async def test_total_never_drops_within_a_billing_period(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A dip keeps the total; a new billing period starts over."""
    await setup(hass, entry)
    for reply, expected in (
        (usage(1_000_000), 1.5),
        (usage(1_000_000, period_end=None), 1.5),
        (usage(1_000_000, period_end="2026-12-18 19:26:00"), 1.5),
        (usage(1_000_000), 1.5),
        (usage(1_600_000), 1.6),
        (usage(100_000, period_end="2027-02-17 19:26:00"), 0.1),
        (usage(1_600_000), 0.1),  # a late reply from the period before
        (usage(200_000, period_end="2027-02-17 19:26:00"), 0.2),
    ):
        account.usage[1] = reply
        await poll(hass, account, freezer)
        assert used(hass) == expected


async def test_sims_come_and_go(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A new SIM gets a device; one that left can be deleted."""
    await setup(hass, entry)
    registry = dr.async_get(hass)
    boat = registry.async_get_device_by_identifier((DOMAIN, "1"), entry.entry_id)
    assert not await async_remove_config_entry_device(hass, entry, boat)

    account.devices = {100: [], 200: [device(2, "Shed")]}
    account.usage[2] = usage(2_000_000)
    await poll(hass, account, freezer)
    assert used(hass, "sensor.shed_data_used") == 2
    assert hass.states.get(DATA).state == STATE_UNAVAILABLE
    assert await async_remove_config_entry_device(hass, entry, boat)


async def test_refused_parts(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """What the key may not read is left out, and logged once."""
    account.failures = {
        "/usage/billing/simcard/1": REFUSED,
        "/devices/200": (400, {"success": False, "error": "Invalid organization"}),
    }
    account.apply()
    await setup(hass, entry)
    await poll(hass, account, freezer)
    assert hass.states.get(DATA).state == STATE_UNKNOWN
    assert hass.states.get("sensor.boat_status").state == "LIVE"
    assert caplog.text.count("does not let us read the usage of SIM 1") == 1
    assert caplog.text.count("does not let us read organization 200") == 1


@pytest.mark.parametrize("path", ["/devices/100", "/usage/billing/simcard/1"])
async def test_outage_and_recovery(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    path: str,
) -> None:
    """An outage makes the sensors unavailable until it is over."""
    await setup(hass, entry)
    account.failures[path] = (503, {})
    await poll(hass, account, freezer)
    assert hass.states.get(DATA).state == STATE_UNAVAILABLE
    account.failures.clear()
    await poll(hass, account, freezer)
    assert used(hass) == 1.5


@pytest.mark.parametrize("field", ["current_billing_usage", "open_sessions"])
async def test_odd_usage_reply(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry, field: str
) -> None:
    """A usage reply that makes no sense is unknown, not zero, for that SIM only."""
    account.devices[200] = [device(2, "Shed")]
    account.usage[1]["data"][field] = {"current_billing_usage": None}.get(field, [None])
    account.apply()
    await setup(hass, entry)
    assert hass.states.get(DATA).state == STATE_UNKNOWN
    assert used(hass, "sensor.shed_data_used") == 0


async def test_rate_limit_is_waited_out(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A request refused for being too fast is sent once more."""
    statuses = [429, 200]

    async def reply(method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        return AiohttpClientMockResponse(
            method,
            url,
            status=statuses.pop(0),
            json={"success": True, "data": {"id": 42}},
        )

    aioclient_mock.get(f"{BASE_URL}/users/me", side_effect=reply)
    client = HologramClient(async_get_clientsession(hass), API_KEY)
    assert await client.account_id() == "42"
    assert not statuses


async def test_nothing_readable(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry
) -> None:
    """When every organization is refused, setup is retried."""
    account.failures = {"/devices/100": REFUSED, "/devices/200": REFUSED}
    account.apply()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    device_entry = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "1")}
    )
    assert not await async_remove_config_entry_device(hass, entry, device_entry)


async def test_key_revoked_later(
    hass: HomeAssistant,
    account: Account,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A key that stops working starts the new-key flow."""
    await setup(hass, entry)
    account.failures["/organizations"] = (403, BAD_KEY)
    await poll(hass, account, freezer)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"


async def test_pages(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Every page is read, and a list that repeats itself is an error."""
    client = HologramClient(async_get_clientsession(hass), API_KEY)
    url = f"{BASE_URL}/devices"
    first = {"limit": "1000", "orgid": "100"}
    more = {"success": True, "continues": True, "lastid": 5001}
    second = {**first, "startafter": "5001"}
    # The mocker takes the first match, and page 1's parameters match page 2 too.
    aioclient_mock.get(
        url, params=second, json={"success": True, "data": [device(2, "B")]}
    )
    aioclient_mock.get(url, params=first, json={**more, "data": [device(1, "A")]})
    assert [sim.name for sim in await client.sims(100)] == ["A", "B"]

    aioclient_mock.clear_requests()
    aioclient_mock.get(url, params=first, json={**more, "data": []})
    with pytest.raises(HologramError, match="does not end"):
        await client.sims(100)


async def test_diagnostics_hide_the_account(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry
) -> None:
    """Neither the key nor anything naming the SIM is in the download."""
    await setup(hass, entry)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "1500000" in text
    for secret in (
        *(API_KEY, "Boat", "8900000000000", "35000000000000"),
        *("5001", "10.123", "20.456"),
    ):
        assert secret not in text


async def test_reload_code(
    hass: HomeAssistant, account: Account, entry: MockConfigEntry
) -> None:
    """The bundled hot reload brings the sensors back on freshly loaded code."""
    await setup(hass, entry)
    old = type(entry.runtime_data)
    await hass.services.async_call(DOMAIN, "reload_code", blocking=True)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert type(entry.runtime_data) is not old
    assert used(hass) == 1.5
