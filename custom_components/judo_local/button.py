"""Explicit device actions; never poll a write-only command."""
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from .const import CONF_VALVE_CONTROLS
from .entity import JudoEntity
from .protocol import button_commands

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities(JudoButton(c, key, cmd) for key, cmd in
                       button_commands(c.profile, entry.options.get(CONF_VALVE_CONTROLS, False)).items())

class JudoButton(JudoEntity, ButtonEntity):
    def __init__(self, coordinator, key, command):
        super().__init__(coordinator, key)
        self.command = command
        self._attr_icon = {'start_regeneration': 'mdi:refresh', 'open_water': 'mdi:valve-open',
                           'close_water': 'mdi:valve-closed', 'microleak_test': 'mdi:water-search'}[key]

    async def async_press(self):
        if not self.available:
            raise HomeAssistantError('JUDO device unavailable')
        await self.coordinator.async_command(self.command)
