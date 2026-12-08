import importlib
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


INTEGRATION = Path(__file__).parents[1] / 'custom_components' / 'judo_connectivity'
PACKAGE = '_judo_config_flow_tests'
VERSIONS = ('unknown', 'v3_04', 'v3_20_plus')


def framework_stubs():
    modules = {}
    for name in (
        'voluptuous', 'homeassistant', 'homeassistant.config_entries',
        'homeassistant.core', 'homeassistant.helpers', 'homeassistant.helpers.selector',
    ):
        module = ModuleType(name)
        module.__path__ = []
        modules[name] = module
        if '.' in name:
            parent, child = name.rsplit('.', 1)
            setattr(modules[parent], child, module)

    class Required:
        def __init__(self, name, default=None):
            self.name = name
            self.default = default

    class Schema:
        def __init__(self, schema):
            self.schema = schema
            self.suggested_values = {}

    class Selector:
        def __init__(self, config):
            self.config = config

    class FlowAbort(Exception):
        pass

    class FlowBase:
        @staticmethod
        def add_suggested_values_to_schema(schema, suggested_values):
            result = Schema(schema.schema)
            result.suggested_values = dict(suggested_values)
            return result

        def async_show_form(self, **kwargs):
            return {'type': 'form', **kwargs}

        def async_create_entry(self, **kwargs):
            return {'type': 'create_entry', **kwargs}

    class ConfigFlow(FlowBase):
        def __init_subclass__(cls, domain=None, **kwargs):
            super().__init_subclass__(**kwargs)
            cls.domain = domain

        async def async_set_unique_id(self, unique_id):
            self.unique_id = unique_id

        def _abort_if_unique_id_configured(self):
            if self.unique_id in getattr(self, 'configured_ids', set()):
                raise FlowAbort('already_configured')

        def _abort_if_unique_id_mismatch(self):
            if self.unique_id != self.entry.unique_id:
                raise FlowAbort('unique_id_mismatch')

        def _get_reconfigure_entry(self):
            return self.entry

        def _get_reauth_entry(self):
            return self.entry

        def async_update_reload_and_abort(self, entry, *, data_updates):
            entry.data = {**entry.data, **data_updates}
            self.update_calls.append((entry, dict(data_updates)))
            return {'type': 'abort', 'reason': 'updated'}

    class OptionsFlowWithReload(FlowBase):
        pass

    modules['voluptuous'].Required = Required
    modules['voluptuous'].Schema = Schema
    modules['homeassistant.config_entries'].ConfigFlow = ConfigFlow
    modules['homeassistant.config_entries'].OptionsFlowWithReload = OptionsFlowWithReload
    modules['homeassistant.core'].callback = lambda func: func
    selector = modules['homeassistant.helpers.selector']
    selector.TextSelector = type('TextSelector', (Selector,), {})
    selector.SelectSelector = type('SelectSelector', (Selector,), {})
    selector.TextSelectorConfig = dict
    selector.SelectSelectorConfig = dict
    selector.TextSelectorType = SimpleNamespace(PASSWORD='password')
    selector.SelectSelectorMode = SimpleNamespace(DROPDOWN='dropdown')
    return modules, FlowAbort


def schema_field(schema, name):
    return next((key, value) for key, value in schema.schema.items() if key.name == name)


class FakeHass:
    async def async_add_executor_job(self, func, *args):
        return func(*args)


class ConfigFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        modules, self.FlowAbort = framework_stubs()
        package = ModuleType(PACKAGE)
        package.__path__ = [str(INTEGRATION)]
        modules[PACKAGE] = package
        module_patch = patch.dict(sys.modules, modules)
        module_patch.start()
        self.addCleanup(module_patch.stop)
        self.flow_module = importlib.import_module(f'{PACKAGE}.config_flow')
        self.protocol = importlib.import_module(f'{PACKAGE}.protocol')
        self.compatibility = importlib.import_module(f'{PACKAGE}.compatibility')
        self.flow = self.flow_module.JudoConfigFlow()
        self.flow.hass = FakeHass()
        self.flow.update_calls = []
        self.client = SimpleNamespace(
            identify=Mock(return_value=0x33),
            request=Mock(return_value=bytes.fromhex('69e30300')),
        )
        self.client_patch = patch.object(self.flow_module, 'Client', return_value=self.client)
        self.client_factory = self.client_patch.start()
        self.addCleanup(self.client_patch.stop)

    def entry(self, options=None):
        return SimpleNamespace(
            data={'host': '192.0.2.1', 'username': 'admin', 'password': 'old-secret'},
            options=dict(options or {}), unique_id='33-254825',
        )

    def credentials(self, **overrides):
        return {'host': ' 192.0.2.1 ', 'username': 'admin', 'password': 'secret', **overrides}

    async def test_user_form_exposes_selector_and_default(self):
        result = await self.flow.async_step_user()
        self.assertEqual(result['type'], 'form')
        self.assertEqual(result['step_id'], 'user')
        marker, selector = schema_field(result['data_schema'], 'module_software')
        self.assertEqual(marker.default, 'unknown')
        self.assertIsInstance(selector, sys.modules['homeassistant.helpers.selector'].SelectSelector)
        self.assertEqual(selector.config, {
            'options': list(VERSIONS), 'mode': 'dropdown', 'translation_key': 'module_software',
        })
        self.assertEqual(self.compatibility.SOFTWARE_VERSIONS, VERSIONS)

    async def test_user_setup_saves_each_version_in_options(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                result = await self.flow.async_step_user(self.credentials(module_software=version))
                self.assertEqual(result['type'], 'create_entry')
                self.assertEqual(result['title'], 'JUDO i-soft SAFE+')
                self.assertEqual(result['data'], {
                    'host': '192.0.2.1', 'username': 'admin', 'password': 'secret',
                })
                self.assertEqual(result['options'], {'module_software': version})
                self.assertEqual(self.flow.unique_id, '33-254825')
                self.client_factory.assert_called_with('192.0.2.1', 'admin', 'secret')
                self.client.request.assert_called_with('0600')

    async def test_duplicate_user_setup_aborts(self):
        self.flow.configured_ids = {'33-254825'}
        with self.assertRaisesRegex(self.FlowAbort, 'already_configured'):
            await self.flow.async_step_user(self.credentials(module_software='v3_04'))

    async def test_options_form_uses_stored_values_and_reload_flow(self):
        entry = self.entry({'module_software': 'v3_04', 'other_option': 'keep'})
        options_flow = self.flow.async_get_options_flow(entry)
        self.assertIsInstance(options_flow, sys.modules['homeassistant.config_entries'].OptionsFlowWithReload)
        options_flow.config_entry = entry
        result = await options_flow.async_step_init()
        self.assertEqual(result['type'], 'form')
        self.assertEqual(result['step_id'], 'init')
        schema = result['data_schema']
        marker, selector = schema_field(schema, 'module_software')
        self.assertEqual(marker.default, 'unknown')
        self.assertEqual(schema.suggested_values, entry.options)
        self.assertEqual(selector.config, {
            'options': list(VERSIONS), 'mode': 'dropdown', 'translation_key': 'module_software',
        })

        for version in VERSIONS:
            with self.subTest(version=version):
                result = await options_flow.async_step_init({'module_software': version})
                self.assertEqual(result, {
                    'type': 'create_entry', 'title': '',
                    'data': {'module_software': version, 'other_option': 'keep'},
                })
                self.assertEqual(entry.options, {'module_software': 'v3_04', 'other_option': 'keep'})

        entry.options = result['data']
        reopened_flow = self.flow.async_get_options_flow(entry)
        reopened_flow.config_entry = entry
        reopened = await reopened_flow.async_step_init()
        self.assertEqual(reopened['data_schema'].suggested_values, {
            'module_software': 'v3_20_plus', 'other_option': 'keep',
        })

    async def test_existing_entry_without_options_defaults_to_unknown(self):
        entry = self.entry()
        options_flow = self.flow.async_get_options_flow(entry)
        options_flow.config_entry = entry
        result = await options_flow.async_step_init()
        marker, _ = schema_field(result['data_schema'], 'module_software')
        self.assertEqual(marker.default, 'unknown')
        self.assertEqual(result['data_schema'].suggested_values, {})
        saved = await options_flow.async_step_init({'module_software': marker.default})
        self.assertEqual(saved['data'], {'module_software': 'unknown'})

    async def test_reconfigure_preserves_options_and_suggests_credentials(self):
        entry = self.entry({'module_software': 'v3_04', 'other_option': 'keep'})
        self.flow.entry = entry
        result = await self.flow.async_step_reconfigure()
        self.assertEqual(result['data_schema'].suggested_values, {
            'host': '192.0.2.1', 'username': 'admin',
        })
        self.assertNotIn('module_software', [key.name for key in result['data_schema'].schema])
        result = await self.flow.async_step_reconfigure(self.credentials(username='new-user'))
        self.assertEqual(result['type'], 'abort')
        self.assertEqual(entry.data, {
            'host': '192.0.2.1', 'username': 'new-user', 'password': 'secret',
        })
        self.assertEqual(entry.options, {'module_software': 'v3_04', 'other_option': 'keep'})
        self.assertEqual(self.flow.update_calls, [(entry, entry.data)])

    async def test_reauth_preserves_options_and_existing_host(self):
        entry = self.entry({'module_software': 'v3_20_plus', 'other_option': 'keep'})
        self.flow.entry = entry
        result = await self.flow.async_step_reauth(entry.data)
        self.assertEqual(result['step_id'], 'reauth_confirm')
        marker, _ = schema_field(result['data_schema'], 'username')
        self.assertEqual(marker.default, 'admin')
        self.assertEqual({key.name for key in result['data_schema'].schema}, {'username', 'password'})
        result = await self.flow.async_step_reauth_confirm({'username': 'new-user', 'password': 'new-secret'})
        self.assertEqual(result['type'], 'abort')
        self.assertEqual(entry.data, {
            'host': '192.0.2.1', 'username': 'new-user', 'password': 'new-secret',
        })
        self.assertEqual(entry.options, {'module_software': 'v3_20_plus', 'other_option': 'keep'})
        self.client_factory.assert_called_with('192.0.2.1', 'new-user', 'new-secret')
        self.assertEqual(self.flow.update_calls, [(entry, entry.data)])

    async def test_reconfigure_and_reauth_reject_different_device(self):
        for step in ('reconfigure', 'reauth_confirm'):
            with self.subTest(step=step):
                entry = self.entry({'module_software': 'v3_04'})
                entry.unique_id = '33-another-serial'
                self.flow.entry = entry
                original_data = dict(entry.data)
                self.flow.update_calls.clear()
                data = self.credentials() if step == 'reconfigure' else {'username': 'admin', 'password': 'secret'}
                with self.assertRaisesRegex(self.FlowAbort, 'unique_id_mismatch'):
                    await getattr(self.flow, f'async_step_{step}')(data)
                self.assertEqual(entry.data, original_data)
                self.assertEqual(entry.options, {'module_software': 'v3_04'})
                self.assertEqual(self.flow.update_calls, [])

    async def test_invalid_host_and_api_errors_show_correct_errors(self):
        for step in ('user', 'reconfigure'):
            for host in ('not-an-ip', '192.0.2.999', ''):
                with self.subTest(step=step, host=host):
                    self.flow.entry = self.entry({'module_software': 'v3_04'})
                    self.client_factory.reset_mock()
                    data = self.credentials(host=host, module_software='v3_04') if step == 'user' else self.credentials(host=host)
                    result = await getattr(self.flow, f'async_step_{step}')(data)
                    self.assertEqual(result['errors'], {'base': 'invalid_host'})
                    self.assertNotIn('password', result['data_schema'].suggested_values)
                    self.client_factory.assert_not_called()

        for step in ('user', 'reconfigure', 'reauth_confirm'):
            for status, error in ((401, 'invalid_auth'), (403, 'invalid_auth'), (500, 'cannot_connect'), (None, 'cannot_connect')):
                with self.subTest(step=step, status=status):
                    self.flow.entry = self.entry({'module_software': 'v3_04'})
                    self.flow.update_calls.clear()
                    self.client.identify.side_effect = self.protocol.ApiError('failure', status=status)
                    data = self.credentials(module_software='v3_04') if step == 'user' else self.credentials()
                    if step == 'reauth_confirm':
                        data = {'username': 'admin', 'password': 'secret'}
                    result = await getattr(self.flow, f'async_step_{step}')(data)
                    self.assertEqual(result['type'], 'form')
                    self.assertEqual(result['errors'], {'base': error})
                    self.assertEqual(self.flow.update_calls, [])
                    self.assertEqual(self.flow.entry.options, {'module_software': 'v3_04'})
        self.client.identify.side_effect = None

    async def test_software_selector_translation_keys_match_options(self):
        for path in (INTEGRATION / 'strings.json', INTEGRATION / 'translations' / 'en.json', INTEGRATION / 'translations' / 'de.json'):
            with self.subTest(path=path.name):
                with path.open(encoding='utf-8') as source:
                    translations = json.load(source)
                choices = translations['selector']['module_software']['options']
                self.assertEqual(set(choices), set(VERSIONS))
                self.assertTrue(all(isinstance(label, str) and label for label in choices.values()))
                self.assertTrue(translations['config']['step']['user']['data']['module_software'])
                self.assertTrue(translations['options']['step']['init']['data']['module_software'])


if __name__ == '__main__':
    unittest.main()