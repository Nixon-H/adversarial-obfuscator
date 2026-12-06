"""LA-467/468/469 regression pins: honest environment adaptation."""
import sys

sys.path.insert(0, ".")
from scripts.environment.poly_engine import EnvironmentalPolyEngine as E


def test_la467_fingerprint_environment_only():
    a, b = E(), E()  # distinct os.urandom seeds, same environment
    assert a.get_environment_fingerprint() == b.get_environment_fingerprint()
    assert a.seed != b.seed, "control: seeds do differ"


def test_la468_features_verified_not_fabricated():
    feats = E().detect_hardware_features()
    try:
        cpuinfo = open("/proc/cpuinfo").read()
    except OSError:
        cpuinfo = ""
    if cpuinfo:
        has_aes = any("aes" in ln.split(":", 1)[-1].split() for ln in cpuinfo.splitlines()
                      if ln.lower().startswith("flags"))
        assert ("aes_ni" in feats) == has_aes, "aes_ni must match cpuinfo exactly"


def test_la468_no_arm_neon_by_name():
    # on non-ARM hosts, no ARM features; the point is verification-by-name is gone
    src = open("scripts/environment/poly_engine.py").read()
    fn = src[src.index("def detect_hardware_features"):src.index("def detect_installed_modules")]
    assert 'features.extend(["sse2", "aes_ni"])' not in fn, "fabrication must be gone"
    assert "cpuinfo" in fn, "features must be verified"


def test_la469_executable_bindings_present():
    eng = E()
    v = eng.generate_poly_variant("t", "x = 1\n")
    ns = {}
    exec(compile(v, "<v>", "exec"), ns)
    assert ns.get("_env_build_fingerprint") == eng.get_environment_fingerprint()
    assert ns.get("_env_runtime_match") is True
    assert ns.get("x") == 1


def test_la469_not_comment_only():
    eng = E()
    v = eng.generate_poly_variant("t", "x = 1\n")
    code_lines = [ln for ln in v.splitlines() if ln.strip() and not ln.startswith("#")]
    assert any(ln.startswith("_env_build_fingerprint =") for ln in code_lines), \
        "environment binding must be executable, not a comment"
