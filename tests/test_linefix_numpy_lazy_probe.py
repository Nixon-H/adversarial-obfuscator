"""LA-203 regression pins: the numpy capability probe never runs at import —
no subprocess, no eager work — and swizzle output is unchanged. The surface
stays a static attribute: a lazy flag object that probes on first truthiness
evaluation and caches."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_import_does_not_probe():
    import subprocess
    code = (
        "import sys; sys.path.insert(0, %r);"
        "import obfuscator.core.utils as u;"
        "assert 'HAS_NUMPY' in u.__dict__, 'static surface broken';"
        "assert u.__dict__['HAS_NUMPY']._resolved is None, 'probe ran at import';"
        "print('lazy-ok')"
        % os.path.join(os.path.dirname(__file__), ".."))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert "lazy-ok" in r.stdout, r.stderr[-300:]


def test_truthiness_probes_and_caches():
    import obfuscator.core.utils as u
    flag = u.HAS_NUMPY
    v1 = bool(flag)
    assert isinstance(v1, bool)
    assert flag._resolved is not None
    assert bool(flag) is v1


def test_equality_coercion():
    import obfuscator.core.utils as u
    assert (u.HAS_NUMPY == True) == bool(u.HAS_NUMPY)
    assert (u.HAS_NUMPY == False) == (not bool(u.HAS_NUMPY))


def test_package_surface():
    import obfuscator.core as oc
    assert type(oc.HAS_NUMPY).__name__ == "_LazyNumpyFlag"


def test_swizzle_output_unchanged():
    from obfuscator.core.pipeline import swizzle_bytecode
    data, key = b"hello world, this is bytecode", b"KEY16"
    ref = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    assert swizzle_bytecode(data, key) == ref
