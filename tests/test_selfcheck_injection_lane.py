"""Regression: zero-cost self-check injection lane (white-box round, 2026-12-02).

The original defect: the merkle/HMAC self-check excluded lines from hashing by
SUBSTRING -- any line containing the slot constant's hex value or the text
`_NX_CFI_SEQ = ` was invisible to the integrity hash. The white-box attacker's
p5_killswitch.py exploited exactly this: attacker code injected onto (or
embedding) such lines changed no hash, so the artifact ran patched with the
integrity check intact and passing.

Fix 4901e8e6 narrowed all three filter sites (runtime emitter, build stamping,
verification mirror) to exclude only the exact-assignment shape
`NAME = "value"`. These tests reproduce the original failure condition against
the real emitted `_nx_self_check`: injected lines of the exploit shape must now
alter the hashed content and trip the merkle comparison, while legitimate
stamped artifacts must pass.
"""
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _loader():
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    src, _b, _f = generate_hybrid_loader_script(
        {"linux": b""}, b"print('P')\n" * 20, bytes(range(32)).hex(),
        native_only=False, section_split=True, section_count=4,
        self_check=True)
    return src


def _stamped(tmp_path):
    """A stamped loader written to disk: the real artifact-level input."""
    from obfuscator.core.pipeline import _stamp_hybrid_selfcheck
    src = _loader()
    stamped = _stamp_hybrid_selfcheck(src, "ab" * 32)
    target = tmp_path / "artifact.py"
    target.write_text(stamped)
    return stamped, str(target)


def _extract_runtime_check(loader_src):
    """Pull the emitted _nx_self_check out of the loader so the test exercises
    the exact shipped filter logic, not a copy."""
    idx = loader_src.find("def _nx_self_check():")
    assert idx != -1, "emitted loader lacks _nx_self_check"
    # the function ends at the next top-level statement in the template
    tail = loader_src[idx:]
    end = tail.find("\n\n\n")
    assert end != -1
    return tail[:end]


def _run_check(loader_src, artifact_path, ck, hm, hk):
    """Execute the emitted check with the stamped slot values, capturing the
    fail channel. Returns (failed, detail)."""
    ns = {
        "__file__": artifact_path,
        "_NX_SELF_CK": ck,
        "_NX_SELF_HM": hm,
        "_NX_SELF_HK": hk,
        "_NX_SELF_TOK": "",
        "constant_time_compare": lambda a, b: a == b,
    }
    failures = []

    def _fail(msg):
        failures.append(str(msg))
        raise SystemExit(137)

    ns["_nx_self_fail"] = _fail
    body = _extract_runtime_check(loader_src)
    exec(compile(body, "<nxck>", "exec"), ns)
    try:
        result = ns["_nx_self_check"]()
    except SystemExit:
        result = None
    return failures, result


def _slots(stamped):
    ck = re.search(r'_NX_SELF_CK = "([0-9a-f]{64})"', stamped).group(1)
    hm = re.search(r'_NX_SELF_HM = "([0-9a-f]{64})"', stamped).group(1)
    hk = re.search(r'_NX_SELF_HK = "([0-9a-f]{64})"', stamped).group(1)
    return ck, hm, hk


def test_untampered_stamped_artifact_passes(tmp_path):
    stamped, path = _stamped(tmp_path)
    ck, hm, hk = _slots(stamped)
    failures, result = _run_check(_loader(), path, ck, hm, hk)
    assert not failures, failures
    assert result, "legitimate stamped artifact must pass the merkle+HMAC check"


def test_injection_on_ck_value_bearing_line_is_hashed(tmp_path):
    """Original exploit shape 1: attacker code injected onto a line that
    contains the CK hex value. Pre-fix the line was invisible to the hash."""
    stamped, path = _stamped(tmp_path)
    ck, hm, hk = _slots(stamped)
    # inject a hostile statement embedding the CK hex (the substring lane)
    hostile = '\n_attacker_injected = "%s"  # lane\nimport os as _nx_evil\n' % ck
    tampered = stamped + hostile
    with open(path, "w") as fh:
        fh.write(tampered)
    failures, result = _run_check(_loader(), path, ck, hm, hk)
    assert failures, "injected line carrying the CK hex must trip the merkle check"
    assert "merkle" in failures[0]


def test_injection_appended_to_slot_line_is_hashed(tmp_path):
    """Original exploit shape 2: attacker code APPENDED to the CK assignment
    line itself (`_NX_SELF_CK = "..."; evil()`). Pre-fix the whole line was
    excluded by substring, so the appended code was never hashed."""
    stamped, path = _stamped(tmp_path)
    ck, hm, hk = _slots(stamped)
    tampered = stamped.replace(
        '_NX_SELF_CK = "%s"' % ck,
        '_NX_SELF_CK = "%s"; _attacker = 1' % ck, 1)
    assert tampered != stamped
    with open(path, "w") as fh:
        fh.write(tampered)
    failures, result = _run_check(_loader(), path, ck, hm, hk)
    assert failures, "code appended to the slot line must trip the merkle check"


def test_injection_on_cfi_seq_text_line_is_hashed(tmp_path):
    """Original exploit shape 3: a line containing the text `_NX_CFI_SEQ = `
    inside a larger expression. Pre-fix any such line escaped hashing."""
    stamped, path = _stamped(tmp_path)
    ck, hm, hk = _slots(stamped)
    hostile = '\n_x = """_NX_CFI_SEQ = padding""" ; _evil = lambda: None\n'
    tampered = stamped + hostile
    with open(path, "w") as fh:
        fh.write(tampered)
    failures, result = _run_check(_loader(), path, ck, hm, hk)
    assert failures, "injected line carrying the CFI slot text must trip the merkle check"


def test_exact_slot_lines_remain_excluded(tmp_path):
    """Positive control for the exclusion itself: the pure slot-assignment
    lines MUST stay outside the hash or every legitimate artifact dies --
    the desync guard exists because of that. The proof of exclusion: deleting
    the slot line entirely leaves the filtered content (and therefore the
    merkle comparison) unchanged. The deletion ATTACK this invisibility
    enables is not the merkle's job -- it is exactly what the AI-BIN-002
    stamped-anchor gate covers (test_selfcheck_anchor_gate.py)."""
    stamped, path = _stamped(tmp_path)
    ck, hm, hk = _slots(stamped)
    failures, result = _run_check(_loader(), path, ck, hm, hk)
    assert not failures and result
    # Deleting the exact-shape slot line must NOT alter the merkle outcome:
    # the line was never part of the hashed content. This is the required
    # self-reference exclusion -- and its narrowness is the entire point of
    # the fix: ONLY this exact line shape enjoys it.
    tampered = stamped.replace('_NX_SELF_CK = "%s"\n' % ck, "", 1)
    assert tampered != stamped
    with open(path, "w") as fh:
        fh.write(tampered)
    failures2, _r2 = _run_check(_loader(), path, ck, hm, hk)
    assert not failures2, (
        "exact-slot deletion must stay invisible to the merkle hash "
        "(the self-reference exclusion); got %s" % (failures2,))


def test_build_and_runtime_filters_agree_on_stamped_output(tmp_path):
    """The lockstep property: stamping verifies its own mirror, so a produced
    artifact must pass on its first run -- regression for the desync class."""
    from obfuscator.core.pipeline import _stamp_hybrid_selfcheck
    src = _loader()
    # must not raise: the built-in desync guard fails the build on disagreement
    stamped = _stamp_hybrid_selfcheck(src, "cd" * 32)
    assert "_NX_SELF_STAMPED" in stamped or '_NX_SELF_CK = "' in stamped
