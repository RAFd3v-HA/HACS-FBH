"""Temperature, mixer, and heating summary sensors."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MonitorEntry
from .const import (
    CURRENT_TEMPERATURE,
    HEATING,
    MANIFOLD_SUPPLY_TEMPERATURE,
    MIXER_SETTING,
    ROOM_MANIFOLD_TEMPERATURE,
    SUPPLY_TEMPERATURE,
    SYSTEM_COUNTS,
    TARGET_TEMPERATURE,
)
from .entity import MonitorEntity
from .monitor import HeatingMonitor

_MEASURED_TEMPERATURES = {
    CURRENT_TEMPERATURE,
    ROOM_MANIFOLD_TEMPERATURE,
    SUPPLY_TEMPERATURE,
    MANIFOLD_SUPPLY_TEMPERATURE,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonitorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the selected system readings and the room temperatures."""
    monitor = entry.runtime_data
    entities = [
        MonitorSensor(monitor, metric, metric, monitor.system_device)
        for metric in monitor.system_readings
    ]
    for source in monitor.thermostats:
        device = monitor.async_zone_device(source)
        entities.extend(
            MonitorSensor(monitor, metric, f"{source}_{metric}", device)
            for metric in monitor.zone_readings(source)
            if metric != HEATING
        )
    async_add_entities(entities)


class MonitorSensor(MonitorEntity, SensorEntity):
    """Expose a numeric reading or a categorical mixer setting."""

    def __init__(
        self, monitor: HeatingMonitor, metric: str, unique_id: str, device: DeviceInfo
    ) -> None:
        super().__init__(monitor, metric, unique_id, device)
        if metric in _MEASURED_TEMPERATURES or metric == TARGET_TEMPERATURE:
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
        if metric in _MEASURED_TEMPERATURES or metric in SYSTEM_COUNTS:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | int | str | None:
        """Return the source value as a sensor state."""
        return self.reading.value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Preserve the mixer unit, which depends on the selected source."""
        if self._attr_translation_key == MIXER_SETTING:
            return self.reading.unit
        return super().native_unit_of_measurement
