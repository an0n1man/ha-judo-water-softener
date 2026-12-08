from homeassistant.components.sensor import SensorEntity,SensorDeviceClass,SensorStateClass
from homeassistant.const import EntityCategory
from .entity import JudoEntity

# Source command, entity key, label, unit, device class, state class
TOTAL=SensorStateClass.TOTAL_INCREASING; MEAS=SensorStateClass.MEASUREMENT
FIELDS=[
('total_water','total_water','Total water consumption','L',SensorDeviceClass.WATER,TOTAL),
('soft_water','soft_water','Soft water consumption','L',SensorDeviceClass.WATER,TOTAL),
('salt','salt_mass','Salt stock','kg',SensorDeviceClass.WEIGHT,MEAS),('salt','salt_days','Salt remaining','d',SensorDeviceClass.DURATION,MEAS),
('hardness','hardness_dh','Desired water hardness','°dH',None,MEAS),('hardness','hardness_raw','Desired hardness (raw)',None,None,None),('hardness_unit','hardness_unit','Hardness unit',None,None,None),
('salt_warning','salt_warning','Salt warning threshold','d',SensorDeviceClass.DURATION,None),('operating_time','operating_time','Operating time','h',SensorDeviceClass.DURATION,TOTAL),
('firmware','firmware','Firmware',None,None,None),('device_type','device_type','Device type',None,None,None),('serial','serial','Serial number',None,None,None),('commissioning','commissioning','Commissioning date',None,None,None),('commissioning','commissioning_raw','Commissioning date (raw)',None,None,None),('service_phone','service_phone','Service phone',None,None,None),
('max_duration','max_duration','Maximum draw duration','min',SensorDeviceClass.DURATION,None),('limit_3f','limit_3f','Maximum draw volume','L',None,None),('limit_40','limit_40','Maximum flow','L/h',None,None),
('status','water_flow','Water flow','L/h',None,MEAS),('status','flow_duration','Draw duration','min',SensorDeviceClass.DURATION,MEAS),('status','flow_volume','Current draw volume','L',None,MEAS),('status','water_temperature','Water temperature','°C',SensorDeviceClass.TEMPERATURE,MEAS),('status','scene','Active scene',None,None,None),('status','scene_options','Scene options (mask)',None,None,None),('status','leakage_mask','Leakage protection (mask)',None,None,None),('status','leakage_reason','Leakage reason (mask)',None,None,None),('status','status_mask','Leakage status (mask)',None,None,None),
('status','pump_mode','Pump mode',None,None,None),('status','dosing_concentration','Dosing concentration',None,None,None),('status','error_code','Error code',None,None,None),('status','warning_code','Warning code',None,None,None),('status','dosing_remaining_raw','Dosing remaining (raw)',None,None,None),('status','dosing_amount_raw','Dosing amount (raw)',None,None,None),
('absence_limits','absence_flow','Absence flow limit','L/h',None,None),('absence_limits','absence_volume','Absence volume limit','L',None,None),('absence_limits','absence_duration','Absence duration limit','min',None,None),('leakage_settings','holiday_type','Holiday type',None,None,None),('leakage_settings','limit_flow','Flow limit','L/h',None,None),('leakage_settings','limit_volume','Volume limit','L',None,None),('leakage_settings','limit_duration','Duration limit','min',None,None),('learning_status','learning_remaining','Learning water remaining','L',None,None),('sleep_duration','sleep_duration','Sleep duration','h',None,None),('microleak_mode','microleak_mode','Microleak mode',None,None,None),('clock','clock','Device clock',None,None,None),('dosing','dosing_type','Dosing type',None,None,None),('dosing','dosing_container','Dosing container size','L',None,None),('limits','fill_limits_raw','Fill settings (raw)',None,None,None),('limits','max_fill_cycles','Maximum filling cycles',None,None,None),('limits','max_fill_pressure','Maximum fill pressure','bar',SensorDeviceClass.PRESSURE,None),('limits','fill_pressure_hysteresis','Fill pressure hysteresis','bar',SensorDeviceClass.PRESSURE,None),('limits','max_fill_time_raw','Maximum fill time (raw)',None,None,None),('limits','max_fill_volume_raw','Maximum fill volume (raw)',None,None,None),
(None,'api_errors','API read errors',None,None,None)]

async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data
    # Model-specific fields even when a temporary read failed at startup.
    from .protocol import PRO,XL
    status_keys=({'water_flow','flow_duration','flow_volume','water_temperature','scene','scene_options','leakage_mask','leakage_reason'} if c.model in PRO|XL else {'status_mask'} if c.model==0x44 else {'pump_mode','dosing_concentration','error_code','warning_code','water_flow','dosing_remaining_raw','dosing_amount_raw'})
    async_add_entities(JudoSensor(c,f) for f in FIELDS if (f[0] is None or f[0] in c.catalog) and (f[0]!='status' or f[1] in status_keys) and (f[0]!='commissioning' or f[1]==('commissioning' if c.model in PRO|XL|{0x44,0x41} else 'commissioning_raw')))

class JudoSensor(JudoEntity,SensorEntity):
    def __init__(self,c,f):
        source,key,name,unit,dc,sc=f; super().__init__(c,key,name)
        self._attr_native_unit_of_measurement=unit; self._attr_device_class=dc; self._attr_state_class=sc
        if source in c.static or key in ('device_type','api_errors','hardness_raw'): self._attr_entity_category=EntityCategory.DIAGNOSTIC
    @property
    def native_value(self): return self.value
    @property
    def available(self): return super().available and self.value is not None
    @property
    def extra_state_attributes(self): return {'failed_commands':self.coordinator.last_errors} if self.key=='api_errors' else None
