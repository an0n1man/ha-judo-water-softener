"""UI setup and reconfiguration."""
import ipaddress
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType, SelectSelector, SelectSelectorConfig, SelectSelectorMode
from .protocol import Client, ApiError, MODELS, decode
from .compatibility import CONF_MODULE_SOFTWARE, SOFTWARE_UNKNOWN, SOFTWARE_VERSIONS

DOMAIN='judo_connectivity'
SCHEMA=vol.Schema({vol.Required('host'):str,vol.Required('username',default='admin'):str,vol.Required('password'):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))})
SOFTWARE_SELECTOR=SelectSelector(SelectSelectorConfig(options=list(SOFTWARE_VERSIONS),mode=SelectSelectorMode.DROPDOWN,translation_key='module_software'))
USER_SCHEMA=vol.Schema({**SCHEMA.schema,vol.Required(CONF_MODULE_SOFTWARE,default=SOFTWARE_UNKNOWN):SOFTWARE_SELECTOR})
OPTIONS_SCHEMA=vol.Schema({vol.Required(CONF_MODULE_SOFTWARE,default=SOFTWARE_UNKNOWN):SOFTWARE_SELECTOR})

class JudoConfigFlow(config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1
    async def _validate(self,data):
        ipaddress.ip_address(data['host'])
        client=Client(data['host'],data['username'],data['password'])
        model=await self.hass.async_add_executor_job(client.identify)
        serial=decode('serial',await self.hass.async_add_executor_job(client.request,'0600'),model)['serial']
        return f'{model:02x}-{serial}',f'JUDO {MODELS[model]}'
    async def _form(self,step_id,user_input=None):
        errors={}
        if user_input is not None:
            try:
                user_input={**user_input,'host':str(ipaddress.ip_address(user_input['host'].strip()))}
                uid,title=await self._validate(user_input)
            except ValueError: errors['base']='invalid_host'
            except ApiError as e: errors['base']='invalid_auth' if e.status in (401,403) else 'cannot_connect'
            else:
                await self.async_set_unique_id(uid)
                if step_id=='user':
                    self._abort_if_unique_id_configured()
                    software=user_input.pop(CONF_MODULE_SOFTWARE)
                    return self.async_create_entry(title=title,data=user_input,options={CONF_MODULE_SOFTWARE:software})
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(self._get_reconfigure_entry(),data_updates=user_input)
        defaults={}
        if step_id=='reconfigure': defaults={k:v for k,v in self._get_reconfigure_entry().data.items() if k!='password'}
        if user_input: defaults.update({k:v for k,v in user_input.items() if k!='password'})
        schema=USER_SCHEMA if step_id=='user' else SCHEMA
        return self.async_show_form(step_id=step_id,data_schema=self.add_suggested_values_to_schema(schema,defaults),errors=errors)
    @staticmethod
    @callback
    def async_get_options_flow(config_entry): return JudoOptionsFlow()
    async def async_step_user(self,user_input=None): return await self._form('user',user_input)
    async def async_step_reconfigure(self,user_input=None): return await self._form('reconfigure',user_input)
    async def async_step_reauth(self,entry_data): return await self.async_step_reauth_confirm()
    async def async_step_reauth_confirm(self,user_input=None):
        errors={}; entry=self._get_reauth_entry()
        if user_input is not None:
            data={**entry.data,**user_input}
            try: uid,_=await self._validate(data)
            except ApiError as e: errors['base']='invalid_auth' if e.status in (401,403) else 'cannot_connect'
            else:
                await self.async_set_unique_id(uid); self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(entry,data_updates=data)
        return self.async_show_form(step_id='reauth_confirm',data_schema=vol.Schema({vol.Required('username',default=entry.data['username']):str,vol.Required('password'):TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}),errors=errors)

class JudoOptionsFlow(config_entries.OptionsFlowWithReload):
    async def async_step_init(self,user_input=None):
        if user_input is not None:
            return self.async_create_entry(title='',data={**self.config_entry.options,**user_input})
        return self.async_show_form(step_id='init',data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA,self.config_entry.options))
