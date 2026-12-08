from homeassistant.components.button import ButtonEntity
from .entity import JudoEntity

LABELS={'regenerate':'Start regeneration','close_water':'Close water supply','open_water':'Open water supply','set_leakage_alarm':'Set leakage alarm','reset_leakage_alarm':'Reset leakage alarm','reset_message':'Reset message','sleep_start':'Start sleep mode','sleep_stop':'Stop sleep mode','holiday_start':'Start holiday mode','holiday_stop':'Stop holiday mode','microleak_test':'Start microleak test','learning_start':'Start learning mode'}
async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data
    async_add_entities(JudoButton(c,k,v) for k,v in LABELS.items() if k in c.catalog)
class JudoButton(JudoEntity,ButtonEntity):
    def __init__(self,c,key,name):
        super().__init__(c,key,name)
        self._attr_entity_registry_enabled_default=key=='regenerate'
    async def async_press(self): await self.coordinator.execute(self.key)
