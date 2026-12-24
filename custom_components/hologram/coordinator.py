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
    Sim,
    Usage,
)
from .const import DOMAIN, LOGGER

if TYPE_CHECKING:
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
        self._highest: dict[str, Usage] = {}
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
            for sim in org_sims:
                sims[sim.sim_id] = replace(sim, usage=await self._usage(sim))
        if refused and not sims:
            raise refused
        return sims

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
        highest = self._highest.get(sim.sim_id)
        if (
            highest
            and usage.billing_period_end
            and highest.billing_period_end == usage.billing_period_end
            and highest.data_used > usage.data_used
        ):
            usage = replace(usage, data_used=highest.data_used)
        self._highest[sim.sim_id] = usage
        return usage

    def _warn_once(self, what: str, err: HologramError) -> None:
        if what not in self._warned:
            self._warned.add(what)
            LOGGER.warning("Hologram does not let us read %s: %s", what, err)
