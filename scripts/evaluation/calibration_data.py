"""Reverse-engineering effort calibration constants.

LA-473: these hour values were bare integers attributed only to terse
labels like "Schrittwieser et al. 2014" -- no titles, links,
experimental context, sample sizes, tool versions, or justification for
mapping them onto these obfuscation classes.  They are now structured
records, and every record carries an explicit evidence class:

* ``unverified_attribution`` -- the label names a real publication in
  the reverse-engineering literature, but nobody has audited whether
  the publication actually reports this number for this obfuscation
  class.  It is a plausible-looking attribution, NOT a citation.
* ``assumed`` -- a bare estimate with no external basis at all.

Consumers must surface the evidence class wherever these numbers feed a
report: presenting them as literature-derived measurements is
fabrication.  Upgrading a record requires filling in ``title``,
``venue``, ``what_was_measured`` and ``applicability`` from the actual
source and flipping the class to ``verified``.
"""

CALIBRATION_SOURCES = {
    'ollvm_fla': {
        'source': 'Schrittwieser et al. 2014',
        'hours': 40,
        'evidence_class': 'unverified_attribution',
        'title': None,
        'venue': None,
        'what_was_measured': None,
        'applicability': (
            'analyst hours to defeat control-flow flattening of the '
            'OLLVM family; the mapping of any published measurement to '
            'this constant is unaudited'),
    },
    'tigress_opaque': {
        'source': 'REcon 2016',
        'hours': 60,
        'evidence_class': 'unverified_attribution',
        'title': None,
        'venue': 'REcon (talk, exact reference not recorded)',
        'what_was_measured': None,
        'applicability': (
            'analyst hours against Tigress-style opaque predicates; '
            '"REcon 2016" is a conference and year, not a citation'),
    },
    'vm_protected': {
        'source': 'Rolles 2009',
        'hours': 120,
        'evidence_class': 'unverified_attribution',
        'title': None,
        'venue': None,
        'what_was_measured': None,
        'applicability': (
            'analyst hours to fully reverse a VM-protected binary; '
            'Rolles published on VM reversing methodology, but no '
            'hour measurement has been audited into this constant'),
    },
    'ollvm_sub': {
        'source': 'Junod et al. 2015',
        'hours': 30,
        'evidence_class': 'unverified_attribution',
        'title': None,
        'venue': None,
        'what_was_measured': None,
        'applicability': (
            'analyst hours against instruction substitution; the '
            'attribution is unaudited'),
    },
    'mba_obfuscation': {
        'source': 'Zhou et al. 2007',
        'hours': 50,
        'evidence_class': 'unverified_attribution',
        'title': None,
        'venue': None,
        'what_was_measured': None,
        'applicability': (
            'analyst hours against mixed boolean-arithmetic encoding; '
            'Zhou et al. published ON MBA obfuscation itself (an '
            'offense paper), so an analyst-hours attribution is '
            'especially suspect and unaudited'),
    },
}

#: Every record's evidence class in one place, for consumers that need
#: to disclaim the whole table.
CALIBRATION_EVIDENCE_CLASS = 'unverified_attribution'
