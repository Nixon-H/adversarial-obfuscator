"""LA-594/LA-598/LA-599 regression pins.

LA-594: CLI.md --write is atomic (temp sibling + os.replace, explicit
encoding) and help generation is locale/terminal pinned.
LA-598: embedded binaries are compressed exactly once — never twice for
a cosmetic printout — and raw binary copies are released promptly.
LA-599: documented default output path matches the implementation
(<repo>/native/payload.h, not ./payload.h).
"""

import inspect
import os
import zlib

import scripts.gen_cli_reference as gen
import scripts.generate_payload_h as gph


# ---------- LA-594 ----------

def test_write_path_is_atomic_and_encoding_explicit():
    src = inspect.getsource(gen.main)
    assert "os.replace" in src, "the write must land atomically via os.replace"
    assert 'CLI_DOC + ".tmp"' in src, (
        "a temporary sibling must carry the write before the replace"
    )
    assert 'encoding="utf-8"' in src, "explicit output encoding must survive"
    # ordering: the replace CALL must come after the temp-path assignment;
    # use exact code forms because the explanatory comment mentions both
    # "os.replace" and ".tmp" in prose.
    assert src.index('tmp_path = CLI_DOC + ".tmp"') < src.index("os.replace(tmp_path")


def test_write_produces_complete_document_and_no_temp_residue(tmp_path, monkeypatch):
    real_doc = open(gen.CLI_DOC, encoding="utf-8").read()
    fake_doc = tmp_path / "CLI.md"
    fake_doc.write_text(real_doc, encoding="utf-8")
    monkeypatch.setattr(gen, "CLI_DOC", str(fake_doc))
    rc = gen.main(["--write"])
    assert rc == 0, "positive control: --write succeeds on a current document"
    assert not (tmp_path / "CLI.md.tmp").exists(), (
        "no temporary file may be left behind after the atomic replace"
    )
    written = fake_doc.read_text(encoding="utf-8")
    assert gen.START in written and gen.END in written, (
        "the written document is complete, not truncated"
    )
    # a second --check on the written document must pass: write/check agree
    rc_check = gen.main(["--check"])
    assert rc_check == 0


def test_help_generation_pins_width_and_locale():
    src = inspect.getsource(gen._help_text)
    assert 'COLUMNS="80"' in src
    assert 'LC_ALL="C"' in src, (
        "the locale must be pinned so generation cannot differ across environments"
    )


# ---------- LA-598 ----------

def _make_inputs(tmp_path):
    payload = tmp_path / "obf.py"
    payload.write_bytes(b"print('hello')\n" * 4)
    dll = tmp_path / "python3.dll"
    dll.write_bytes(bytes(range(256)) * 8)
    exe = tmp_path / "rust.exe"
    exe.write_bytes(b"MZ" + bytes(range(256)) * 8)
    return payload, dll, exe


def test_each_binary_compressed_exactly_once(tmp_path, monkeypatch):
    payload, dll, exe = _make_inputs(tmp_path)
    out = tmp_path / "payload.h"
    calls = []
    real_compress = zlib.compress

    def spy(data, *a, **kw):
        calls.append(len(data))
        return real_compress(data, *a, **kw)

    monkeypatch.setattr(gph.zlib, "compress", spy)
    gph.generate_payload_h(
        obfuscated_py_path=str(payload),
        python_dll_path=str(dll),
        rust_exe_path=str(exe),
        output_path=str(out),
    )
    dll_len = len(dll.read_bytes())
    exe_len = len(exe.read_bytes())
    assert calls.count(dll_len) == 1, (
        f"the DLL must be compressed exactly once, saw {calls.count(dll_len)} "
        f"compressions of the {dll_len}-byte input"
    )
    assert calls.count(exe_len) == 1, (
        f"the Rust EXE must be compressed exactly once, saw {calls.count(exe_len)}"
    )


def test_embedded_lengths_match_single_compression(tmp_path):
    payload, dll, exe = _make_inputs(tmp_path)
    out = tmp_path / "payload.h"
    gph.generate_payload_h(
        obfuscated_py_path=str(payload),
        python_dll_path=str(dll),
        rust_exe_path=str(exe),
        output_path=str(out),
    )
    text = out.read_text(encoding="utf-8")
    dll_clen = len(zlib.compress(dll.read_bytes()))
    rust_clen = len(zlib.compress(exe.read_bytes()))
    assert f"NIXON_DLL_COMPRESSED_LEN = {dll_clen};" in text, (
        "positive control: the declared compressed length matches the one true compression"
    )
    assert f"NIXON_RUST_COMPRESSED_LEN = {rust_clen};" in text


def test_placeholder_path_positive_control(tmp_path):
    payload = tmp_path / "obf.py"
    payload.write_bytes(b"x = 1\n")
    out = tmp_path / "payload.h"
    result = gph.generate_payload_h(
        obfuscated_py_path=str(payload), output_path=str(out))
    assert result == str(out)
    text = out.read_text(encoding="utf-8")
    assert "NIXON_DLL_COMPRESSED_LEN = 0;" in text
    assert "NIXON_RUST_COMPRESSED_LEN = 0;" in text


# ---------- LA-599 ----------

def test_documented_default_matches_implementation():
    module_doc = gph.__doc__ or ""
    usage_line = next(ln for ln in module_doc.splitlines() if "--output PATH" in ln)
    assert "native/payload.h" in usage_line, (
        "the usage text must document the implemented default"
    )
    assert "./payload.h" not in usage_line

    src = inspect.getsource(gph.main)
    assert "./payload.h" not in src, (
        "the argparse help must not document a ./payload.h default"
    )
    assert "native/payload.h" in src


def test_implemented_default_is_repo_native_payload_h():
    expected = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(gph.__file__))),
        "native", "payload.h")
    gen_src = inspect.getsource(gph.generate_payload_h)
    assert '"native"' in gen_src and '"payload.h"' in gen_src, (
        "positive control: the implementation default is <repo>/native/payload.h"
    )
    assert os.path.normpath(expected).endswith(
        os.path.join("native", "payload.h"))
