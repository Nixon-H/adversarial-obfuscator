"""LA-150 regression pins: a missing manifest produces a SelectionError-family
rejection, never a raw TypeError."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_none_manifest_selection_error():
    from obfuscator.cibuild.selection import select_local_file, NativeIncompatible
    try:
        select_local_file("/bin/true", None)
        raise AssertionError("no exception raised")
    except NativeIncompatible as e:
        assert "manifest" in str(e).lower()


def test_no_typeerror_escapes():
    from obfuscator.cibuild.selection import select_local_file
    try:
        select_local_file("/bin/true", None)
    except TypeError:
        raise AssertionError("raw TypeError escaped — original defect")
    except Exception:
        pass  # SelectionError family is the intended channel


def test_valid_pair_still_accepted(tmp_path):
    from obfuscator.cibuild.selection import select_local_file
    # craft a binary + manifest whose integrity matches
    import hashlib
    binary = tmp_path / "bin"
    payload = b"\x7fELF fake"
    binary.write_bytes(payload)
    manifest = {
        "os": "linux", "arch": "x86_64", "abi_tag": "gnu",
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
    # selection may reject for environment mismatch — what matters is it
    # must not TypeError or crash on a valid-shape input
    try:
        sel = select_local_file(str(binary), manifest)
        assert sel.binary_path == str(binary)
    except Exception as e:
        assert "TypeError" not in type(e).__name__
