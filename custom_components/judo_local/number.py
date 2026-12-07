"""Writable settings with readback; no optimistic state updates."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from .entity import JudoValueEntity
from .protocol import SOFTENERS, JudoError, setting_command

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    if c.profile.family not in SOFTENERS:
        return
    keys = ['target_hardness', 'salt_warning_days']
    if c.profile.family != 'xl':
        keys.append('salt_mass')
    async_add_entities(JudoNumber(c, key) for key in keys)

class JudoNumber(JudoValueEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key)
        # Unique IDs are per platform, but suffix is explicit for clarity.
        self._attr_unique_id += '_set'
        self._attr_translation_key += '_set'
        (self._attr_native_max_value, self._attr_native_step,
         self._attr_native_unit_of_measurement) = {
            'target_hardness': (20, 1, '°dH'),
            'salt_warning_days': (255, 1, 'd'),
            'salt_mass': (65.535, 0.001, 'kg'),
        }[key]

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)

    async def async_set_native_value(self, value):
        if not self.available:
            raise HomeAssistantError('Setting unavailable; verify device and hardness unit')
        try:
            command = setting_command(self.coordinator.profile, self.key, value)
        except JudoError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_command(command)
