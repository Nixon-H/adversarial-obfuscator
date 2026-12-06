"""LA-356 regression pins: the hermetic gate-probe environment must be
deny-by-default — no security-changing NIXON_* control is inherited from
the parent environment."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CISA = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "ci_security_artifact.py")


def _load_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ci_security_artifact", CISA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_nixon_vars_inherited(monkeypatch):
    mod = _load_mod()
    for var in ("NIXON_AUDITHOOK_PLANT_OFF", "NIXON_STDLIB_AUDIT_OFF",
                "NIXON_SNAPSHOT_OFF", "NIXON_DRIVER_CHECK",
                "NIXON_VERIFY_SKIP_VERSION_CHECK", "NIXON_CI",
                "NIXON_ALLOW_SKIP", "NIXON_LADDER_DEBUG"):
        monkeypatch.setenv(var, "1")
    env = mod._clean_env("/tmp/probe-state")
    for var in ("NIXON_AUDITHOOK_PLANT_OFF", "NIXON_STDLIB_AUDIT_OFF",
                "NIXON_SNAPSHOT_OFF", "NIXON_DRIVER_CHECK",
                "NIXON_VERIFY_SKIP_VERSION_CHECK", "NIXON_CI",
                "NIXON_ALLOW_SKIP", "NIXON_LADDER_DEBUG"):
        assert var not in env, var


def test_no_arbitrary_nixon_var_survives(monkeypatch):
    """Deny-by-default: even a NIXON control nobody named must be scrubbed."""
    mod = _load_mod()
    monkeypatch.setenv("NIXON_FUTURE_OPTOUT_XYZ", "1")
    env = mod._clean_env("/tmp/probe-state")
    assert "NIXON_FUTURE_OPTOUT_XYZ" not in env


def test_deliberate_probe_settings_present():
    mod = _load_mod()
    env = mod._clean_env("/tmp/probe-state")
    assert env["XDG_STATE_HOME"] == "/tmp/probe-state"
    assert env["NIXON_LOG_REDIRECT"] == "0"


def test_extra_can_deliberately_set_nixon_vars(monkeypatch):
    """The explicit channel: a probe that NEEDS a NIXON setting passes it
    through extra — visible at the call site, never inherited."""
    mod = _load_mod()
    monkeypatch.setenv("NIXON_LADDER_DEBUG", "1")  # inherited must lose
    env = mod._clean_env("/tmp/probe-state", extra={"NIXON_LADDER_DEBUG": "0"})
    assert env["NIXON_LADDER_DEBUG"] == "0"
    env2 = mod._clean_env("/tmp/probe-state")
    assert "NIXON_LADDER_DEBUG" not in env2


def test_non_nixon_env_untouched(monkeypatch):
    mod = _load_mod()
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    env = mod._clean_env("/tmp/probe-state")
    assert env.get("PATH") == "/usr/bin:/bin"
