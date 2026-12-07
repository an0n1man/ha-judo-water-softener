"""JUDO status flags."""
from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
from .entity import JudoValueEntity
from .protocol import SOFTENERS

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    family = c.profile.family
    keys = []
    if family in SOFTENERS:
        keys.append('salt_low')
    if family in {'pro', 'xl', 'zewa'}:
        keys += ['leak_detected', 'water_limit_alarm']
    if family in {'pro', 'xl'}:
        keys.append('protection_enabled')
    if family == 'zewa':
        keys += ['holiday_mode', 'sleep_mode', 'learning_mode']
    async_add_entities(JudoBinarySensor(c, key) for key in keys)

class JudoBinarySensor(JudoValueEntity, BinarySensorEntity):
    def __init__(self, coordinator, key):
        super().__init__(coordinator, key)
        if key == 'leak_detected':
            self._attr_device_class = BinarySensorDeviceClass.MOISTURE
        elif key in {'salt_low', 'water_limit_alarm'}:
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self):
        return self.coordinator.data.get(self.key)
