"""Common JUDO entity metadata."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

class JudoEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key):
        super().__init__(coordinator)
        self.key = key
        identity = coordinator.identity
        self._attr_unique_id = f'{identity.unique_id}_{key}'
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identity.unique_id)},
            name=f'JUDO {identity.profile.model}', manufacturer='JUDO',
            model=identity.profile.model, serial_number=str(identity.serial),
            sw_version=coordinator.firmware,
            configuration_url=coordinator.api.base_url,
        )

class JudoValueEntity(JudoEntity):
    @property
    def available(self):
        return super().available and self.key in (self.coordinator.data or {})
