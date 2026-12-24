"""A made-up Hologram account."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_API_KEY
from pytest_homeassistant.common import MockConfigEntry

from custom_components.hologram.api import BASE_URL
from custom_components.hologram.const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

API_KEY = "made-up-key"
PERIOD_END = "2027-01-18 19:26:00"
BAD_KEY = {"success": False, "error": "Invalid API Key"}


def device(sim_id: int, name: str, **link: Any) -> dict[str, Any]:
    """Return a device as /devices lists it."""
    return {
        "id": sim_id + 5000,
        "name": name,
        "simcardid": sim_id,
        "imei": f"35000000000000{sim_id}",
        "model": "Example Modem",
        "lastsession": {"active": True, "radio_access_technology": "LTE"},
        "links": {
            "cellular": [
                {
                    "sim": f"8900000000000{sim_id}",
                    "state": "LIVE",
                    "last_network_used": "Example Wireless",
                    "last_connect_time": "2026-12-24 12:59:43",
                    "data_limit_bytes": 500_000_000,
                    **link,
                }
            ]
        },
    }


def location(
    sim_id: int, latitude: float | str, longitude: float | str, accuracy: float | str
) -> dict[str, Any]:
    """Return a device's entry in /devices/locations."""
    return {
        "deviceid": sim_id + 5000,
        "latitude": latitude,
        "longitude": longitude,
        "range": accuracy,
    }


def usage(
    ended: int, still_open: int = 0, period_end: str | None = PERIOD_END
) -> dict[str, Any]:
    """Return a reply of /usage/billing/simcard."""
    sessions = [
        {
            "linkid": 1,
            "session_begin": "2026-12-24 12:59:43",
            "time_of_last_usage": "2026-12-24 14:59:43",
            "bytes": still_open,
        }
    ]
    return {
        "success": True,
        "data": {
            "current_billing_usage": ended,
            "billing_period_end": period_end,
            "most_recent_sessions": [
                {
                    "linkid": 1,
                    "session_begin": "2026-12-24 12:59:29",
                    "session_end": "2026-12-24 12:59:41",
                    "session_bytes": 0,
                }
            ],
            "open_sessions": sessions if still_open else [],
        },
    }


class Account:
    """What the fake API answers; tests change it between polls."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        """Two organizations: one with a SIM, one without."""
        self._mocker = mocker
        self.devices: dict[int, Any] = {100: [device(1, "Boat")], 200: []}
        self.usage: dict[int, Any] = {1: usage(1_000_000, 500_000)}
        self.locations: dict[int, Any] = {100: [location(1, 10.123, "-20.456", 1500)]}
        self.failures: dict[str, tuple[int, dict[str, Any]]] = {}

    def apply(self) -> None:
        """Register the replies. Any other URL makes the test fail."""
        self._mocker.clear_requests()
        self._reply("/users/me", {"success": True, "data": {"id": 42}})
        self._reply(
            "/organizations",
            {"success": True, "data": [{"id": org} for org in self.devices]},
            limit=1000,
        )
        for org, devices in self.devices.items():
            self._reply(
                "/devices",
                {"success": True, "continues": False, "data": devices},
                fail_as=f"/devices/{org}",
                limit=1000,
                orgid=org,
            )
            self._reply(
                "/devices/locations",
                {"success": True, "data": self.locations.get(org, [])},
                fail_as=f"/devices/locations/{org}",
                limit=1000,
                orgid=org,
            )
            for item in devices:
                if "simcardid" not in item:
                    continue
                self._reply(
                    f"/usage/billing/simcard/{item['simcardid']}",
                    self.usage.get(item["simcardid"], usage(0)),
                    orgid=org,
                    with_session_details="true",
                )

    def _reply(
        self,
        path: str,
        json: dict[str, Any],
        fail_as: str | None = None,
        **params: str | int,
    ) -> None:
        status, body = self.failures.get(fail_as or path, (200, json))
        self._mocker.get(
            f"{BASE_URL}{path}",
            params={key: str(value) for key, value in params.items()},
            status=status,
            json=body,
        )


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components."""


@pytest.fixture(autouse=True)
def no_wait() -> Generator[None]:
    """Do not wait out a rate limit."""
    with patch("custom_components.hologram.api.RATE_LIMIT_WAIT", 0):
        yield


@pytest.fixture
def account(aioclient_mock: AiohttpClientMocker) -> Account:
    """Return a healthy account."""
    fake = Account(aioclient_mock)
    fake.apply()
    return fake


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return the account's config entry."""
    mock = MockConfigEntry(
        domain=DOMAIN,
        title="Hologram",
        unique_id="42",
        data={CONF_API_KEY: API_KEY},
    )
    mock.add_to_hass(hass)
    return mock
