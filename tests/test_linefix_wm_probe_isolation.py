"""LA-355 regression pins: watermark CI probes must exercise the
watermark gate in isolation — re-stamped after byte mutation."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CI = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "ci_security_artifact.py")


def test_restamp_helper_exists():
    src = open(CI).read()
    assert "def _restamp_after_mutation(path):" in src
    assert "_stamp_hybrid_selfcheck" in src


def test_slots_rezeroed_before_restamp():
    src = open(CI).read()
    # the stamper no-ops on stamped artifacts; re-zeroing is mandatory
    assert "_NX_SELF_CK" in src and "_NX_SELF_HM" in src
    assert '0" * 64' in src or '"0" * 64' in src


def test_both_probes_restamp():
    src = open(CI).read()
    i_strip = src.find("def probe_wm_strip")
    i_tamper = src.find("def probe_wm_tamper")
    i_kod = src.find("def probe_kod")
    strip_body = src[i_strip:i_tamper]
    tamper_body = src[i_tamper:i_kod]
    assert "_restamp_after_mutation(target)" in strip_body
    assert "_restamp_after_mutation(target)" in tamper_body


def test_rezero_shape_behavioral():
    import re
    src_line = '_NX_SELF_CK = "' + "a" * 64 + '"'
    out = re.sub("_NX_SELF_CK" + r' = "[0-9a-f]{64}"',
                 '_NX_SELF_CK = "' + "0" * 64 + '"', src_line, count=1)
    assert "aaaa" not in out
    assert "0" * 8 in out
