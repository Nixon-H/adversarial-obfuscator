"""LA-430 regression pins: multiprocess watermark custody is real storage,
not an echo of caller-owned share objects."""

import ast
import copy
import os
import stat

import pytest

from scripts.distributed.dist_watermark import DistributedWatermark

WM = b"NixonCorp distributed watermark custody regression" * 2
SECRET = b"w" * 32


def _distributed(mode="multiprocess", shares=4):
    dw = DistributedWatermark(watermark_secret=SECRET, mode=mode)
    return dw, dw.shard_and_distribute(WM, shares)


def _sole_distribution(dw):
    assert len(dw._distributions) == 1
    return next(iter(dw._distributions.values()))


def test_process_custody_roundtrip_positive_control():
    with DistributedWatermark(watermark_secret=SECRET, mode="multiprocess") as dw:
        shares = dw.shard_and_distribute(WM, 4)
        assert all(s.distribution_id for s in shares)
        assert dw.extract_full(shares) == WM, "ordinary in-memory extraction must remain valid"
        assert dw.extract_multiprocess(shares) == WM, "custody-backed extraction must round-trip"
        report = dw.get_last_recovery_report()
        assert report["shares_recovered"] == 4
        assert report["shares_required"] == 4
        assert report["storage_errors"] == []
        assert report["reconstruction"] == "recovered"
        assert "not network distribution" in report["security_boundary"]


def test_distribution_returns_recovered_custody_copies_not_original_objects():
    dw = DistributedWatermark(watermark_secret=SECRET, mode="multiprocess")
    try:
        originals = dw.shard_watermark(WM, 3)
        dw.shard_watermark = lambda _wm, _n: originals
        returned = dw.shard_and_distribute(WM, 3)
        assert len(returned) == len(originals)
        assert all(recovered is not original for recovered, original in zip(returned, originals))
    finally:
        dw.close()


def test_custody_files_are_independent_validated_copies():
    with DistributedWatermark(watermark_secret=SECRET, mode="multiprocess") as dw:
        shares = dw.shard_and_distribute(WM, 4)
        dist = _sole_distribution(dw)
        records = dist["records"]
        assert len(records) == 4
        assert len({r["worker_pid"] for r in records}) == 4, "each share must be written by its worker"
        by_id = {s.share_id: s for s in shares}
        for record in records:
            path = record["path"]
            assert os.path.dirname(path) == dist["storage_dir"]
            assert stat.S_IMODE(os.stat(dist["storage_dir"]).st_mode) == 0o700
            assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
            with open(path, "rb") as fh:
                stored = fh.read()
            assert stored == by_id[record["share_id"]].serialize()
            assert len(stored) == record["size"]


def test_tampered_caller_copies_are_ignored_and_custody_is_used():
    with DistributedWatermark(watermark_secret=SECRET, mode="multiprocess") as dw:
        shares = dw.shard_and_distribute(WM, 4)
        tampered = []
        for share in shares:
            bad = copy.copy(share)
            bad.data = b"X" * len(share.data)
            bad.checksum = b"Y" * len(share.checksum)
            tampered.append(bad)
        assert dw.extract_full(tampered) is None, "the tampered in-memory copies really are invalid"
        assert dw.extract_multiprocess(tampered) == WM, (
            "multiprocess extraction must recover the independent custody copies, not echo the caller's objects"
        )
        report = dw.get_last_recovery_report()
        assert report["shares_recovered"] == 4
        assert report["reconstruction"] == "recovered"


def test_undistributed_caller_shares_are_rejected_instead_of_echoed():
    dw = DistributedWatermark(watermark_secret=SECRET, mode="simulation")
    shares = dw.shard_watermark(WM, 3)
    dw.mode = "multiprocess"
    with pytest.raises(RuntimeError, match="refusing to echo caller-supplied shares"):
        dw.extract_multiprocess(shares)


def test_corrupt_custody_copy_is_detected_and_not_reconstructed():
    dw, shares = _distributed(shares=3)
    try:
        dist = _sole_distribution(dw)
        victim = dist["records"][0]
        with open(victim["path"], "r+b") as fh:
            fh.write(b"corrupt-custody")
        assert dw.extract_multiprocess(shares) is None
        report = dw.get_last_recovery_report()
        assert report["shares_recovered"] == 2
        assert len(report["storage_errors"]) == 1
        assert report["reconstruction"] == "insufficient_valid_custody"
    finally:
        dw.close()


def test_close_distribution_removes_private_storage():
    dw, shares = _distributed(shares=3)
    distribution_id = shares[0].distribution_id
    dist = _sole_distribution(dw)
    storage_dir = dist["storage_dir"]
    assert os.path.isdir(storage_dir)
    assert dw.close_distribution(distribution_id) is True
    assert not os.path.exists(storage_dir)
    assert dw.close_distribution(distribution_id) is False


def test_build_multiprocess_validation_uses_custody_recovery_path():
    src = open("scripts/build.py", encoding="utf-8").read()
    watermark_region = src[src.index("# Item 117: Distributed Watermarking"):src.index("# Item 118: Distributed Diversity Pools")]
    assert "_rec = dw.extract_multiprocess(shares)" in watermark_region
    assert watermark_region.index('if opts.distributed_mode == "multiprocess":') < watermark_region.index(
        "_rec = dw.extract_from_shares(shares)")
    assert "dw.close()" in watermark_region, "build validation must not leak live custody directories"


def test_no_echo_worker_calls_remain_in_live_code():
    source = open("scripts/distributed/dist_watermark.py", encoding="utf-8").read()
    tree = ast.parse(source)

    worker = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_watermark_holder")
    for node in ast.walk(worker):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "put":
            assert not (
                node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "share"
            ), "the holder worker must attest metadata, not put the share object itself on the queue"

    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DistributedWatermark")
    extract = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "extract_multiprocess")
    for node in ast.walk(extract):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr != "Process", "extraction must not spawn new echo workers"
