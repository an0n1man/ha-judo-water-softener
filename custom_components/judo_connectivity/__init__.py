"""Local JUDO integration."""
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryNotReady, ConfigEntryAuthFailed
from .protocol import Client, ApiError, decode
from .coordinator import JudoCoordinator

PLATFORMS=[Platform.SENSOR,Platform.BINARY_SENSOR,Platform.BUTTON,Platform.NUMBER]

async def async_setup_entry(hass, entry):
    client=Client(entry.data['host'],entry.data['username'],entry.data['password'])
    try:
        model=await hass.async_add_executor_job(client.identify)
        serial=decode('serial',await hass.async_add_executor_job(client.request,'0600'),model)['serial']
    except ApiError as e:
        if e.status in (401,403): raise ConfigEntryAuthFailed(str(e)) from e
        raise ConfigEntryNotReady(str(e)) from e
    if entry.unique_id != f'{model:02x}-{serial}':
        raise ConfigEntryNotReady('Device identity changed; reconfigure or add the replacement as a new device')
    coordinator=JudoCoordinator(hass,entry,client,model,serial)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data=coordinator
    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    return True

async def async_unload_entry(hass,entry):
    return await hass.config_entries.async_unload_platforms(entry,PLATFORMS)
