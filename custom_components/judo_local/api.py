"""Async HTTP transport with serialization and no automatic write retries."""
import asyncio
import re
from urllib.parse import urlsplit

import aiohttp

from .protocol import (AuthenticationError, ConnectionError, Identity, IdentityError,
                       PROFILES, ProtocolError, RejectedError, UnsupportedCommandError, UnsupportedDevice,
                       exact, le, parse_payload, read_commands)


def normalize_host(host: str) -> str:
    host = host.strip()
    url = urlsplit(host if '://' in host else 'http://' + host)
    if (url.scheme != 'http' or not url.hostname or url.username is not None or
            url.password is not None or url.path not in ('', '/') or url.query or url.fragment
            or any(c.isspace() for c in url.netloc)):
        raise ValueError('Use an HTTP host or IP address, optionally with port')
    _ = url.port  # Validate range.
    return f'http://{url.netloc}'


class JudoApi:
    def __init__(self, session, host: str, username: str, password: str, request_delay: float = 5):
        self.session = session
        self.base_url = normalize_host(host)
        self.auth = aiohttp.BasicAuth(username, password)
        self.lock = asyncio.Lock()
        self.request_delay = request_delay
        self._last_request = None

    async def _request(self, command: str, *, write=False, session=None) -> bytes:
        if not re.fullmatch(r'(?:[0-9A-F]{2}){2,}', command):
            raise ProtocolError('Invalid command')
        for attempt in range(2 if not write else 1):
            now = asyncio.get_running_loop().time()
            if self._last_request is not None:
                await asyncio.sleep(max(0, self.request_delay - (now - self._last_request)))
            self._last_request = asyncio.get_running_loop().time()
            try:
                async with (session or self.session).get(
                    f'{self.base_url}/api/rest/{command}', auth=self.auth,
                    headers={'Accept': 'application/json, text/javascript', 'Cache-Control': 'no-cache'},
                    allow_redirects=False, timeout=aiohttp.ClientTimeout(total=8),
                ) as response:
                    if response.status in (401, 403):
                        raise AuthenticationError('Invalid local credentials')
                    if response.status == 429:
                        if write or attempt == 1:
                            raise ConnectionError('Device busy; retry manually later')
                        try:
                            delay = max(2, float(response.headers.get('Retry-After', '2')))
                        except ValueError:
                            delay = 2
                    elif response.status == 400:
                        raise UnsupportedCommandError("HTTP 400: command rejected")
                    elif response.status in (500, 501):
                        raise RejectedError(f'Device rejected command ({response.status})')
                    elif response.status != 200:
                        raise ConnectionError(f'Unexpected HTTP status {response.status}')
                    else:
                        text = await response.text(errors='replace')
                        if write and not text.strip():
                            return b''  # HTTP 200 without body; acceptance only.
                        return parse_payload(text)
                # Retry-After applies to the next request, including any configured pacing.
                await asyncio.sleep(max(delay, self.request_delay))
            except (aiohttp.ClientError, TimeoutError) as exc:
                raise ConnectionError(f'HTTP request failed ({type(exc).__name__})') from None
        raise ConnectionError('Device busy')

    async def _identity(self) -> Identity:
        code = exact(await self._request('FF00'), 1)[0]
        if code not in PROFILES:
            raise UnsupportedDevice(f'Unsupported JUDO device type 0x{code:02X}')
        serial = le(exact(await self._request('0600'), 4))
        if not serial:
            raise ProtocolError('Device returned an empty serial number')
        return Identity(code, serial)

    async def identify(self) -> Identity:
        async with self.lock:
            return await self._identity()

    async def _verify(self, identity):
        if await self._identity() != identity:
            raise IdentityError('JUDO identity changed; refusing commands')

    async def read_batch(self, identity, commands):
        """Verify identity, then run only documented read commands in sequence."""
        allowed = set(read_commands(identity.profile)) | {'0100'}
        if any(command not in allowed for command in commands):
            raise ProtocolError('Unsafe read command blocked')
        async with self.lock:
            await self._verify(identity)
            result = {}
            for command in commands:
                try:
                    result[command] = await self._request(command)
                except (RejectedError, ProtocolError, ConnectionError) as exc:
                    result[command] = exc
            return result

    async def write(self, identity, command):
        """Send a profile-validated command once, after verifying target identity."""
        from .protocol import button_commands
        profile = identity.profile
        allowed = set(button_commands(profile, True).values())
        # No arbitrary raw write endpoint. Enforce exact opcode and payload bounds.
        if profile.family in {'classic', 'safe', 'pro', 'xl'}:
            if re.fullmatch(r'3000[0-9A-F]{2}', command) and int(command[4:], 16) <= 20:
                allowed.add(command)
            if re.fullmatch(r'5700[0-9A-F]{2}', command):
                allowed.add(command)
            if profile.family != 'xl' and re.fullmatch(r'5600[0-9A-F]{4}', command):
                allowed.add(command)
        if command not in allowed:
            raise ProtocolError('Unsafe write command blocked')
        async with self.lock:
            await self._verify(identity)
            # GET is normally idempotent to aiohttp, but not to JUDO. Do not
            # reuse HA's shared session or allow aiohttp's implicit retry.
            async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True)) as session:
                if hasattr(session, '_retry_connection'):
                    session._retry_connection = False
                return await self._request(command, write=True, session=session)
