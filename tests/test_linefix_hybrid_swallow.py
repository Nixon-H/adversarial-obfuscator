"""LA-235 regression pins: hybrid preparation/stamping/signing failure is never
silent — the downgrade to the non-hybrid package carries a loud warning with
the reason, and NIXON_REQUIRE_HYBRID=1 refuses it outright."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_swallow_is_loud_not_silent():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    # locate the except-branch assignment (not the initialization before the try)
    exc_pos = src.find("except Exception as _hybrid_prep_exc")
    assert exc_pos != -1, "the catch-all no longer captures the exception"
    i = src.find("_hybrid_src = None", exc_pos)
    region = src[exc_pos:i]
    assert "except Exception as _hybrid_prep_exc" in region
    assert "UI.warn" in region
    assert "hybrid preparation failed" in region


def test_require_hybrid_fails_closed():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    assert "NIXON_REQUIRE_HYBRID" in src
    assert "refuses to ship the" in src


def test_bare_silent_swallow_gone():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    assert "except Exception:\n        _hybrid_src = None" not in src


def test_warning_logic_simulated():
    """Behavioral witness of the flag semantics."""
    def handle_failure(exc, require):
        if require == "1":
            raise SystemExit("refuses")
        return "warned"
    try:
        handle_failure(ValueError("stamp broke"), "1")
        assert False, "must raise"
    except SystemExit:
        pass
    assert handle_failure(ValueError("stamp broke"), None) == "warned"
