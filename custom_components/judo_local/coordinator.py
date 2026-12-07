"""One polling coordinator per JUDO device."""
from datetime import timedelta
import logging

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .capabilities import Capabilities, OPTIONAL
from .protocol import (AuthenticationError, JudoError, ProtocolError, decode,
                       firmware, read_commands)

_LOGGER = logging.getLogger(__name__)

class JudoCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api, identity, interval):
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=interval), always_update=False)
        self.api = api
        self.identity = identity
        self.profile = identity.profile
        self.firmware = None
        self.capabilities = Capabilities()
        self._first_poll = True

    async def _async_update_data(self):
        commands = read_commands(self.profile)
        # Establish the verified SAFE+ core before testing slow optional commands.
        if self._first_poll and self.profile.family == "safe":
            commands = tuple(c for c in commands if c not in {"5100", "5600", "5700"})
        commands = tuple(c for c in commands if self.capabilities.due(c))
        if self.firmware is None:
            commands += ('0100',)
        try:
            responses = await self.api.read_batch(self.identity, commands)
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except JudoError as err:
            raise UpdateFailed(str(err)) from err
        data = {}
        for command, raw in responses.items():
            if isinstance(raw, JudoError):
                self.capabilities.record(command, raw)
                _LOGGER.debug('Read %s not available: %s', command, raw)
                continue
            try:
                if command == '0100':
                    self.firmware = firmware(raw, self.profile)
                else:
                    data.update(decode(command, raw, self.profile))
                self.capabilities.record(command)
            except ProtocolError as err:
                self.capabilities.record(command, err)
                _LOGGER.debug('Invalid response to %s: %s', command, err)
        self._first_poll = False
        if not data:
            raise UpdateFailed('No supported status command returned usable data')
        if data.get('hardness_unit') == '°dH' and 'hardness_raw' in data:
            data['target_hardness'] = data['hardness_raw']
        if 'salt_days' in data and 'salt_warning_days' in data:
            data['salt_low'] = data['salt_days'] <= data['salt_warning_days']
        return data

    async def async_command(self, command):
        try:
            await self.api.write(self.identity, command)
        except JudoError as err:
            raise HomeAssistantError(f'JUDO command failed: {err}. Check the device before retrying.') from err
        await self.async_request_refresh()
