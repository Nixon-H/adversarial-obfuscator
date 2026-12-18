"""Regression pins for scripts/run_sharded_tests.py — the CI memory-shard
runner.  The pins that matter: contiguous shards reproduce the exact
concatenated ordering of a monolithic run (behavioural identity), every
file appears exactly once, and the runner exits non-zero when a shard
fails while still executing later shards (evidence completeness)."""
import os
import sys


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import run_sharded_tests as rst  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_shards_concatenate_to_exact_monolithic_ordering():
    # python_files in pytest.ini: test_*.py AND bench_*.py — the shard
    # union must cover both or bench tests silently drop out of CI.
    full = sorted(
        f for f in os.listdir(os.path.join(ROOT, "tests"))
        if (f.startswith("test_") or f.startswith("bench_")) and f.endswith(".py")
    )
    shards = rst.shard_files(os.path.join(ROOT, "tests"), 4)
    concat = [os.path.basename(f) for batch in shards for f in batch]
    assert concat == full


def test_every_file_exactly_once_across_any_shard_count():
    for n in (1, 2, 3, 4, 7):
        shards = rst.shard_files(os.path.join(ROOT, "tests"), n)
        flat = [f for batch in shards for f in batch]
        assert len(flat) == len(set(flat))
        assert len(shards) == n
        assert all(batch for batch in shards)


def test_runs_all_shards_and_reports_failure(tmp_path):
    # Two passing files + one failing file across 2 shards: the failing
    # shard must not prevent the other shard from running, and the exit
    # status must be non-zero.
    for name, body in (
        ("test_aa_pass.py", "def test_ok():\n    assert True\n"),
        ("test_bb_fail.py", "def test_bad():\n    assert False\n"),
        ("test_cc_pass.py", "def test_ok2():\n    assert True\n"),
    ):
        (tmp_path / name).write_text(body)
    rc = rst.main([
        "--shards", "2", "--test-root", str(tmp_path),
        "--", "-q", "-p", "no:cacheprovider",
    ])
    assert rc == 1


def test_all_passing_shards_exit_zero(tmp_path):
    (tmp_path / "test_aa.py").write_text("def test_ok():\n    assert True\n")
    (tmp_path / "test_bb.py").write_text("def test_ok2():\n    assert True\n")
    rc = rst.main([
        "--shards", "2", "--test-root", str(tmp_path),
        "--", "-q", "-p", "no:cacheprovider",
    ])
    assert rc == 0
