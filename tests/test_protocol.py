"""Run without Home Assistant: pytest -q (uses an isolated package stub)."""
import asyncio
import importlib
import pathlib
import sys
import types

import aiohttp
from aiohttp import web
import pytest

# The transport and decoders deliberately have no Home Assistant dependency.
package = types.ModuleType('judo_test_package')
package.__path__ = [str(pathlib.Path(__file__).resolve().parents[1] / 'custom_components/judo_local')]
sys.modules[package.__name__] = package
p = importlib.import_module(package.__name__ + '.protocol')
a = importlib.import_module(package.__name__ + '.api')

@pytest.mark.parametrize('text', ['{"data":"0600"}', '[{"data":"0600"}]', '["data":"0600"]'])
def test_payload(text):
    assert p.parse_payload(text) == b'\x06\x00'

@pytest.mark.parametrize('text', ['{}', '{"data":3}', '{"data":"060"}', '{"data":"gg"}', '<html/>', '{"data":" 00"}'])
def test_invalid_payload(text):
    with pytest.raises(p.ProtocolError):
        p.parse_payload(text)

def test_error_frame():
    with pytest.raises(p.RejectedError):
        p.parse_payload('{"data":"FF0001"}')
    assert p.parse_payload('{"data":"FF00"}') == b'\xff\x00'

def test_sample_counters():
    profile = p.PROFILES[0x33]
    assert p.decode('2800', bytes.fromhex('EC221000'), profile) == {'total_water': 1057.516}
    assert p.decode('2900', bytes.fromhex('2EDC0000'), profile) == {'soft_water': 56.366}
    assert p.salt(bytes.fromhex('F6541100'), profile) == {'salt_mass': 21.75, 'salt_days': 17}
    assert p.salt(bytes.fromhex('F7A302001700'), p.PROFILES[0x69]) == {'salt_mass':173.047, 'salt_days':23}
    assert p.operating_hours(bytes.fromhex('060c7500')) == 2820.1
    assert p.firmware(bytes.fromhex('6b1502'), profile) == '2.21k'
    assert p.firmware(bytes.fromhex('0c0001'), p.PROFILES[0x58]) == '1.0.12'

def test_status():
    result = p.status(bytes.fromhex('000000003804060012001900BA010C00'), p.PROFILES[0x69])
    assert result['water_flow'] == 1080
    assert result['draw_duration'] == 6
    assert result['draw_volume'] == 18
    assert result['water_temperature'] == 25
    assert not result['leak_detected']
    result = p.status(bytes.fromhex('04400000'), p.PROFILES[0x44])
    assert result['holiday_mode'] and result['valve_state'] == 'open'
    assert not result['leak_detected']
    result = p.status(bytes.fromhex('00000710000000000000190000000000'), p.PROFILES[0x4b])
    assert not result['leak_detected'] # manual closure is not a detected leak

def test_write_commands_and_profiles():
    zewa = p.PROFILES[0x44]
    assert '5100' not in p.read_commands(zewa)
    assert '5700' not in p.read_commands(zewa)
    assert p.button_commands(zewa, False) == {}
    assert p.button_commands(zewa, True)['close_water'] == '5100'
    assert p.button_commands(p.PROFILES[0x33], False) == {'start_regeneration':'350000'}
    assert p.button_commands(p.PROFILES[0x34], True) == {}
    assert p.setting_command(p.PROFILES[0x33], 'salt_mass', 18.5) == '56004448'
    assert p.setting_command(p.PROFILES[0x33], 'target_hardness', 7) == '300007'
    with pytest.raises(p.ProtocolError):
        p.setting_command(p.PROFILES[0x69], 'salt_mass', 18.5)

@pytest.mark.parametrize('value', ['http://a/b', 'https://a', 'http://u:p@a', 'http://a?x=1', ''])
def test_bad_hosts(value):
    with pytest.raises(ValueError):
        a.normalize_host(value)


def test_mock_http():
    async def run():
        seen = []
        state = {'code':'33', 'serial':'64d90100', 'write_status':200, 'busy':False, 'auth':True, 'disconnect':False}
        async def handler(request):
            cmd = request.match_info['cmd']
            seen.append(cmd)
            if not state['auth'] or request.headers.get('Authorization') != aiohttp.BasicAuth('admin','test').encode():
                return web.Response(status=401)
            if cmd == 'FF00': return web.json_response({'data':state['code']})
            if cmd == '0600': return web.json_response({'data':state['serial']})
            if cmd == '2800':
                if state['busy']:
                    state['busy'] = False
                    return web.Response(status=429, headers={'Retry-After':'2'})
                return web.json_response({'data':'EC221000'})
            if cmd == '5600': return web.Response(status=429, headers={'Retry-After':'2'})
            if cmd == '350000':
                if state['disconnect']:
                    request.transport.close()
                    return web.Response()
                return web.json_response({'data':''}, status=state['write_status'])
            return web.Response(status=400)
        app = web.Application()
        app.router.add_get('/api/rest/{cmd}', handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            async with aiohttp.ClientSession() as session:
                api = a.JudoApi(session, f'127.0.0.1:{port}', 'admin','test', request_delay=0)
                identity = await api.identify()
                assert identity == p.Identity(0x33,121188)
                state['busy'] = True
                result = await api.read_batch(identity, ['2800','5100'])
                assert result['2800'] == bytes.fromhex('EC221000')
                assert isinstance(result['5100'], p.RejectedError)
                assert seen.count('2800') == 2
                result = await api.read_batch(identity, ['5600','2800'])
                assert isinstance(result['5600'], p.ConnectionError)
                assert result['2800'] == bytes.fromhex('EC221000')
                assert seen.count('5600') == 2
                await api.write(identity, '350000')
                assert seen.count('350000') == 1
                state['write_status'] = 429
                with pytest.raises(p.ConnectionError):
                    await api.write(identity,'350000')
                assert seen.count('350000') == 2
                state['disconnect'] = True
                with pytest.raises(p.ConnectionError):
                    await api.write(identity,'350000')
                assert seen.count('350000') == 3
                state['disconnect'] = False
                state['serial'] = '65d90100'
                with pytest.raises(p.IdentityError):
                    await api.write(identity,'350000')
                assert seen.count('350000') == 3
                state['code'] = '44'
                zewa = await api.identify()
                before = len(seen)
                with pytest.raises(p.ProtocolError):
                    await api.read_batch(zewa,['5100'])
                assert len(seen) == before
                state['auth'] = False
                with pytest.raises(p.AuthenticationError):
                    await api.identify()
        finally:
            await runner.cleanup()
    asyncio.run(run())


def test_safe_plus_hardware_samples():
    profile = p.PROFILES[0x33]
    assert p.decode('2800', bytes.fromhex('93560700'), profile) == {'total_water':480.915}
    assert p.decode('2900', bytes.fromhex('e9020500'), profile) == {'soft_water':328.425}
    assert p.decode('2500', bytes.fromhex('30046205'), profile) == {'operating_hours':33076.8}
    assert p.decode('0E00', bytes.fromhex('63f388ee'), profile) == {'commissioning_date_raw':'63F388EE'}
    assert p.firmware(bytes.fromhex('6a1402'), profile) == '2.20j'

def test_optional_cooldowns():
    cap = importlib.import_module(package.__name__ + '.capabilities').Capabilities()
    cap.record('5100', p.UnsupportedCommandError('HTTP 400'))
    cap.record('5600', p.ConnectionError('busy'))
    cap.record('2800', p.ConnectionError('busy'))
    assert not cap.due('5100') and not cap.due('5600') and cap.due('2800')
    assert 86399 <= cap.diagnostics()['5100']['retry_in_seconds'] <= 86400
    assert 3599 <= cap.diagnostics()['5600']['retry_in_seconds'] <= 3600
    cap.record('5100')
    assert cap.due('5100') and cap.diagnostics()['5100']['status'] == 'supported'
