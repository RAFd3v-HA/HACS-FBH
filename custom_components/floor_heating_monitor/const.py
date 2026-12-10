"""Constants for the floor heating monitor."""

DOMAIN = "floor_heating_monitor"

THERMOSTATS = "thermostats"
ROOM_MANIFOLD_TEMPERATURES = "room_manifold_temperatures"
SUPPLY_TEMPERATURE = "supply_temperature"
MIXER_SETTING = "mixer_setting"
MANIFOLD_SUPPLY_TEMPERATURE = "manifold_supply_temperature"
SYSTEM_SOURCES = (SUPPLY_TEMPERATURE, MIXER_SETTING, MANIFOLD_SUPPLY_TEMPERATURE)

CURRENT_TEMPERATURE = "current_temperature"
TARGET_TEMPERATURE = "target_temperature"
ROOM_MANIFOLD_TEMPERATURE = "room_manifold_temperature"
HEATING = "heating"
ZONE_READINGS = (CURRENT_TEMPERATURE, TARGET_TEMPERATURE, HEATING)

HEATING_ZONES = "heating_zones"
UNKNOWN_ZONES = "unknown_zones"
SYSTEM_COUNTS = (HEATING_ZONES, UNKNOWN_ZONES)
