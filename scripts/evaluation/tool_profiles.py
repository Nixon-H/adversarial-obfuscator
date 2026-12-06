"""Multi-tool resistance profile constants.

LA-474: sensitivity and predicate/MBA limits were bare integers with no
units, no measurement methodology, no version binding, and no empirical
provenance -- yet they drove comparative resistance scores for angr,
rizin, readelf and objdump.  Every constant is now structured:

* ``unit`` -- what the number counts;
* ``evidence_class`` -- ``assumed`` for every entry: nobody has run the
  named tool at a recorded version against recorded samples and
  measured these thresholds.  They are order-of-magnitude modeling
  assumptions, and the simulator's output is heuristic estimation,
  never a measured tool run (the simulator already tags results
  ``simulated: True``; aggregators must surface that).
"""

TOOL_PROFILES = {
    'angr': {
        'cfg_flatten_sensitivity': {
            'value': 50, 'unit': 'flattened basic blocks',
            'evidence_class': 'assumed'},
        'opaque_predicate_limit': {
            'value': 20, 'unit': 'opaque predicates per binary',
            'evidence_class': 'assumed'},
        'mba_depth_limit': {
            'value': 5, 'unit': 'nested MBA rewrite depth',
            'evidence_class': 'assumed'},
        'vm_resistance': 'high',
    },
    'rizin': {
        'cfg_flatten_sensitivity': {
            'value': 100, 'unit': 'flattened basic blocks',
            'evidence_class': 'assumed'},
        'opaque_predicate_limit': {
            'value': 30, 'unit': 'opaque predicates per binary',
            'evidence_class': 'assumed'},
        'mba_depth_limit': {
            'value': 8, 'unit': 'nested MBA rewrite depth',
            'evidence_class': 'assumed'},
        'vm_resistance': 'medium',
    },
    'readelf': {
        'cfg_flatten_sensitivity': {
            'value': 200, 'unit': 'flattened basic blocks',
            'evidence_class': 'assumed'},
        'opaque_predicate_limit': {
            'value': 100, 'unit': 'opaque predicates per binary',
            'evidence_class': 'assumed'},
        'mba_depth_limit': {
            'value': 15, 'unit': 'nested MBA rewrite depth',
            'evidence_class': 'assumed'},
        'vm_resistance': 'low',
    },
    'objdump': {
        'cfg_flatten_sensitivity': {
            'value': 150, 'unit': 'flattened basic blocks',
            'evidence_class': 'assumed'},
        'opaque_predicate_limit': {
            'value': 80, 'unit': 'opaque predicates per binary',
            'evidence_class': 'assumed'},
        'mba_depth_limit': {
            'value': 12, 'unit': 'nested MBA rewrite depth',
            'evidence_class': 'assumed'},
        'vm_resistance': 'low',
    },
}

#: Machine-readable disclaimer: no entry in this table is a measurement.
TOOL_PROFILES_EVIDENCE_CLASS = 'assumed'


def profile_value(tool: str, key: str) -> int:
    """Numeric accessor: unwraps the structured record."""
    entry = TOOL_PROFILES[tool][key]
    if isinstance(entry, dict):
        return entry['value']
    return entry
