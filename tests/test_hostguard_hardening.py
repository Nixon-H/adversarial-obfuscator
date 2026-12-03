
def test_hostguard_value_tamper_detected():
    """2026-12 assurance round: external reviewers (deepseek-v4.1-flash lanes)
    correctly observed the namespace digest covered key names only, so
    reassigning a value in place left it byte-identical. The digest now mixes
    in value identity; in-place tampering must trip check_host while a clean
    namespace still passes."""
    from obfuscator.hostguard import emit_hostguard_snippet
    ns = {}
    exec(compile(emit_hostguard_snippet(), "snippet", "exec"), ns)
    host = {"alpha": 1, "fn": len}
    ns["bind_host"](host)
    assert ns["check_host"](host) is True
    # in-place value substitution with the key set unchanged must fail now
    host["alpha"] = 2
    try:
        ns["check_host"](host)
        raise AssertionError("in-place value tamper was not detected")
    except RuntimeError:
        pass
    # and a clean namespace must not false-positive
    clean = {"alpha": 1, "fn": len}
    ns["bind_host"](clean)
    assert ns["check_host"](clean) is True
