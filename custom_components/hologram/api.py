"""Read-only client for the Hologram REST API (https://docs.hologram.io/api/v1)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import aiohttp

BASE_URL = "https://dashboard.hologram.io/api/1"
TIMEOUT = 30
PAGE_SIZE = 1000  # the most /organizations accepts; /devices takes more
RATE_LIMIT_WAIT = 10  # Hologram asks for 5-10 seconds


class HologramError(Exception):
    """Hologram answered with an error."""


class HologramAuthError(HologramError):
    """The API key was refused."""


class HologramConnectionError(HologramError):
    """No usable answer from Hologram."""


@dataclass(frozen=True, slots=True)
class Usage:
    """What a SIM used in this billing period."""

    data_used: int
    last_report: datetime | None
    billing_period_end: datetime | None


@dataclass(frozen=True, slots=True)
class Location:
    """Roughly where a SIM is; Hologram does not say since when."""

    latitude: float
    longitude: float
    accuracy: float


@dataclass(frozen=True, slots=True)
class Sim:
    """One SIM, as its Hologram device lists it."""

    sim_id: str
    org_id: int
    device_id: int | None
    name: str
    iccid: str | None
    status: str | None
    network: str | None
    last_connected: datetime | None
    connected: bool | None
    radio_type: str | None
    data_limit: int | None
    modem: str | None
    imei: str | None
    usage: Usage | None = None
    location: Location | None = None


def _parse_time(value: str | None) -> datetime | None:
    """Parse Hologram's "2026-12-24 12:59:43", which is UTC."""
    try:
        return datetime.strptime(value or "", "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    except TypeError, ValueError:  # empty, or a zero date
        return None


def _parse_usage(data: dict[str, Any]) -> Usage:
    """Return the usage in a /usage/billing/simcard reply."""
    open_sessions = data.get("open_sessions") or []
    reports = [
        _parse_time(session.get("time_of_last_usage")) for session in open_sessions
    ] + [
        _parse_time(session.get("session_end"))
        for session in data.get("most_recent_sessions") or []
    ]
    return Usage(
        # current_billing_usage only counts sessions that have ended.
        data_used=int(data["current_billing_usage"])
        + sum(int(session.get("bytes") or 0) for session in open_sessions),
        last_report=max((time for time in reports if time), default=None),
        billing_period_end=_parse_time(data.get("billing_period_end")),
    )


def _parse_location(entry: dict[str, Any]) -> Location | None:
    """Return a /devices/locations entry; its fields are "" when not known."""
    try:
        return Location(
            latitude=float(entry["latitude"]),
            longitude=float(entry["longitude"]),
            accuracy=float(entry.get("range") or 0),
        )
    except KeyError, TypeError, ValueError:
        return None


def _parse_sim(device: dict[str, Any], org_id: int) -> Sim | None:
    """Return the SIM of a Hologram device, None when it has no SIM."""
    links = (device.get("links") or {}).get("cellular") or []
    if not links or not device.get("simcardid"):
        return None
    # An eUICC SIM has one link per profile: the last one to connect is in use.
    link = max(links, key=lambda item: item.get("last_connect_time") or "")
    # lastsession is not in Hologram's API documentation, so expect anything.
    session = device.get("lastsession")
    if not isinstance(session, dict):
        session = {}
    active = session.get("active")
    limit = link.get("data_limit_bytes")
    model = device.get("model")
    return Sim(
        sim_id=str(device["simcardid"]),
        org_id=org_id,
        device_id=device.get("id"),
        name=device.get("name") or f"SIM {device['simcardid']}",
        iccid=link.get("sim"),
        status=link.get("state"),
        network=link.get("last_network_used"),
        last_connected=_parse_time(link.get("last_connect_time")),
        connected=active if isinstance(active, bool) else None,
        radio_type=session.get("radio_access_technology") or None,
        data_limit=limit if isinstance(limit, int) else None,
        modem=model if model != "Unknown" else None,
        imei=device.get("imei") or None,
    )


class HologramClient:
    """Read an account's SIMs and their data usage."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        """Keep the session and the key."""
        self._session = session
        self._auth = aiohttp.BasicAuth("apikey", api_key)

    async def account_id(self) -> str:
        """Return the ID of the account the key belongs to."""
        return str((await self._get("/users/me"))["data"]["id"])

    async def organizations(self) -> list[int]:
        """Return the IDs of the organizations the key can see."""
        return [org["id"] for org in await self._get_all("/organizations")]

    async def sims(self, org_id: int) -> list[Sim]:
        """Return an organization's SIMs, without their usage."""
        devices = await self._get_all("/devices", orgid=org_id)
        return [sim for device in devices if (sim := _parse_sim(device, org_id))]

    async def locations(self, org_id: int) -> dict[int, Location]:
        """Return where an organization's devices are, by device ID."""
        try:
            return {
                entry["deviceid"]: location
                for entry in await self._get_all("/devices/locations", orgid=org_id)
                if (location := _parse_location(entry))
            }
        except (KeyError, TypeError, ValueError) as err:
            msg = f"Unexpected locations reply: {err!r}"
            raise HologramError(msg) from err

    async def usage(self, sim: Sim) -> Usage:
        """Return a SIM's usage in this billing period."""
        # Without orgid Hologram says "SIM card not found" for any SIM outside
        # the account's default organization.
        reply = await self._get(
            f"/usage/billing/simcard/{sim.sim_id}",
            orgid=sim.org_id,
            with_session_details="true",
        )
        try:
            return _parse_usage(reply["data"])
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            msg = f"Unexpected usage reply: {err!r}"
            raise HologramError(msg) from err

    async def _get_all(self, path: str, **params: str | int) -> list[dict[str, Any]]:
        """Return the records of every page."""
        records: list[dict[str, Any]] = []
        cursor: dict[str, str | int] = {}
        while True:
            reply = await self._get(path, limit=PAGE_SIZE, **params, **cursor)
            records += reply["data"]
            if not reply.get("continues"):
                return records
            if reply.get("lastid") in (None, cursor.get("startafter")):
                msg = f"Hologram's list of {path} does not end"
                raise HologramError(msg)
            cursor = {"startafter": reply["lastid"]}

    async def _get(self, path: str, **params: str | int) -> dict[str, Any]:
        """GET a path, waiting once when Hologram says it is too fast."""
        status, reply = await self._request(path, params)
        if status == HTTPStatus.TOO_MANY_REQUESTS:
            await asyncio.sleep(RATE_LIMIT_WAIT)
            status, reply = await self._request(path, params)
        if status == HTTPStatus.OK and reply.get("success"):
            return reply
        error = str(reply.get("error") or f"HTTP {status}")
        # A bad key is a 403, and so is a permission the key's user lacks.
        if status == HTTPStatus.UNAUTHORIZED or (
            status == HTTPStatus.FORBIDDEN and "invalid api key" in error.lower()
        ):
            raise HologramAuthError(error)
        if (
            status == HTTPStatus.TOO_MANY_REQUESTS
            or status >= HTTPStatus.INTERNAL_SERVER_ERROR
        ):
            raise HologramConnectionError(error)
        raise HologramError(error)

    async def _request(
        self, path: str, params: dict[str, str | int]
    ) -> tuple[int, dict[str, Any]]:
        """Return the HTTP status and the JSON reply ({} when there is none)."""
        try:
            async with (
                asyncio.timeout(TIMEOUT),
                self._session.get(
                    f"{BASE_URL}{path}", params=params, auth=self._auth
                ) as response,
            ):
                try:
                    reply = await response.json(content_type=None)
                except ValueError:
                    reply = None
                return response.status, reply if isinstance(reply, dict) else {}
        except (TimeoutError, aiohttp.ClientError) as err:
            msg = f"No answer from Hologram: {err or type(err).__name__}"
            raise HologramConnectionError(msg) from err
