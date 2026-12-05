"""LA-236: trust-weakening launchers must be an explicit high-risk opt-in.

Pre-fix, every default build emitted Smart-Trust launchers: the Windows
launcher installs a self-signed certificate into the user Trusted Root
store and adds the payload directory to Microsoft Defender exclusions;
the macOS launcher strips the quarantine attribute. Those are destructive
endpoint trust/antivirus posture changes and have no place in default
output. The feature is preserved behind --trust-launchers.
"""
import re

PIPELINE = None


def _pipeline():
    global PIPELINE
    if PIPELINE is None:
        with open('/home/nixon/absmax-scratch/master-wt/obfuscator/core/pipeline.py') as fh:
            PIPELINE = fh.read()
    return PIPELINE


def test_generation_is_gated_off_by_default():
    src = _pipeline()
    i = src.find('launchers = generate_trust_launchers(target_path')
    assert i != -1, 'generation call not found'
    ctx = src[max(0, i - 400):i]
    assert "getattr(args, 'trust_launchers', False)" in ctx, \
        'generation is not gated on the explicit opt-in'


def test_optin_flag_registered_with_honest_help():
    src = _pipeline()
    i = src.find("--trust-launchers")
    assert i != -1, 'opt-in flag not registered'
    help_seg = src[i:i + 1200]
    assert 'HIGH-RISK' in help_seg, 'help text does not warn about the risk'
    assert 'Trusted Root' in help_seg and 'Defender' in help_seg, \
        'help text must disclose the trust/antivirus impact'


def test_ui_no_longer_claims_launchers_by_default():
    src = _pipeline()
    assert 'Whitelisting [READY]' not in src, \
        'UI still claims trust launchers are part of default output'


def test_feature_preserved_when_explicitly_wanted(tmp_path):
    """The launcher generator itself must be intact -- opt-in, not removal."""
    import os
    from obfuscator.core.pipeline import generate_trust_launchers
    payload = tmp_path / 'payload_protected.py'
    payload.write_text('print("x")\n')
    paths = generate_trust_launchers(str(payload), output_name_base='payload')
    assert paths and len(paths) == 2
    for p in paths:
        assert os.path.exists(p)
    bat = open(paths[0]).read()
    sh = open(paths[1]).read()
    assert 'addstore' in bat, 'windows launcher cert-install behavior lost'
    assert 'Add-MpPreference' in bat, 'windows launcher exclusion behavior lost'
    assert 'quarantine' in sh, 'mac launcher behavior lost'
