"""Poll Hologram for the account's SIMs."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    HologramAuthError,
    HologramClient,
    HologramConnectionError,
    HologramError,
    Location,
    Sim,
    Usage,
)
from .const import DOMAIN, LOGGER

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant

type HologramConfigEntry = ConfigEntry[HologramCoordinator]


class HologramCoordinator(DataUpdateCoordinator[dict[str, Sim]]):
    """The account's SIMs, by SIM ID."""

    config_entry: HologramConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: HologramConfigEntry, client: HologramClient
    ) -> None:
        """Poll every 15 minutes; Hologram's own figures change every few hours."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=15),
            always_update=False,
        )
        self._client = client
        self._highest: dict[str, tuple[int, datetime | None]] = {}
        self._warned: set[str] = set()

    async def _async_update_data(self) -> dict[str, Sim]:
        """Read every SIM of every organization."""
        try:
            return await self._read_sims()
        except HologramAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except HologramError as err:
            raise UpdateFailed(str(err)) from err

    async def _read_sims(self) -> dict[str, Sim]:
        sims: dict[str, Sim] = {}
        org_ids = await self._client.organizations()
        refused: HologramError | None = None
        for org_id in org_ids:
            try:
                org_sims = await self._client.sims(org_id)
            except HologramAuthError, HologramConnectionError:
                raise
            except HologramError as err:
                refused = err
                self._warn_once(f"organization {org_id}", err)
                continue
            self._warned.discard(f"organization {org_id}")
            # shortcut: one request per SIM, one at a time; with hundreds of SIMs
            # switch to /devices' cur_billing_data_used and /usage/data.
            locations = await self._locations(org_id) if org_sims else {}
            for sim in org_sims:
                sims[sim.sim_id] = replace(
                    sim,
                    usage=await self._usage(sim),
                    location=locations.get(sim.device_id),
                )
        if refused and not sims:
            raise refused
        return sims

    async def _locations(self, org_id: int) -> dict[int, Location]:
        """Return an organization's locations; without them the rest still works."""
        try:
            locations = await self._client.locations(org_id)
        except HologramAuthError:
            raise
        except HologramError as err:
            self._warn_once(f"the locations of organization {org_id}", err)
            return {}
        self._warned.discard(f"the locations of organization {org_id}")
        return locations

    async def _usage(self, sim: Sim) -> Usage | None:
        """Return a SIM's usage, None when Hologram refuses only that."""
        try:
            usage = await self._client.usage(sim)
        except HologramAuthError, HologramConnectionError:
            raise
        except HologramError as err:
            self._warn_once(f"the usage of SIM {sim.sim_id}", err)
            return None
        self._warned.discard(f"the usage of SIM {sim.sim_id}")
        # When a session ends, its bytes move from one figure to the other. If they
        # are briefly in neither, Home Assistant's statistics would take the drop for
        # a new billing period and count the whole total again.
        # shortcut: a restart forgets the total; store it if one ever hits such a dip.
        total, period_end = usage.data_used, usage.billing_period_end
        if sim.sim_id in self._highest:
            old_total, old_end = self._highest[sim.sim_id]
            if period_end and old_end and period_end < old_end:
                total, period_end = old_total, old_end  # a late reply
            elif not (period_end and old_end and period_end > old_end):
                total, period_end = max(total, old_total), old_end or period_end
        self._highest[sim.sim_id] = total, period_end
        return replace(usage, data_used=total)

    def _warn_once(self, what: str, err: HologramError) -> None:
        if what not in self._warned:
            self._warned.add(what)
            LOGGER.warning("Hologram does not let us read %s: %s", what, err)
