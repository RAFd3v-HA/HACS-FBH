"""Select the Home Assistant entities to monitor."""

from typing import Any

import probatio
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import (
    DOMAIN,
    MANIFOLD_SUPPLY_TEMPERATURE,
    MIXER_SETTING,
    ROOM_MANIFOLD_TEMPERATURES,
    SUPPLY_TEMPERATURE,
    SYSTEM_SOURCES,
    THERMOSTATS,
)

SOURCE_DOMAINS = {
    THERMOSTATS: ["climate"],
    SUPPLY_TEMPERATURE: ["sensor"],
    MIXER_SETTING: ["sensor", "number", "input_number", "valve", "select", "input_select"],
    MANIFOLD_SUPPLY_TEMPERATURE: ["sensor"],
}


class FloorHeatingMonitorConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure the central readings and room thermostats."""

    VERSION = 1

    def __init__(self) -> None:
        """Store selections between the two setup steps."""
        self._data: dict[str, Any] = {}
        self._room_fields: dict[str, str] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the monitor."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self._configure("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the configured sources."""
        return await self._configure("reconfigure", user_input)

    async def _configure(
        self, step: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        registry = er.async_get(self.hass)
        entry = self._get_reconfigure_entry() if step == "reconfigure" else None
        excluded = self._excluded_entities(entry)
        errors: dict[str, str] = {}

        if user_input is not None:
            data: dict[str, Any] = {}
            existing_rooms = {
                er.async_resolve_entity_id(registry, reference): reference
                for reference in (entry.data.get(THERMOSTATS, ()) if entry else ())
            }
            for field, domains in SOURCE_DOMAINS.items():
                selection = user_input.get(field)
                if not selection:
                    continue
                references = selection if field == THERMOSTATS else [selection]
                sources: list[str] = []
                for reference in references:
                    source = self._source_reference(registry, reference, domains, excluded)
                    if source is None:
                        errors[field] = "invalid_source"
                        break
                    if field == THERMOSTATS:
                        entity_id = er.async_resolve_entity_id(registry, source)
                        source = existing_rooms.get(entity_id, source)
                    sources.append(source)
                else:
                    data[field] = (
                        list(dict.fromkeys(sources))
                        if field == THERMOSTATS
                        else sources[0]
                    )

            if not data and not errors:
                errors["base"] = "no_sources"
            if not errors:
                self._data = data
                if THERMOSTATS not in data:
                    return self._finish(entry)
                self._room_fields = {
                    self._room_label(registry, reference): reference
                    for reference in data[THERMOSTATS]
                }
                return await self.async_step_room_temperatures()

        schema = probatio.Schema(
            {
                probatio.Optional(field): EntitySelector(
                    EntitySelectorConfig(
                        filter={"domain": domains},
                        multiple=field == THERMOSTATS,
                        exclude_entities=sorted(excluded),
                    )
                )
                for field, domains in SOURCE_DOMAINS.items()
            }
        )
        if user_input is not None:
            suggested = user_input
        elif entry:
            suggested = {
                field: entity_id
                for field in SYSTEM_SOURCES
                if (reference := entry.data.get(field))
                and (entity_id := er.async_resolve_entity_id(registry, reference))
            }
            suggested[THERMOSTATS] = [
                entity_id
                for reference in entry.data.get(THERMOSTATS, ())
                if (entity_id := er.async_resolve_entity_id(registry, reference))
            ]
        else:
            suggested = {
                THERMOSTATS: sorted(
                    entity_id
                    for entity_id in self.hass.states.async_entity_ids("climate")
                    if entity_id.endswith("_thermostat_fbh")
                )
            }
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            last_step=False,
        )

    async def async_step_room_temperatures(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select an optional manifold temperature sensor for each thermostat."""
        registry = er.async_get(self.hass)
        entry = self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None
        excluded = self._excluded_entities(entry)
        errors: dict[str, str] = {}
        if user_input is not None:
            room_temperatures: dict[str, str] = {}
            for label, thermostat in self._room_fields.items():
                if not (selection := user_input.get(label)):
                    continue
                if source := self._source_reference(registry, selection, ["sensor"], excluded):
                    room_temperatures[thermostat] = source
                else:
                    errors[label] = "invalid_source"
            if not errors:
                if room_temperatures:
                    self._data[ROOM_MANIFOLD_TEMPERATURES] = room_temperatures
                return self._finish(entry)

        schema = probatio.Schema(
            {
                probatio.Optional(label): EntitySelector(
                    EntitySelectorConfig(
                        filter={"domain": "sensor"}, exclude_entities=sorted(excluded)
                    )
                )
                for label in self._room_fields
            }
        )
        suggested = user_input
        if suggested is None and entry:
            previous = entry.data.get(ROOM_MANIFOLD_TEMPERATURES, {})
            suggested = {
                label: entity_id
                for label, thermostat in self._room_fields.items()
                if (reference := previous.get(thermostat))
                and (entity_id := er.async_resolve_entity_id(registry, reference))
            }
        return self.async_show_form(
            step_id="room_temperatures",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            last_step=True,
        )

    def _room_label(self, registry: er.EntityRegistry, reference: str) -> str:
        """Use a unique, readable field name for the form's dynamic labels."""
        registered = registry.async_get(reference)
        entity_id = registered.entity_id if registered else reference
        state = self.hass.states.get(entity_id)
        name = state.name if state else None
        if registered:
            name = registered.name or registered.original_name or name
        return f"{name} ({entity_id})" if name and name != entity_id else entity_id

    def _source_reference(
        self,
        registry: er.EntityRegistry,
        reference: str,
        domains: list[str],
        excluded: set[str],
    ) -> str | None:
        """Resolve a supported source without allowing the monitor to read itself."""
        entity_id = er.async_resolve_entity_id(registry, reference)
        if (
            entity_id is None
            or entity_id.partition(".")[0] not in domains
            or entity_id in excluded
        ):
            return None
        if registered := registry.async_get(entity_id):
            return registered.id
        return entity_id if self.hass.states.get(entity_id) else None

    def _excluded_entities(self, entry: ConfigEntry | None) -> set[str]:
        """List the sensors published by this integration."""
        if entry is None:
            return set()
        registry = er.async_get(self.hass)
        return {
            item.entity_id
            for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        }

    def _finish(self, entry: ConfigEntry | None) -> ConfigFlowResult:
        """Save the complete configuration once all sources are selected."""
        if entry:
            return self.async_update_reload_and_abort(
                entry, data=self._data, reload_even_if_entry_is_unchanged=False
            )
        return self.async_create_entry(title="Floor Heating Monitor", data=self._data)
