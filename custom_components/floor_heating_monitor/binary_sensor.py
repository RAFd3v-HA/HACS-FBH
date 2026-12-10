"""Room heating indicators that reflect actual thermostat activity."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MonitorEntry
from .const import HEATING
from .entity import MonitorEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a heating indicator for every monitored room."""
    monitor = entry.runtime_data
    async_add_entities(
        HeatingBinarySensor(
            monitor, HEATING, f"{source}_{HEATING}", monitor.async_zone_device(source)
        )
        for source in monitor.thermostats
    )


class HeatingBinarySensor(MonitorEntity, BinarySensorEntity):
    """Report heat or preheat, including an unknown state."""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    @property
    def is_on(self) -> bool | None:
        """Return the thermostat's current heating activity."""
        value = self.reading.value
        return value if isinstance(value, bool) else None
