"""Common behavior for readings derived from the monitored sources."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .monitor import HeatingMonitor, Reading


class MonitorEntity(CoordinatorEntity[HeatingMonitor]):
    """A read-only entity with a stable identity."""

    _attr_has_entity_name = True

    def __init__(
        self, monitor: HeatingMonitor, metric: str, unique_id: str, device: DeviceInfo
    ) -> None:
        super().__init__(monitor)
        self._attr_translation_key = metric
        self._attr_unique_id = unique_id
        self._attr_device_info = device

    @property
    def reading(self) -> Reading:
        """Return the latest reading for this entity."""
        return self.coordinator.data[self._attr_unique_id]

    @property
    def available(self) -> bool:
        """Show when the underlying source is unavailable."""
        return super().available and self.reading.available
