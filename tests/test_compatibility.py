import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


INTEGRATION = Path(__file__).parents[1] / 'custom_components' / 'judo_connectivity'
PACKAGE = '_judo_compatibility_tests'
EXCLUDED = {
    'hardness', 'salt', 'salt_warning', 'service_phone',
    'water_day', 'water_week', 'water_month', 'water_year',
    'set_hardness', 'set_salt_warning',
}


def homeassistant_stubs():
    modules = {}
    for name in (
        'homeassistant', 'homeassistant.const', 'homeassistant.exceptions',
        'homeassistant.helpers', 'homeassistant.helpers.update_coordinator',
        'homeassistant.helpers.device_registry', 'homeassistant.helpers.entity_registry',
        'homeassistant.components', 'homeassistant.components.sensor',
        'homeassistant.components.number',
    ):
        module = ModuleType(name)
        module.__path__ = []
        modules[name] = module
        if '.' in name:
            parent, child = name.rsplit('.', 1)
            setattr(modules[parent], child, module)

    class HomeAssistantError(Exception):
        pass

    class ConfigEntryAuthFailed(HomeAssistantError):
        pass

    class ConfigEntryNotReady(HomeAssistantError):
        pass

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __init__(self, hass, logger, **kwargs):
            self.hass = hass
            self.data = {}
            self.refreshes = 0

        async def async_config_entry_first_refresh(self):
            self.data = await self._async_update_data()

        async def async_request_refresh(self):
            self.refreshes += 1

    class CoordinatorEntity:
        def __init__(self, coordinator):
            self.coordinator = coordinator

        @property
        def available(self):
            return True

    exceptions = modules['homeassistant.exceptions']
    exceptions.HomeAssistantError = HomeAssistantError
    exceptions.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    exceptions.ConfigEntryNotReady = ConfigEntryNotReady
    coordinator = modules['homeassistant.helpers.update_coordinator']
    coordinator.DataUpdateCoordinator = DataUpdateCoordinator
    coordinator.CoordinatorEntity = CoordinatorEntity
    coordinator.UpdateFailed = UpdateFailed
    modules['homeassistant.helpers.device_registry'].DeviceInfo = dict
    modules['homeassistant.helpers.entity_registry'].async_get = lambda hass: hass.registry
    constants = modules['homeassistant.const']
    constants.Platform = SimpleNamespace(SENSOR='sensor', BINARY_SENSOR='binary_sensor', BUTTON='button', NUMBER='number')
    constants.EntityCategory = SimpleNamespace(DIAGNOSTIC='diagnostic', CONFIG='config')
    sensor = modules['homeassistant.components.sensor']
    sensor.SensorEntity = type('SensorEntity', (), {})
    sensor.SensorDeviceClass = SimpleNamespace(WATER='water', WEIGHT='weight', DURATION='duration', TEMPERATURE='temperature', PRESSURE='pressure')
    sensor.SensorStateClass = SimpleNamespace(TOTAL_INCREASING='total', MEASUREMENT='measurement')
    number = modules['homeassistant.components.number']
    number.NumberEntity = type('NumberEntity', (), {})
    number.NumberMode = SimpleNamespace(BOX='box')
    return modules


class FakeHass:
    def __init__(self, registry=None):
        self.registry = registry
        self.config_entries = SimpleNamespace(async_forward_entry_setups=self.forward)
        self.forwarded = []

    async def async_add_executor_job(self, func, *args):
        return func(*args)

    async def forward(self, entry, platforms):
        self.forwarded.append((entry, platforms))


class FakeClient:
    host = '127.0.0.1'

    def __init__(self):
        self.responses = {
            'FF00': bytes.fromhex('33'),
            '0600': bytes.fromhex('69e30300'),
            '0100': bytes.fromhex('6a1402'),
            '0E00': bytes.fromhex('01020304'),
            '2500': bytes.fromhex('00000000'),
            '2900': bytes.fromhex('01000000'),
            '2800': bytes.fromhex('02000000'),
            '2300': bytes.fromhex('00'),
            '5100': bytes.fromhex('0800'),
            '5600': bytes.fromhex('f6541100'),
            '5700': bytes.fromhex('07'),
            '5800': b'1234567890123456',
        }
        self.request = Mock(side_effect=self.respond)
        self.identify = Mock(return_value=0x33)

    def respond(self, path, write=False):
        if write:
            return b''
        response = self.responses[path]
        if isinstance(response, Exception):
            raise response
        return response


class FakeRegistry:
    def __init__(self):
        self.entities = {}
        self.removed = []

    def add(self, domain, unique_id, entry_id):
        entity_id = f'{domain}.{unique_id.replace("-", "_")}'
        self.entities[(domain, 'judo_connectivity', unique_id)] = SimpleNamespace(
            entity_id=entity_id, config_entry_id=entry_id
        )
        return entity_id

    def async_get_entity_id(self, domain, platform, unique_id):
        entity = self.entities.get((domain, platform, unique_id))
        return entity.entity_id if entity else None

    def async_get(self, entity_id):
        return next((entity for entity in self.entities.values() if entity.entity_id == entity_id), None)

    def async_remove(self, entity_id):
        self.removed.append(entity_id)
        key = next(key for key, entity in self.entities.items() if entity.entity_id == entity_id)
        del self.entities[key]


class IntegrationFixture:
    def setUp(self):
        super().setUp()
        self.modules = homeassistant_stubs()
        self.module_patch = patch.dict(sys.modules, self.modules)
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)
        spec = importlib.util.spec_from_file_location(
            PACKAGE, INTEGRATION / '__init__.py', submodule_search_locations=[str(INTEGRATION)]
        )
        self.integration = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE] = self.integration
        spec.loader.exec_module(self.integration)
        self.compatibility = sys.modules[f'{PACKAGE}.compatibility']
        self.protocol = sys.modules[f'{PACKAGE}.protocol']
        self.coordinator_module = sys.modules[f'{PACKAGE}.coordinator']

    def entry(self, software='v3_04'):
        options = {} if software is None else {'module_software': software}
        return SimpleNamespace(
            data={'host': '127.0.0.1', 'username': 'admin', 'password': 'secret'},
            options=options, unique_id='33-254825', entry_id='entry-1', runtime_data=None,
        )

    def coordinator(self, software='v3_04', client=None):
        return self.coordinator_module.JudoCoordinator(
            FakeHass(), self.entry(software), client or FakeClient(), 0x33, '254825'
        )


class CompatibilityTests(IntegrationFixture, unittest.TestCase):
    def test_legacy_profile_filters_exact_commands_without_mutation(self):
        catalog = self.protocol.commands(0x33)
        original = catalog.copy()
        filtered = self.compatibility.compatible_commands(catalog, 0x33, 'v3_04')
        self.assertEqual(set(original) - set(filtered), EXCLUDED)
        self.assertEqual(catalog, original)
        self.assertIsNot(filtered, catalog)
        for name in ('device_type', 'serial', 'firmware', 'total_water', 'soft_water', 'hardness_unit', 'regenerate', 'set_hardness_unit'):
            with self.subTest(name=name):
                self.assertIs(filtered[name], original[name])

    def test_defaults_and_other_models_are_unaffected(self):
        for model in self.protocol.MODELS:
            catalog = self.protocol.commands(model)
            for software in ('unknown', 'v3_20_plus', 'v3_04'):
                if model == 0x33 and software == 'v3_04':
                    continue
                with self.subTest(model=hex(model), software=software):
                    self.assertEqual(self.compatibility.compatible_commands(catalog, model, software), catalog)
        self.assertIn('close_water', self.compatibility.compatible_commands(self.protocol.commands(0x44), 0x44, 'v3_04'))

    def test_invalid_software_rejected(self):
        for software in ('3.20', '', None, 'UNKNOWN'):
            with self.subTest(software=software):
                with self.assertRaisesRegex(ValueError, 'Unknown connectivity module software'):
                    self.compatibility.compatible_commands(self.protocol.commands(0x33), 0x33, software)


class IntegrationTests(IntegrationFixture, unittest.IsolatedAsyncioTestCase):
    async def test_poll_omits_failed_paths_and_retains_working_reads(self):
        client = FakeClient()
        coordinator = self.coordinator(client=client)
        data = await coordinator._async_update_data()
        paths = [call.args[0] for call in client.request.call_args_list]
        self.assertEqual(set(paths), {'FF00', '0600', '0100', '0E00', '2500', '2900', '2800', '2300'})
        self.assertTrue({'5100', '5600', '5700', '5800'}.isdisjoint(paths))
        self.assertTrue(EXCLUDED.isdisjoint(coordinator.catalog))
        self.assertEqual(data['device_type'], '0x33')
        self.assertEqual(data['serial'], '254825')
        self.assertEqual(data['total_water'], 2)
        self.assertEqual(data['hardness_unit'], '°dH')
        self.assertEqual(data['api_errors'], 0)
        self.assertEqual(coordinator.last_errors, {})

    async def test_default_software_polls_legacy_reads(self):
        for software in (None, 'unknown', 'v3_20_plus'):
            with self.subTest(software=software):
                client = FakeClient()
                coordinator = self.coordinator(software, client)
                data = await coordinator._async_update_data()
                paths = {call.args[0] for call in client.request.call_args_list}
                self.assertTrue({'5100', '5600', '5700', '5800'} <= paths)
                self.assertEqual(data['hardness_dh'], 8)
                self.assertEqual(data['salt_days'], 17)
                self.assertEqual(data['api_errors'], 0)

    async def test_poll_partial_failure_is_recorded(self):
        client = FakeClient()
        client.responses['2800'] = self.protocol.ApiError('read failed', status=400)
        coordinator = self.coordinator(client=client)
        data = await coordinator._async_update_data()
        self.assertEqual(data['api_errors'], 1)
        self.assertEqual(coordinator.last_errors, {'total_water': 'read failed'})
        self.assertEqual(data['soft_water'], 1)
        self.assertNotIn('total_water', data)

    async def test_poll_fails_when_no_operational_reads_succeed(self):
        client = FakeClient()
        for path in client.responses:
            if path != 'FF00':
                client.responses[path] = self.protocol.ApiError('read failed', status=400)
        with self.assertRaisesRegex(self.coordinator_module.UpdateFailed, 'No operational read succeeded'):
            await self.coordinator(client=client)._async_update_data()

    async def test_poll_authentication_failures_propagate(self):
        auth_error = self.modules['homeassistant.exceptions'].ConfigEntryAuthFailed
        for path in ('FF00', '2800'):
            for status in (401, 403):
                with self.subTest(path=path, status=status):
                    client = FakeClient()
                    client.responses[path] = self.protocol.ApiError('unauthorized', status=status)
                    with self.assertRaisesRegex(auth_error, 'unauthorized'):
                        await self.coordinator(client=client)._async_update_data()

    async def test_write_filter_and_working_write(self):
        client = FakeClient()
        coordinator = self.coordinator(client=client)
        error = self.modules['homeassistant.exceptions'].HomeAssistantError
        for command in ('set_hardness', 'set_salt_warning'):
            with self.subTest(command=command):
                with self.assertRaisesRegex(error, 'Unsupported write command'):
                    await coordinator.execute(command, '01')
        client.request.assert_not_called()
        client.identify.assert_not_called()
        await coordinator.execute('set_hardness_unit', '01')
        self.assertEqual(client.request.call_args_list, [unittest.mock.call('0600'), unittest.mock.call('240001', True)])
        client.identify.assert_called_once_with()
        self.assertEqual(coordinator.refreshes, 1)

    async def test_sensor_and_number_creation_follows_catalog(self):
        sensor = __import__(f'{PACKAGE}.sensor', fromlist=['sensor'])
        number = __import__(f'{PACKAGE}.number', fromlist=['number'])
        excluded_sensors = {'hardness_dh', 'hardness_raw', 'salt_mass', 'salt_days', 'salt_warning', 'service_phone'}
        excluded_numbers = {'hardness_dh_setting', 'salt_warning_setting'}
        for software in ('v3_04', 'unknown', 'v3_20_plus'):
            with self.subTest(software=software):
                coordinator = self.coordinator(software)
                entry = SimpleNamespace(runtime_data=coordinator)
                sensors, numbers = [], []
                await sensor.async_setup_entry(coordinator.hass, entry, lambda items: sensors.extend(items))
                await number.async_setup_entry(coordinator.hass, entry, lambda items: numbers.extend(items))
                sensor_keys = {entity.key for entity in sensors}
                number_keys = {entity.key for entity in numbers}
                self.assertTrue({'total_water', 'soft_water', 'hardness_unit', 'api_errors'} <= sensor_keys)
                if software == 'v3_04':
                    self.assertTrue(excluded_sensors.isdisjoint(sensor_keys))
                    self.assertTrue(excluded_numbers.isdisjoint(number_keys))
                else:
                    self.assertTrue(excluded_sensors <= sensor_keys)
                    self.assertTrue(excluded_numbers <= number_keys)

    async def test_registry_cleanup_is_scoped_to_current_entry(self):
        registry = FakeRegistry()
        expected_removed = set()
        for domain, keys in self.compatibility.LEGACY_304_ENTITIES.items():
            for key in keys:
                entry_id = 'other-entry' if key == 'salt_mass' else 'entry-1'
                entity_id = registry.add(domain, f'33-254825-{key}', entry_id)
                if entry_id == 'entry-1':
                    expected_removed.add(entity_id)
        other_entry = registry.add('sensor', '33-999999-hardness_dh', 'other-entry')
        retained = registry.add('sensor', '33-254825-total_water', 'entry-1')
        hass = FakeHass(registry)
        entry = self.entry()
        client = FakeClient()
        with patch.object(self.integration, 'Client', return_value=client):
            self.assertTrue(await self.integration.async_setup_entry(hass, entry))
        self.assertEqual(set(registry.removed), expected_removed)
        self.assertIsNotNone(registry.async_get(other_entry))
        self.assertIsNotNone(registry.async_get(retained))
        self.assertIsNotNone(registry.async_get_entity_id('sensor', 'judo_connectivity', '33-254825-salt_mass'))
        self.assertIsInstance(entry.runtime_data, self.coordinator_module.JudoCoordinator)
        self.assertEqual(hass.forwarded, [(entry, self.integration.PLATFORMS)])

    async def test_registry_cleanup_not_run_for_unknown_software(self):
        registry = FakeRegistry()
        entity_id = registry.add('sensor', '33-254825-hardness_dh', 'entry-1')
        hass = FakeHass(registry)
        with patch.object(self.integration, 'Client', return_value=FakeClient()):
            await self.integration.async_setup_entry(hass, self.entry(None))
        self.assertEqual(registry.removed, [])
        self.assertIsNotNone(registry.async_get(entity_id))


if __name__ == '__main__':
    unittest.main()