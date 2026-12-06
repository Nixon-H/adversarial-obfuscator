"""LA-760: proof embedding is a real ELF section, not appended text.

The pre-fix appended `# __NIXON_PROOF_BEGIN__...` bytes to arbitrary
binaries -- never a section, corrupting structured/signed formats.
ELF binaries now receive a genuine SHT_PROGBITS .proof section;
PE/Mach-O refuse; text artifacts get an honestly-named trailer.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_elf_round_trip_and_structure(tmp_path):
    import json, shutil, subprocess
    from scripts.verifier.binary_reader import BinaryReader
    elf = tmp_path / "target"
    shutil.copy("/bin/true", str(elf))
    proof = json.dumps({"certificates": [], "k": "v"}).encode()
    BinaryReader().inject_proof_section(str(elf), proof)
    back = BinaryReader().extract_proof_section(str(elf))
    assert json.loads(back)["k"] == "v", "round-trip must be exact"
    r = subprocess.run(["readelf", "-S", str(elf)], capture_output=True, text=True)
    assert ".proof" in r.stdout, "a REAL section must appear in the section table"
    assert not r.stderr.strip(), "readelf must parse cleanly -- no corruption"


def test_embedded_elf_still_executes(tmp_path):
    import shutil, subprocess
    from scripts.verifier.binary_reader import BinaryReader
    elf = tmp_path / "target"
    shutil.copy("/bin/true", str(elf))
    BinaryReader().inject_proof_section(str(elf), b"{}")
    assert subprocess.run([str(elf)], capture_output=True).returncode == 0, \
        "the loader must still accept the binary"


def test_pe_macho_refuse(tmp_path):
    from scripts.verifier.binary_reader import BinaryReader
    pe = tmp_path / "pe.bin"
    pe.write_bytes(b"MZ" + b"\x00" * 200)
    try:
        BinaryReader().inject_proof_section(str(pe), b"{}")
        raise AssertionError("PE injection must refuse -- silent corruption was LA-760")
    except ValueError:
        pass


def test_text_artifact_trailer_honest(tmp_path):
    import json
    from scripts.verifier.binary_reader import BinaryReader
    t = tmp_path / "script.py"
    t.write_text("print(1)\n")
    proof = json.dumps({"certificates": []}).encode()
    BinaryReader().inject_proof_section(str(t), proof)
    back = BinaryReader().extract_proof_section(str(t))
    assert json.loads(back)["certificates"] == []
    assert "TRAILER" in t.read_text(), "honestly named, not a fake section"
