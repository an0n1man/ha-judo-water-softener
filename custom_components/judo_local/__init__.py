"""JUDO Local integration."""
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import JudoApi
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, PLATFORMS, CONF_REQUEST_DELAY, DEFAULT_REQUEST_DELAY
from .coordinator import JudoCoordinator
from .protocol import AuthenticationError, JudoError, IdentityError

async def async_setup_entry(hass, entry):
    api = JudoApi(async_get_clientsession(hass), entry.data[CONF_HOST],
                  entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                  entry.options.get(CONF_REQUEST_DELAY, DEFAULT_REQUEST_DELAY))
    try:
        identity = await api.identify()
        if identity.unique_id != entry.unique_id:
            raise IdentityError('Configured IP now belongs to a different JUDO appliance')
    except AuthenticationError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except JudoError as err:
        raise ConfigEntryNotReady(str(err)) from err
    coordinator = JudoCoordinator(hass, entry, api, identity,
                                  entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True

async def _async_reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
