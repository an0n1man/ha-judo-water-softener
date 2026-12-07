"""Constants for JUDO Local."""
from homeassistant.const import Platform

DOMAIN = 'judo_local'
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER]
CONF_INTERVAL = 'scan_interval'
CONF_VALVE_CONTROLS = 'valve_controls'
DEFAULT_INTERVAL = 60
CONF_REQUEST_DELAY = "request_delay"
DEFAULT_REQUEST_DELAY = 5
