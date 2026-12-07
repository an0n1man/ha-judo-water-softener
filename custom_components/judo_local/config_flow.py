"""UI setup, reconfiguration, authentication recovery and options."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import JudoApi, normalize_host
from .const import DOMAIN, CONF_INTERVAL, CONF_VALVE_CONTROLS, DEFAULT_INTERVAL, CONF_REQUEST_DELAY, DEFAULT_REQUEST_DELAY
from .protocol import AuthenticationError, JudoError, UnsupportedDevice

class JudoConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _connection(self, step, user_input=None, entry=None):
        errors = {}
        if user_input is not None:
            try:
                host = normalize_host(user_input[CONF_HOST])
                api = JudoApi(async_get_clientsession(self.hass), host,
                              user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
                identity = await api.identify()
            except ValueError:
                errors['base'] = 'invalid_host'
            except AuthenticationError:
                errors['base'] = 'invalid_auth'
            except UnsupportedDevice:
                errors['base'] = 'unsupported_device'
            except JudoError:
                errors['base'] = 'cannot_connect'
            else:
                data = dict(user_input, **{CONF_HOST: host})
                if entry is not None:
                    if entry.unique_id != identity.unique_id:
                        errors['base'] = 'wrong_device'
                    else:
                        return self.async_update_reload_and_abort(entry, data_updates=data)
                else:
                    await self.async_set_unique_id(identity.unique_id)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title=f'JUDO {identity.profile.model}', data=data)
        defaults = entry.data if entry else {}
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, '')): str,
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, 'admin')): str,
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id=step, data_schema=schema, errors=errors)

    async def async_step_user(self, user_input=None):
        return await self._connection('user', user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._connection('reconfigure', user_input, self._get_reconfigure_entry())

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._connection('reauth_confirm', user_input, self._get_reauth_entry())

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return JudoOptionsFlow()

class JudoOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title='', data=user_input)
        options = self.config_entry.options
        return self.async_show_form(step_id='init', data_schema=vol.Schema({
            vol.Required(CONF_INTERVAL, default=options.get(CONF_INTERVAL, DEFAULT_INTERVAL)):
                vol.All(vol.Coerce(int), vol.Range(min=30, max=3600)),
            vol.Required(CONF_REQUEST_DELAY, default=options.get(CONF_REQUEST_DELAY, DEFAULT_REQUEST_DELAY)):
                vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
            vol.Required(CONF_VALVE_CONTROLS, default=options.get(CONF_VALVE_CONTROLS, False)): bool,
        }))
