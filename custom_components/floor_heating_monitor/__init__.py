"""Set up the floor heating monitoring integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import DOMAIN
from .monitor import HeatingMonitor

type MonitorEntry = ConfigEntry[HeatingMonitor]

PLATFORMS = (Platform.SENSOR, Platform.BINARY_SENSOR)


async def async_setup_entry(hass: HomeAssistant, entry: MonitorEntry) -> bool:
    """Create the configured monitoring entities and start listening."""
    monitor = entry.runtime_data = HeatingMonitor(hass, entry)
    monitor.async_bind_sources()
    entry.async_on_unload(monitor.async_unbind_sources)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entity_registry = er.async_get(hass)
    reading_ids = monitor.reading_ids
    for registered in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if registered.platform == DOMAIN and registered.unique_id not in reading_ids:
            entity_registry.async_remove(registered.entity_id)

    device_registry = dr.async_get(hass)
    device_ids = {(DOMAIN, entry.entry_id)} | {
        (DOMAIN, f"{entry.entry_id}:{reference}") for reference in monitor.thermostats
    }
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if not device.identifiers & device_ids:
            device_registry.async_remove_device(device.id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MonitorEntry) -> bool:
    """Unload the platforms and their listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
