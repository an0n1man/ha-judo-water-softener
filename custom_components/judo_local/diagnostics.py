"""Diagnostics without exposing network address, serial or credentials."""
async def async_get_config_entry_diagnostics(hass, entry):
    c = entry.runtime_data
    return {'device_type': f'0x{c.identity.code:02X}', 'model': c.profile.model,
            'firmware': c.firmware, 'available': c.last_update_success,
            'options': dict(entry.options), 'decoded_status': c.data,
            'read_commands': c.capabilities.diagnostics()}
