from homeassistant.components.binary_sensor import BinarySensorEntity,BinarySensorDeviceClass
from .entity import JudoEntity

async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data; fields=[]
    if c.model==0x44: fields=[('valve_open','Valve open',None),('valve_closed','Valve closed',None),('holiday_active','Holiday mode',None),('sleep_active','Sleep mode',None),('leak_detected','Leak detected',BinarySensorDeviceClass.MOISTURE),('learning_active','Learning mode',None)]
    async_add_entities(JudoBinary(c,*f) for f in fields)
class JudoBinary(JudoEntity,BinarySensorEntity):
    def __init__(self,c,key,name,dc): super().__init__(c,key,name); self._attr_device_class=dc
    @property
    def is_on(self): return self.value
    @property
    def available(self): return super().available and self.value is not None
