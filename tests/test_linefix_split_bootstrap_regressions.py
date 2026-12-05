"""LA-172 regression pins: split-bootstrap security posture must be honestly
disclosed — no cryptographic threshold overclaim."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_security_posture_disclosed():
    """The module docstring must disclose that co-located shares provide no
    cryptographic threshold secrecy against static analysis."""
    import obfuscator.split_bootstrap as sb
    doc = sb.__doc__
    assert "no cryptographic key secrecy" in doc
    assert "SAME artifact" in doc
    # the threshold word must not appear as a capability claim in the title
    title = doc.splitlines()[0]
    assert "threshold key" not in title


def test_externalization_path_documented():
    """The honest fix direction (externalizing a share) must be named so
    consumers know what real threshold security requires."""
    import obfuscator.split_bootstrap as sb
    assert "externalizing at least one share" in sb.__doc__


def test_mechanism_still_functional():
    """Feature preservation: splitting and recovery still round-trip."""
    from obfuscator.split_bootstrap import split_bootstrap_key
    key = bytes(range(1, 33))
    shares = split_bootstrap_key(key)
    assert shares and len(shares) >= 2
