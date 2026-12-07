"""JUDO local REST command profiles and wire decoders (no HA dependency)."""
from dataclasses import dataclass
import json
import math
import re

class JudoError(Exception):
    """Base protocol error."""

class ProtocolError(JudoError):
    pass

class AuthenticationError(JudoError):
    pass

class ConnectionError(JudoError):
    pass

class RejectedError(JudoError):
    pass

class UnsupportedCommandError(RejectedError):
    """HTTP 400: command not accepted by this firmware."""

class UnsupportedDevice(JudoError):
    pass

class IdentityError(JudoError):
    pass

@dataclass(frozen=True)
class Profile:
    model: str
    family: str
    valve: bool = False

PROFILES = {}
for codes, model, family, valve in (
    ((0x32, 0x53), 'i-soft', 'classic', False),
    ((0x43, 0x54), 'i-soft K', 'classic', False),
    ((0x33, 0x57), 'i-soft SAFE+', 'safe', True),
    ((0x42, 0x67), 'i-soft K SAFE+', 'safe', True),
    ((0x58,), 'i-soft PRO', 'pro', False),
    ((0x4B,), 'i-soft PRO (leakage protection)', 'pro', True),
    ((0x4C,), 'i-soft PRO L', 'pro', True),
    ((0x6E,), 'i-soft PRO XL 70', 'xl', True),
    ((0x69,), 'i-soft PRO XL 140', 'xl', True),
    ((0x34, 0x59), 'SOFTwell P', 'softwell', False),
    ((0x35, 0x63), 'SOFTwell S', 'softwell', False),
    ((0x36, 0x5A), 'SOFTwell K', 'softwell', False),
    ((0x47, 0x62), 'SOFTwell KP', 'softwell', False),
    ((0x48, 0x64), 'SOFTwell KS', 'softwell', False),
    ((0x44,), 'ZEWA i-SAFE / FILT / PROM-i-SAFE', 'zewa', True),
):
    for code in codes:
        PROFILES[code] = Profile(model, family, valve)

SOFTENERS = {'classic', 'safe', 'pro', 'xl'}
UNITS = {0: '°dH', 1: '°eH', 2: '°fH', 3: 'gpg', 4: 'ppm', 5: 'mmol', 6: 'mval'}
SCENES = ('everyday', 'body_care', 'garden', 'holiday', 'laundry', 'pressure_washing',
          'pool', 'heating', 'custom_1', 'custom_2', 'custom_3')

@dataclass(frozen=True)
class Identity:
    code: int
    serial: int

    @property
    def profile(self):
        return PROFILES[self.code]

    @property
    def unique_id(self):
        return f'{self.code:02x}_{self.serial}'


def parse_payload(text: str) -> bytes:
    """Accept JSON object, singleton object list, and manual's bracket typo only."""
    try:
        obj = json.loads(text)
    except ValueError:
        match = re.fullmatch(r'\s*\[\s*"data"\s*:\s*"([0-9a-fA-F]*)"\s*\]\s*', text)
        if not match:
            raise ProtocolError('Invalid JSON response') from None
        obj = {'data': match[1]}
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0]
    if not isinstance(obj, dict) or not isinstance(obj.get('data'), str):
        raise ProtocolError('Missing hexadecimal data')
    value = obj['data']
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2})*', value):
        raise ProtocolError('Invalid hexadecimal data')
    raw = bytes.fromhex(value)
    # Only the documented three-byte FF00xx error frame, not a legitimate FF low byte.
    if len(raw) == 3 and raw[0:2] == b'\xff\x00' and raw[2] <= 5:
        raise RejectedError(f'Device communication error {raw[2]}')
    return raw


def exact(raw: bytes, size: int) -> bytes:
    if len(raw) != size:
        raise ProtocolError(f'Expected {size} bytes, received {len(raw)}')
    return raw


def le(raw: bytes) -> int:
    return int.from_bytes(raw, 'little')


def firmware(raw: bytes, profile: Profile) -> str:
    a, b, c = exact(raw, 3)
    if profile.family not in {'pro', 'xl'} and 97 <= a <= 122:
        return f'{c}.{b:02d}{chr(a)}'
    return f'{c}.{b}.{a}'


def operating_hours(raw: bytes) -> float:
    exact(raw, 4)
    if raw[0] > 59 or raw[1] > 23:
        raise ProtocolError('Invalid operating time')
    return round(le(raw[2:]) * 24 + raw[1] + raw[0] / 60, 3)


def salt(raw: bytes, profile: Profile) -> dict:
    n = 4 if profile.family == 'xl' else 2
    exact(raw, n + 2)
    return {'salt_mass': le(raw[:n]) / 1000, 'salt_days': le(raw[n:])}


def status(raw: bytes, profile: Profile) -> dict:
    if profile.family == 'zewa':
        flags = le(exact(raw, 4))
        bit = lambda n: bool(flags & (1 << n))
        valve = ('opening' if bit(12) else 'closing' if bit(13) else
                 'open' if bit(14) and not bit(15) else
                 'closed' if bit(15) and not bit(14) else 'unknown')
        return {'status_flags': f'0x{flags:08X}', 'valve_state': valve,
                'leak_detected': bit(6) or bit(8) or bit(9),
                'water_limit_alarm': any(bit(n) for n in (3, 4, 5)),
                'holiday_mode': bit(2), 'sleep_mode': bit(7), 'learning_mode': bit(24)}
    # The PRO table states 16 bytes, but one printed sample has only 15.
    # Only the first 12 bytes have documented meanings. Accept 12..16.
    if not 12 <= len(raw) <= 16:
        raise ProtocolError('Invalid PRO status size')
    reason = raw[3]
    result = {'protection_enabled': bool(raw[2]), 'protection_flags': f'0x{raw[2]:02X}',
              'leakage_reason': f'0x{reason:02X}',
              'leak_detected': bool(reason & (0x08 | 0x20 | 0x40 | 0x80)),
              'water_limit_alarm': bool(reason & 0x07),
              'water_flow': le(raw[4:6]), 'draw_duration': le(raw[6:8]),
              'draw_volume': le(raw[8:10]),
              'water_temperature': int.from_bytes(raw[10:12], 'little', signed=True)}
    if profile.family == 'pro':
        result['active_scene'] = SCENES[raw[0]] if raw[0] < len(SCENES) else 'unknown'
    return result


def read_commands(profile: Profile) -> tuple[str, ...]:
    family = profile.family
    if family in SOFTENERS:
        return ('2800', '2900', '2500', '2300') + (
            ('0E00',) if family == 'safe' else ()) + (
            ('6900',) if family in {'pro', 'xl'} else ()) + ('5100', '5600', '5700')
    if family == 'softwell':
        return ('2900', '2500')
    if family == 'zewa':
        # 5100 CLOSES the ZEWA valve. Never poll it (or 5700, 5600, etc.).
        return ('2800', '6900', '6600', '6500', '5E00')
    raise UnsupportedDevice('Unsupported profile')


def decode(command: str, raw: bytes, profile: Profile) -> dict:
    if command not in read_commands(profile):
        raise ProtocolError('Command is not a permitted read for this device')
    if command == '0E00':
        return {'commissioning_date_raw': exact(raw, 4).hex().upper()}
    if command == '2300':
        return {'hardness_unit': UNITS.get(exact(raw, 1)[0], 'unknown')}
    if command == '5100':
        return {'hardness_raw': le(exact(raw, 2))}
    if command == '5600':
        return salt(raw, profile)
    if command == '5700':
        return {'salt_warning_days': exact(raw, 1)[0]}
    if command in {'2800', '2900'}:
        return {('total_water' if command == '2800' else 'soft_water'): le(exact(raw, 4)) / 1000}
    if command == '2500':
        return {'operating_hours': operating_hours(raw)}
    if command == '6900':
        return status(raw, profile)
    if command == '6600':
        return {'sleep_duration': exact(raw, 1)[0]}
    if command == '6500':
        return {'microleak_mode': {0:'off', 1:'notify', 2:'notify_and_close'}.get(exact(raw, 1)[0], 'unknown')}
    if command == '5E00':
        exact(raw, 6)
        return {'absence_flow_limit': le(raw[:2]), 'absence_volume_limit': le(raw[2:4]),
                'absence_duration_limit': le(raw[4:])}
    raise ProtocolError('Unknown read command')


def button_commands(profile: Profile, valve_controls: bool) -> dict[str, str]:
    commands = {}
    if profile.family in SOFTENERS:
        commands['start_regeneration'] = '350000'
    if profile.valve and valve_controls:
        commands.update(close_water='5100' if profile.family == 'zewa' else '3C00',
                        open_water='5200' if profile.family == 'zewa' else '3D00')
    if profile.family == 'zewa' and valve_controls:
        commands['microleak_test'] = '5C00'
    return commands


def setting_command(profile: Profile, key: str, value: float) -> str:
    if profile.family not in SOFTENERS:
        raise ProtocolError('Settings not supported')
    if not math.isfinite(value):
        raise ProtocolError('Setting must be finite')
    if key == 'target_hardness' and value == int(value) and 0 <= value <= 20:
        return f'3000{int(value):02X}'
    if key == 'salt_warning_days' and value == int(value) and 0 <= value <= 255:
        return f'5700{int(value):02X}'
    if key == 'salt_mass' and profile.family != 'xl' and 0 <= value <= 65.535:
        return '5600' + round(value * 1000).to_bytes(2, 'little').hex().upper()
    raise ProtocolError('Invalid setting or value')
