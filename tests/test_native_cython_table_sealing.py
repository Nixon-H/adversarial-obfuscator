"""Regression tests for Cython 3.3 concatenated string-table sealing."""

import os
import shutil
import subprocess
import sys
import sysconfig

import pytest

from scripts.c_transform import transform_c


def _cythonize(tmp_path, source):
    pytest.importorskip("Cython")
    py = tmp_path / "payload.py"
    py.write_text(source, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "cython", "-3", "-X", "emit_code_comments=False", "payload.py"],
        cwd=str(tmp_path), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        pytest.skip("local cython cannot generate C: " + proc.stderr[-200:])
    return (tmp_path / "payload.c").read_text(encoding="utf-8")


def _compile_extension(tmp_path, c_source):
    gcc = shutil.which("gcc")
    if not gcc or sys.platform.startswith("win"):
        pytest.skip("ELF gcc smoke compile unavailable")
    c_path = tmp_path / "payload.c"
    c_path.write_text(c_source, encoding="utf-8")
    so_path = tmp_path / "payload.so"
    include = sysconfig.get_paths()["include"]
    proc = subprocess.run(
        [gcc, "-shared", "-O2", "-fPIC", "-std=c99", "-I", include,
         "-o", str(so_path), str(c_path)],
        capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, proc.stderr[-1000:]
    return so_path


def _import_result(so_path, env, cwd):
    runner = (
        "import importlib.util\n"
        f"path = {str(so_path)!r}\n"
        "spec = importlib.util.spec_from_file_location('payload', path)\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "try:\n"
        "    spec.loader.exec_module(mod)\n"
        "    print('IMPORT_OK')\n"
        "except Exception as exc:\n"
        "    print('IMPORT_ERROR:' + type(exc).__name__)\n"
    )
    return subprocess.run(
        [sys.executable, "-c", runner], cwd=str(cwd), env=env,
        capture_output=True, text=True, timeout=30)


def test_concatenated_cython_tables_are_aead_sealed_and_file_provisioned(tmp_path, monkeypatch):
    # Repeated strings force Cython 3.3 to emit all compression branches:
    # bz2/zlib/lzss cstring alternatives plus the uncompressed bytes fallback.
    lines = []
    for i in range(80):
        lines.append("x%d=%r" % (i, ("repeat-value-%02d-" % i) + "abcdefghijklmnopqrstuvwxyz" * 3))
    lines.append("print('TABLE_SMOKE', len(x0), len(x79))")
    generated = _cythonize(tmp_path, "\n".join(lines) + "\n")
    assert generated.count("static const char cstring[]") >= 1

    shard = "ab" * 32
    monkeypatch.setenv("NX_SEAL_SHARD", shard)
    result = transform_c(
        generated, b"t" * 32,
        string_key=b"K" * 32, string_key_env="NX_SEAL_SHARD",
        do_junk_functions=False, do_opaque_predicates=False,
        do_shuffle_locals=False, do_dead_blocks=False, do_mba=False)
    assert result.cython_tables_sealed >= 2
    assert "__nx_cystr_decrypt_inplace" in result.source
    assert "NX-CHACHA20-MAC-v1" not in result.source
    assert "repeat-value-00" not in result.source

    so_path = _compile_extension(tmp_path, result.source)
    base_env = {k: v for k, v in os.environ.items()
                if k not in ("NX_SEAL_SHARD", "NX_SEAL_SHARD_FILE")}
    missing = _import_result(so_path, dict(base_env), tmp_path)
    assert "IMPORT_ERROR:ValueError" in missing.stdout

    shard_file = tmp_path / "shard.hex"
    shard_file.write_text(shard + "\n", encoding="utf-8")
    file_env = dict(base_env)
    file_env["NX_SEAL_SHARD_FILE"] = str(shard_file)
    provisioned = _import_result(so_path, file_env, tmp_path)
    assert "IMPORT_OK" in provisioned.stdout
    assert "TABLE_SMOKE" in provisioned.stdout


def test_static_transform_does_not_leave_plaintext_compressed_table_bytes():
    fixture = (
        'static int __Pyx_InitConstants(void) {\n'
        '  {\n'
        '    #if (CYTHON_COMPRESS_STRINGS) == 1 /* compression: lzss */\n'
        'static const char cstring[] = "\\377?secret_api_name\\377fetch_ledger" "\\377more_bytes";\n'
        '    PyObject *data = __Pyx_DecompressString_LZSS(cstring, 31, 48);\n'
        '  }\n'
        '  return 0;\n'
        '}\n'
    )
    result = transform_c(
        fixture, b"q" * 32, string_key=b"Z" * 32,
        do_junk_functions=False, do_opaque_predicates=False,
        do_shuffle_locals=False, do_dead_blocks=False, do_mba=False)
    assert result.cython_tables_sealed == 1
    assert "secret_api_name" not in result.source
    assert "fetch_ledger" not in result.source
    assert "static char cstring[]" in result.source
