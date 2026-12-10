"""Read configured Home Assistant sources when their states change."""

from dataclasses import dataclass
import logging
import math

from homeassistant.components.climate.const import (
    CURRENT_HVAC_ACTIONS,
    ClimateEntityCapabilityAttribute,
    ClimateEntityStateAttribute,
    HVACAction,
)
from homeassistant.components.valve.const import ValveEntityStateAttribute
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import (
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CURRENT_TEMPERATURE,
    DOMAIN,
    HEATING,
    HEATING_ZONES,
    MIXER_SETTING,
    ROOM_MANIFOLD_TEMPERATURE,
    ROOM_MANIFOLD_TEMPERATURES,
    SYSTEM_COUNTS,
    SYSTEM_SOURCES,
    TARGET_TEMPERATURE,
    THERMOSTATS,
    UNKNOWN_ZONES,
    ZONE_READINGS,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reading:
    """Distinguish a missing value from an unavailable source."""

    value: float | int | bool | str | None = None
    available: bool = True
    unit: str | None = None


_UNAVAILABLE = Reading(available=False)
_UNKNOWN = Reading()


def _number(value: object) -> float | None:
    """Read finite source values without inventing a zero on failure."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        numeric = float(value)
    except (ValueError, OverflowError):
        return None
    return numeric if math.isfinite(numeric) else None


def _temperature(value: object, unit: str | None) -> Reading:
    """Use a stable native unit regardless of source or display preferences."""
    if (numeric := _number(value)) is None or unit not in UnitOfTemperature:
        return _UNKNOWN
    return Reading(
        TemperatureConverter.convert(numeric, unit, UnitOfTemperature.CELSIUS)
    )


def _mixer(state: State) -> Reading:
    """Mirror an opening percentage, numeric setting, or selected option."""
    if state.domain == "valve":
        position = _number(
            state.attributes.get(ValveEntityStateAttribute.CURRENT_POSITION)
        )
        if position is None or not 0 <= position <= 100:
            return _UNKNOWN
        return Reading(position, unit=PERCENTAGE)
    if state.domain in ("select", "input_select"):
        return Reading(state.state)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if (numeric := _number(state.state)) is not None:
        return Reading(numeric, unit=unit)
    if state.domain == "sensor" and unit is None:
        return Reading(state.state)
    return Reading(unit=unit)


class HeatingMonitor(DataUpdateCoordinator[dict[str, Reading]]):
    """Project source states into monitoring entities without polling."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        self.thermostats: tuple[str, ...] = tuple(entry.data.get(THERMOSTATS, ()))
        room_temperatures = entry.data.get(ROOM_MANIFOLD_TEMPERATURES, {})
        self.room_temperatures: dict[str, str] = {
            room: room_temperatures[room]
            for room in self.thermostats
            if room in room_temperatures
        }
        self.system_sources: dict[str, str] = {
            metric: entry.data[metric] for metric in SYSTEM_SOURCES if metric in entry.data
        }
        self.system_readings = tuple(self.system_sources) + (
            SYSTEM_COUNTS if self.thermostats else ()
        )
        self.system_device = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, translation_key="system"
        )
        self._entry_id = entry.entry_id
        self._registry = er.async_get(hass)
        self._entity_ids: dict[str, str | None] = {}
        self._unsubscribe: list[CALLBACK_TYPE] = []

    @property
    def reading_ids(self) -> set[str]:
        """Return the IDs of all readings configured for this installation."""
        return set(self.system_readings) | {
            f"{source}_{metric}"
            for source in self.thermostats
            for metric in self.zone_readings(source)
        }

    def zone_readings(self, reference: str) -> tuple[str, ...]:
        """Return the readings available for a thermostat's configuration."""
        if reference in self.room_temperatures:
            return (*ZONE_READINGS, ROOM_MANIFOLD_TEMPERATURE)
        return ZONE_READINGS

    @callback
    def async_zone_device(self, reference: str) -> DeviceInfo:
        """Group each thermostat's readings under its own device."""
        registered = self._registry.async_get(reference)
        entity_id = self._entity_ids[reference]
        state = self.hass.states.get(entity_id) if entity_id else None
        registered_name = (registered.name or registered.original_name) if registered else None
        name = registered_name or (state.name if state else entity_id)
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._entry_id}:{reference}")},
            **({"name": name} if name else {"translation_key": "room"}),
        )

    @callback
    def async_bind_sources(self) -> None:
        """Subscribe to source events, resolving registered entities by UUID."""
        self.async_unbind_sources()
        self._entity_ids = {
            reference: er.async_resolve_entity_id(self._registry, reference)
            for reference in (
                *self.thermostats,
                *self.system_sources.values(),
                *self.room_temperatures.values(),
            )
        }
        entity_ids = {entity_id for entity_id in self._entity_ids.values() if entity_id}
        if entity_ids:
            self._unsubscribe = [
                async_track_state_change_event(
                    self.hass, entity_ids, self._async_source_changed
                ),
                async_track_entity_registry_updated_event(
                    self.hass, entity_ids, self._async_source_registry_changed
                ),
            ]
        self._async_source_changed()

    @callback
    def async_unbind_sources(self) -> None:
        """Detach source event listeners when unloading or rebinding."""
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()

    @callback
    def _async_source_registry_changed(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        if event.data["action"] == "update" and "entity_id" in event.data["changes"]:
            self.async_bind_sources()

    @callback
    def _async_source_changed(self, _event: Event | None = None) -> None:
        data: dict[str, Reading] = {}
        active_zones = 0
        unknown_zones = 0
        for reference in self.thermostats:
            current, target, heating = self._thermostat_readings(reference)
            data[f"{reference}_{CURRENT_TEMPERATURE}"] = current
            data[f"{reference}_{TARGET_TEMPERATURE}"] = target
            data[f"{reference}_{HEATING}"] = heating
            active_zones += heating.value is True
            unknown_zones += heating.value is None

        if self.thermostats:
            data[HEATING_ZONES] = Reading(
                active_zones if unknown_zones < len(self.thermostats) else None
            )
            data[UNKNOWN_ZONES] = Reading(unknown_zones)

        for metric, reference in self.system_sources.items():
            data[metric] = self._sensor_reading(reference, mixer=metric == MIXER_SETTING)
        for room, reference in self.room_temperatures.items():
            data[f"{room}_{ROOM_MANIFOLD_TEMPERATURE}"] = self._sensor_reading(reference)
        if data != self.data:
            self.async_set_updated_data(data)

    def _sensor_reading(self, reference: str, *, mixer: bool = False) -> Reading:
        state = self._source_state(reference)
        if isinstance(state, Reading):
            return state
        if mixer:
            return _mixer(state)
        return _temperature(state.state, state.attributes.get(ATTR_UNIT_OF_MEASUREMENT))

    def _source_state(self, reference: str) -> State | Reading:
        entity_id = self._entity_ids[reference]
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state == STATE_UNAVAILABLE:
            return _UNAVAILABLE
        if state.state == STATE_UNKNOWN:
            return _UNKNOWN
        return state

    def _thermostat_readings(self, reference: str) -> tuple[Reading, Reading, Reading]:
        state = self._source_state(reference)
        if isinstance(state, Reading):
            return state, state, state
        attributes = state.attributes
        unit = attributes.get(
            ClimateEntityCapabilityAttribute.TEMPERATURE_UNIT,
            self.hass.config.units.temperature_unit,
        )
        current = _temperature(
            attributes.get(ClimateEntityStateAttribute.CURRENT_TEMPERATURE), unit
        )
        target = _temperature(
            attributes.get(ClimateEntityStateAttribute.TARGET_TEMPERATURE), unit
        )
        action = attributes.get(ClimateEntityStateAttribute.HVAC_ACTION)
        heating = (
            Reading(action in (HVACAction.HEATING, HVACAction.PREHEATING))
            if action in CURRENT_HVAC_ACTIONS
            else _UNKNOWN
        )
        return current, target, heating
