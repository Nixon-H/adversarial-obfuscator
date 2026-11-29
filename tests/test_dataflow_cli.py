"""Regression tests for the dataflow standalone CLI.

The CLI used to declare every subcommand flag twice: once in main()'s
subparsers and again in a second, private parser inside each handler that
re-parsed ``sys.argv[2:]``.  The namespace main() built was never read, the
two copies drifted, and the user-facing ``--help`` rendered main()'s bare
declarations -- ``split --help`` showed ``--parts`` with no help text at all
even though the hidden second parser documented it.

These tests pin the post-fix contract: one parse, the namespace consumed
directly, help text visible, and byte-identical transform output for a fixed
seed.
"""
import subprocess
import sys

import pytest

from obfuscator.dataflow import main

SEED_HEX = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"

SAMPLE = "key = 41\ny = key + 1\nresult = y * 2\n"


def _write_sample(tmp_path):
    src = tmp_path / "sample.py"
    src.write_text(SAMPLE)
    return src


def _exec_output(path):
    ns = {}
    exec(compile(path.read_text(), str(path), "exec"), ns)
    return ns


class TestEncodeSubcommand:
    def test_roundtrip_semantics_preserved(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "enc.py"
        main(["encode", str(src), "-o", str(out), "--vars", "key", "--seed", SEED_HEX])
        assert out.exists()
        ns = _exec_output(out)
        assert ns["result"] == 84  # (41 + 1) * 2

    def test_deterministic_for_fixed_seed(self, tmp_path):
        src = _write_sample(tmp_path)
        out1 = tmp_path / "enc1.py"
        out2 = tmp_path / "enc2.py"
        main(["encode", str(src), "-o", str(out1), "--vars", "key", "--seed", SEED_HEX])
        main(["encode", str(src), "-o", str(out2), "--vars", "key", "--seed", SEED_HEX])
        assert out1.read_bytes() == out2.read_bytes()

    def test_seed_changes_output(self, tmp_path):
        """--seed must reach the transform: different seeds, different encoding."""
        src = _write_sample(tmp_path)
        out1 = tmp_path / "enc1.py"
        out2 = tmp_path / "enc2.py"
        main(["encode", str(src), "-o", str(out1), "--vars", "key", "--seed", SEED_HEX])
        main(["encode", str(src), "-o", str(out2), "--vars", "key", "--seed", "ff" * 32])
        assert out1.read_bytes() != out2.read_bytes()
        # Both still compute the right answer.
        assert _exec_output(out1)["result"] == 84
        assert _exec_output(out2)["result"] == 84

    def test_missing_vars_rejected(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "enc.py"
        with pytest.raises(SystemExit) as excinfo:
            main(["encode", str(src), "-o", str(out)])
        assert excinfo.value.code == 2

    def test_invalid_seed_hex_rejected(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "enc.py"
        with pytest.raises(SystemExit) as excinfo:
            main(["encode", str(src), "-o", str(out), "--vars", "key", "--seed", "zz"])
        assert excinfo.value.code == 2


class TestSplitSubcommand:
    def test_roundtrip_semantics_preserved(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "split.py"
        main(["split", str(src), "-o", str(out), "--var", "key",
              "--parts", "3", "--seed", SEED_HEX])
        ns = _exec_output(out)
        assert ns["result"] == 84

    @pytest.mark.parametrize("parts", [2, 3, 4])
    def test_parts_reaches_transform(self, tmp_path, parts):
        """--parts must reach split_value: the output names N part variables."""
        src = _write_sample(tmp_path)
        out = tmp_path / "split.py"
        main(["split", str(src), "-o", str(out), "--var", "key",
              "--parts", str(parts), "--seed", SEED_HEX])
        text = out.read_text()
        for i in range(parts):
            assert f"key_part_{i}" in text
        assert f"key_part_{parts}" not in text
        assert _exec_output(out)["result"] == 84

    def test_deterministic_for_fixed_seed(self, tmp_path):
        src = _write_sample(tmp_path)
        out1 = tmp_path / "s1.py"
        out2 = tmp_path / "s2.py"
        argv_tail = [ "--var", "key", "--parts", "2", "--seed", SEED_HEX]
        main(["split", str(src), "-o", str(out1)] + argv_tail)
        main(["split", str(src), "-o", str(out2)] + argv_tail)
        assert out1.read_bytes() == out2.read_bytes()


class TestPipelineSubcommand:
    def test_affine_roundtrip(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "pipe.py"
        main(["pipeline", str(src), "-o", str(out), "--vars", "key",
              "--method", "affine", "--seed", SEED_HEX])
        assert _exec_output(out)["result"] == 84

    def test_split_method_uses_parts(self, tmp_path):
        """--method split --parts N must wire both flags into the pipeline."""
        src = _write_sample(tmp_path)
        out = tmp_path / "pipe.py"
        main(["pipeline", str(src), "-o", str(out), "--vars", "key",
              "--method", "split", "--parts", "3", "--seed", SEED_HEX])
        text = out.read_text()
        assert "key_part_2" in text
        assert _exec_output(out)["result"] == 84

    def test_mba_method_preserves_semantics(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "pipe.py"
        main(["pipeline", str(src), "-o", str(out), "--vars", "key",
              "--method", "mba", "--seed", SEED_HEX])
        assert _exec_output(out)["result"] == 84

    def test_vars_omitted_autodetects(self, tmp_path, capsys):
        """Without --vars the pipeline auto-detects sensitive names."""
        src = _write_sample(tmp_path)
        out = tmp_path / "pipe.py"
        main(["pipeline", str(src), "-o", str(out),
              "--method", "affine", "--seed", SEED_HEX])
        capsys.readouterr()
        # `key` matches the sensitive-keyword auto-detector, so it is encoded.
        assert "key_enc" in out.read_text()
        assert _exec_output(out)["result"] == 84


class TestHelpText:
    """The duplicated-parser drift hid the real help text from users."""

    def test_split_help_documents_parts(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["split", "--help"])
        assert excinfo.value.code == 0
        out = capsys.readouterr().out
        assert "Number of parts" in out

    def test_pipeline_help_documents_autodetect(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["pipeline", "--help"])
        assert excinfo.value.code == 0
        # argparse wraps help text at terminal width, so compare with
        # whitespace collapsed.
        flat = " ".join(capsys.readouterr().out.split())
        assert "auto-detect if omitted" in flat

    def test_encode_help_lists_every_flag(self, capsys):
        with pytest.raises(SystemExit):
            main(["encode", "--help"])
        out = capsys.readouterr().out
        for flag in ("--vars", "--seed", "--output"):
            assert flag in out

    def test_no_subcommand_prints_help(self, capsys):
        main([])
        out = capsys.readouterr().out
        assert "encode" in out and "split" in out and "pipeline" in out


class TestModuleEntrypoint:
    """End-to-end through ``python -m obfuscator.dataflow`` as documented."""

    def test_module_invocation_roundtrip(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "enc.py"
        proc = subprocess.run(
            [sys.executable, "-m", "obfuscator.dataflow", "encode",
             str(src), "-o", str(out), "--vars", "key", "--seed", SEED_HEX],
            capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert _exec_output(out)["result"] == 84

    def test_module_split_help_shows_parts_help(self):
        proc = subprocess.run(
            [sys.executable, "-m", "obfuscator.dataflow", "split", "--help"],
            capture_output=True, text=True)
        assert proc.returncode == 0
        assert "Number of parts" in proc.stdout

    def test_module_unknown_flag_rejected(self, tmp_path):
        src = _write_sample(tmp_path)
        out = tmp_path / "enc.py"
        proc = subprocess.run(
            [sys.executable, "-m", "obfuscator.dataflow", "encode",
             str(src), "-o", str(out), "--vars", "key", "--nonexistent-flag"],
            capture_output=True, text=True)
        assert proc.returncode == 2


def test_no_duplicate_parser_drift():
    """Structural regression: flags are declared exactly once per subcommand.

    The dead-double-parse bug was possible because each flag had two
    independent declarations.  Grep-level guard: the module contains a single
    argparse construction site per subcommand.
    """
    import inspect
    import obfuscator.dataflow as df
    src = inspect.getsource(df)
    # Handlers consume the namespace; they must not rebuild parsers.
    for handler in (df._cli_encode, df._cli_split, df._cli_pipeline):
        assert "ArgumentParser" not in inspect.getsource(handler)
    # Exactly three add_parser sites and exactly one parse_args call, all in
    # main(): a second hidden parse is how the flags died the first time.
    assert src.count("add_parser(") == 3
    assert src.count("parse_args(") == 1
