"""Serialized polling and explicit command execution."""
from datetime import timedelta
import logging
import asyncio
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from .protocol import ApiError, commands, decode, MODELS
from .compatibility import CONF_MODULE_SOFTWARE, SOFTWARE_UNKNOWN, compatible_commands

LOGGER=logging.getLogger(__name__)

class JudoCoordinator(DataUpdateCoordinator):
    def __init__(self,hass,entry,client,model,serial):
        super().__init__(hass,LOGGER,name='JUDO '+serial,config_entry=entry,update_interval=timedelta(seconds=180))
        self.client=client; self.model=model; self.serial=serial
        self.catalog=compatible_commands(commands(model),model,entry.options.get(CONF_MODULE_SOFTWARE,SOFTWARE_UNKNOWN))
        self.operation_lock=asyncio.Lock(); self.metadata={}; self.last_errors={}
        self.poll_names=[n for n,c in self.catalog.items() if not c.write and not c.period and c.lengths==(0,)]
        self.static={'serial','firmware','commissioning','service_phone'}
    async def _read(self,name):
        cmd=self.catalog[name]
        b=await self.hass.async_add_executor_job(self.client.request,cmd.path(model=self.model))
        return decode(name,b,self.model)
    async def _async_update_data(self):
        async with self.operation_lock:
            try:
                identity=await self._read('device_type')
                if identity['device_type']!=f'0x{self.model:02X}': raise UpdateFailed('Device type changed')
            except ApiError as e:
                if e.status in (401,403): raise ConfigEntryAuthFailed(str(e)) from e
                raise UpdateFailed(str(e)) from e
            data={**self.metadata,**identity}; errors={}; success=0
            for name in self.poll_names:
                if name=='device_type' or (name in self.static and name in self.metadata.get('_read_static',[])): continue
                try:
                    values=await self._read(name)
                    data.update(values); success+=1
                    if name in self.static:
                        self.metadata.update(values); self.metadata.setdefault('_read_static',[]).append(name)
                except (ApiError,ValueError,OverflowError) as e:
                    if isinstance(e,ApiError) and e.status in (401,403): raise ConfigEntryAuthFailed(str(e)) from e
                    errors[name]=str(e)
            self.last_errors=errors
            if not success: raise UpdateFailed('No operational read succeeded: '+str(errors))
            data['api_errors']=len(errors)
            if data.get('hardness_unit')=='°dH' and 'hardness_raw' in data: data['hardness_dh']=data['hardness_raw']
            return data
    async def execute(self,name,payload=None):
        cmd=self.catalog.get(name)
        if not cmd or not cmd.write: raise HomeAssistantError('Unsupported write command')
        async with self.operation_lock:
            try:
                model=await self.hass.async_add_executor_job(self.client.identify)
                if model!=self.model: raise ApiError('Device type changed')
                serial=await self._read('serial')
                if serial['serial']!=self.serial: raise ApiError('Device serial changed')
                await self.hass.async_add_executor_job(self.client.request,cmd.path(payload,model=self.model),True)
            except (ApiError,ValueError) as e:
                raise HomeAssistantError(f'JUDO command {name} failed: {e}; verify physical state before retrying') from e
        # Never optimistically claim a physical state or retry a mutation.
        await self.async_request_refresh()
