"""Departure time entities (changeable from dashboards without reconfiguring)."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import KEY_OUTBOUND_DEPARTURE, KEY_RETURN_DEPARTURE
from .coordinator import AdvisorConfigEntry, AdvisorCoordinator
from .engine.models import RideKind
from .entity import AdvisorEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdvisorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the departure time entities."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            DepartureTime(coordinator, KEY_OUTBOUND_DEPARTURE, RideKind.OUTBOUND),
            DepartureTime(coordinator, KEY_RETURN_DEPARTURE, RideKind.RETURN),
        ]
    )


class DepartureTime(AdvisorEntity, TimeEntity):
    """Departure time of the outbound or return ride (persisted by the coordinator)."""

    def __init__(self, coordinator: AdvisorCoordinator, key: str, kind: RideKind) -> None:
        super().__init__(coordinator, key)
        self._kind = kind

    @property
    def native_value(self) -> time | None:
        """Current departure time."""
        if self._kind is RideKind.OUTBOUND:
            return self.coordinator.outbound
        return self.coordinator.return_

    async def async_set_value(self, value: time) -> None:
        """Change the departure time and re-evaluate."""
        await self.coordinator.async_set_departure(
            self._kind, value.replace(second=0, microsecond=0)
        )
