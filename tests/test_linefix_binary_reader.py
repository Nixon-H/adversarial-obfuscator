"""LA-1020/1021 regression pins: proof-injection and extraction integrity."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1020_reinjection_replaces(tmp_path):
    import json
    from scripts.verifier.binary_reader import BinaryReader
    art = tmp_path / "art.py"
    art.write_text("print(1)\n")
    chain = json.dumps({"certificates": [{"step": "a"}]}).encode()
    r = BinaryReader()
    r.inject_proof_section(str(art), chain)
    first = json.loads(r.extract_proof_section(str(art)).decode())["binary_hash"]
    r.inject_proof_section(str(art), chain)
    data = art.read_bytes()
    assert data.count(b"__NIXON_PROOF_TRAILER__") == 1
    second = json.loads(r.extract_proof_section(str(art)).decode())
    assert first == second["binary_hash"]


def test_la1021_strict_base64(tmp_path):
    from scripts.verifier.binary_reader import BinaryReader
    bad = tmp_path / "bad.py"
    bad.write_bytes(b"x\n# __NIXON_PROOF_TRAILER__:!!!bad!!!:__NIXON_PROOF_TRAILER_END__\n")
    try:
        BinaryReader().extract_proof_section(str(bad))
        assert False, "permissive decode got through"
    except ValueError:
        pass


def test_la1021_multiple_sections_rejected(tmp_path):
    import base64
    from scripts.verifier.binary_reader import BinaryReader
    dbl = tmp_path / "dbl.py"
    sec = b"# __NIXON_PROOF_TRAILER__:" + base64.b64encode(b"{}") + b":__NIXON_PROOF_TRAILER_END__\n"
    dbl.write_bytes(b"x\n" + sec + sec)
    try:
        BinaryReader().extract_proof_section(str(dbl))
        assert False, "ambiguous proof selected"
    except ValueError as e:
        assert "multiple proof trailer" in str(e)


def test_la1021_no_permissive_decode():
    src = open(ROOT + "/scripts/verifier/binary_reader.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "validate=True" in code
