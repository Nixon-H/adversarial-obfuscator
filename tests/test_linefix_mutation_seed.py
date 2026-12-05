"""LA-105 regression pins: the mutated bytecode container must not carry
the cleartext mutation seed."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_cleartext_seed_in_output():
    src = open(os.path.join(REPO, "vm", "__main__.py")).read()
    code = re.sub(r"#[^\n]*", "", src)
    assert '"seed": args.seed.hex()' not in code, \
        "cleartext seed in container — the original defect"


def test_fingerprint_replaces_seed():
    src = open(os.path.join(REPO, "vm", "__main__.py")).read()
    assert "seed_fingerprint" in src
    assert "sha256" in src


def test_opcode_map_metadata_preserved():
    """The operationally-needed decode metadata must survive — the fix
    removes only the reproduction input, not runtime-required tables."""
    src = open(os.path.join(REPO, "vm", "__main__.py")).read()
    assert "opcode_map" in src
