"""Recommendation sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import KEY_LAST_PRECIPITATION, KEY_NOW, KEY_OUTBOUND, KEY_RETURN
from .coordinator import AdvisorConfigEntry, AdvisorCoordinator
from .engine.models import RideKind
from .entity import AdvisorEntity

PARALLEL_UPDATES = 0

RIDES: dict[str, RideKind] = {
    KEY_NOW: RideKind.NOW,
    KEY_OUTBOUND: RideKind.OUTBOUND,
    KEY_RETURN: RideKind.RETURN,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdvisorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of an advisor."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(RecommendationSensor(coordinator, key, kind) for key, kind in RIDES.items()),
            LastPrecipitationSensor(coordinator, KEY_LAST_PRECIPITATION),
        ]
    )


class RecommendationSensor(AdvisorEntity, SensorEntity):
    """Recommendation for one ride: state = recommended gear, attributes = details."""

    # Bulky or frequently changing details are not written to the recorder.
    _unrecorded_attributes = frozenset({"forecast", "data", "gear", "schema_version"})

    def __init__(self, coordinator: AdvisorCoordinator, key: str, kind: RideKind) -> None:
        super().__init__(coordinator, key)
        self._kind = kind

    @property
    def native_value(self) -> str:
        """Names of the recommended items or a status text."""
        return self.coordinator.data.rides[self._kind].state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Machine-readable recommendation (schema in docs/entities.md)."""
        return self.coordinator.data.rides[self._kind].attributes


class LastPrecipitationSensor(AdvisorEntity, SensorEntity):
    """Last observed precipitation (memory for the wet-road estimate)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> datetime | None:
        """Time precipitation was last observed."""
        return self.coordinator.data.evaluation.last_precipitation
