"""LA-261 regression pins: crypto-binding must chain the protected
artifact content, not the pre-obfuscation plaintext."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_chain_binds_obfuscated_intermediate():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    # the exact vulnerable shape — original payload feeding the fragment
    # chain — must be gone from the tree.
    vulnerable = ('payload_path = opts.payload\n'
                  '            with open(payload_path, "rb") as f:\n'
                  '                data = f.read()\n'
                  '            chunk_size = max(32, len(data) // 4)')
    assert vulnerable not in src
    assert "payload_path = obfuscated_output" in src


def test_missing_protected_form_fails_closed():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "refusing to" in src and "chain pre-obfuscation plaintext" in src


def test_chained_artifact_roundtrip_behavioral():
    # behavioral: whatever bytes are handed in are what decrypt+exec --
    # so the input selection is the only honesty boundary.
    import tempfile
    from scripts.binding.chain_bootstrap import build_chained_artifact
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "chained.py")
        meta = build_chained_artifact(b"print('bound-content')\n", out)
        assert meta["fragments"] >= 1
        assert os.path.isfile(out)
        body = open(out, "rb").read()
        # the plaintext content must NOT appear verbatim in the artifact
        assert b"bound-content" not in body
