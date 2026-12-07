"""JUDO sensor entities."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory
from .entity import JudoValueEntity
from .protocol import SOFTENERS

M = SensorStateClass.MEASUREMENT
T = SensorStateClass.TOTAL_INCREASING
W = SensorDeviceClass.WATER
# key: (unit, device class, state class, icon, diagnostic)
SPECS = {
    'commissioning_date_raw': (None, None, None, 'mdi:calendar-question', True),
    'total_water': ('m³', W, T, 'mdi:water', False),
    'soft_water': ('m³', W, T, 'mdi:water-check', False),
    'salt_mass': ('kg', SensorDeviceClass.WEIGHT, M, 'mdi:shaker-outline', False),
    'salt_days': ('d', SensorDeviceClass.DURATION, M, 'mdi:calendar-clock', False),
    'salt_warning_days': ('d', SensorDeviceClass.DURATION, None, 'mdi:calendar-alert', True),
    'target_hardness': ('°dH', None, None, 'mdi:water-opacity', False),
    'hardness_raw': (None, None, None, 'mdi:code-tags', True),
    'hardness_unit': (None, None, None, 'mdi:ruler', True),
    'operating_hours': ('h', SensorDeviceClass.DURATION, T, 'mdi:timer-outline', True),
    'water_flow': ('L/h', SensorDeviceClass.VOLUME_FLOW_RATE, M, 'mdi:waves-arrow-right', False),
    'draw_volume': ('L', SensorDeviceClass.VOLUME, M, 'mdi:water', False),
    'draw_duration': ('min', SensorDeviceClass.DURATION, M, 'mdi:timer', False),
    'water_temperature': ('°C', SensorDeviceClass.TEMPERATURE, M, 'mdi:thermometer-water', False),
    'active_scene': (None, None, None, 'mdi:palette', False),
    'protection_flags': (None, None, None, 'mdi:shield', True),
    'leakage_reason': (None, None, None, 'mdi:alert-circle-outline', False),
    'status_flags': (None, None, None, 'mdi:code-tags', True),
    'valve_state': (None, None, None, 'mdi:valve', False),
    'sleep_duration': ('h', SensorDeviceClass.DURATION, None, 'mdi:sleep', True),
    'microleak_mode': (None, None, None, 'mdi:water-alert', True),
    'absence_flow_limit': ('L/h', SensorDeviceClass.VOLUME_FLOW_RATE, None, 'mdi:gauge', True),
    'absence_volume_limit': ('L', SensorDeviceClass.VOLUME, None, 'mdi:water', True),
    'absence_duration_limit': ('min', SensorDeviceClass.DURATION, None, 'mdi:timer', True),
}

def sensor_keys(profile):
    family = profile.family
    if family in SOFTENERS:
        keys = ['total_water', 'soft_water', 'salt_mass', 'salt_days', 'salt_warning_days',
                'target_hardness', 'hardness_raw', 'hardness_unit', 'operating_hours']
        if family == 'safe':
            keys += ['commissioning_date_raw']
        if family in {'pro', 'xl'}:
            keys += ['water_flow', 'draw_volume', 'draw_duration', 'water_temperature',
                     'protection_flags', 'leakage_reason']
        if family == 'pro':
            keys += ['active_scene']
        return keys
    if family == 'softwell':
        return ['soft_water', 'operating_hours']
    return ['total_water', 'status_flags', 'valve_state', 'sleep_duration', 'microleak_mode',
            'absence_flow_limit', 'absence_volume_limit', 'absence_duration_limit']

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(JudoSensor(coordinator, key) for key in sensor_keys(coordinator.profile))

class JudoSensor(JudoValueEntity, SensorEntity):
    def __init__(self, coordinator, key):
        super().__init__(coordinator, key)
        (self._attr_native_unit_of_measurement, self._attr_device_class, self._attr_state_class,
         self._attr_icon, diagnostic) = SPECS[key]
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)
