from homeassistant.components.number import NumberEntity,NumberMode
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from .entity import JudoEntity

async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data
    fields=[('hardness_dh','Set desired hardness','set_hardness','°dH',1,20),('salt_warning','Set salt warning threshold','set_salt_warning','d',1,255),('sleep_duration','Set sleep duration','set_sleep_duration','h',1,10)]
    async_add_entities(JudoNumber(c,*f) for f in fields if f[2] in c.catalog)
class JudoNumber(JudoEntity,NumberEntity):
    _attr_entity_category=EntityCategory.CONFIG
    _attr_mode=NumberMode.BOX
    _attr_native_step=1
    def __init__(self,c,key,name,command,unit,minimum,maximum):
        super().__init__(c,key+'_setting',name); self.read_key=key; self.command=command
        self._attr_native_unit_of_measurement=unit; self._attr_native_min_value=minimum; self._attr_native_max_value=maximum
        self._attr_entity_registry_enabled_default=False
    @property
    def native_value(self): return self.coordinator.data.get(self.read_key)
    @property
    def available(self): return super().available and self.native_value is not None and (self.read_key!='hardness_dh' or self.coordinator.data.get('hardness_unit')=='°dH')
    async def async_set_native_value(self,value):
        if not self.available or value!=int(value) or not self.native_min_value<=value<=self.native_max_value: raise HomeAssistantError('Value outside supported range or current setting unavailable')
        await self.coordinator.execute(self.command,f'{int(value):02X}')
