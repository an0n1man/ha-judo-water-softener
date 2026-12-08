"""Compatibility profiles based on observed connectivity-module behavior."""

CONF_MODULE_SOFTWARE = 'module_software'
SOFTWARE_UNKNOWN = 'unknown'
SOFTWARE_304 = 'v3_04'
SOFTWARE_320_PLUS = 'v3_20_plus'
SOFTWARE_VERSIONS = (SOFTWARE_UNKNOWN, SOFTWARE_304, SOFTWARE_320_PLUS)

# Only model 0x33 was tested with 3.04. FE timed out rather than returning 400,
# so all four historical reads are conservatively excluded in this profile.
LEGACY_304_COMMANDS = frozenset({
    'hardness', 'salt', 'salt_warning', 'service_phone',
    'water_day', 'water_week', 'water_month', 'water_year',
    # These controls depend on values from the corresponding failed reads.
    'set_hardness', 'set_salt_warning',
})
LEGACY_304_ENTITIES = {
    'sensor': frozenset({'hardness_dh', 'hardness_raw', 'salt_mass', 'salt_days', 'salt_warning', 'service_phone'}),
    'number': frozenset({'hardness_dh_setting', 'salt_warning_setting'}),
}


def legacy_304_profile(model, software):
    """Only apply the profile to the model used in the diagnostic logs."""
    return model == 0x33 and software == SOFTWARE_304


def compatible_commands(catalog, model, software):
    """Return a filtered copy, leaving the general protocol catalog intact."""
    if software not in SOFTWARE_VERSIONS:
        raise ValueError(f'Unknown connectivity module software: {software}')
    excluded = LEGACY_304_COMMANDS if legacy_304_profile(model, software) else ()
    return {name: command for name, command in catalog.items() if name not in excluded}