from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo
from .protocol import MODELS

class JudoEntity(CoordinatorEntity):
    _attr_has_entity_name=True
    def __init__(self,coordinator,key,name):
        super().__init__(coordinator)
        self.key=key; self._attr_name=name
        self._attr_unique_id=f'{coordinator.model:02x}-{coordinator.serial}-{key}'
        self._attr_device_info=DeviceInfo(identifiers={('judo_connectivity',f'{coordinator.model:02x}-{coordinator.serial}')},manufacturer='JUDO',model=MODELS[coordinator.model],name='JUDO '+MODELS[coordinator.model],serial_number=coordinator.serial,sw_version=coordinator.data.get('firmware'),configuration_url='http://'+(f'[{coordinator.client.host}]' if ':' in coordinator.client.host else coordinator.client.host))
    @property
    def value(self): return self.coordinator.data.get(self.key)
