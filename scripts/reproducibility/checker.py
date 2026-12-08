"""
reproducibility/checker.py — Targeted reproducibility checks per artefact type (F178)

Purpose:
    Provides focused reproducibility check functions for individual result
    files, benchmarks, attack reports, proof certificates, and test results.
    Each check considers environment differences and content non-determinism.

Architectural Role:
    Targeted-check layer. Complements the bulk scorer by enabling per-artefact
    reproducibility verification, e.g. in CI/CD gates.

Security Relevance:
    Enables per-artefact gating: a benchmark that fails reproducibility can
    block a release, preventing non-deterministic results from entering
    audit trails.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Dict, List, Optional, Tuple

from .environment import snapshot_environment, compare_environments
from .scorer import ReproducibilityResult


def _hash_file(path: str) -> str:
    """Compute the SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_rebuild_equivalence(path_a: str, path_b: str) -> dict:
    """Compare two independently-built artifacts bitwise.

    LA-813: reproducibility MEANS independently rebuilt outputs match --
    hashing a single artifact and scanning it for the words 'random' or
    'time' never measured anything of the kind.  This is the genuine
    check: identical hashes are reproducible, differing hashes are not,
    with byte-level diff position as diagnostic evidence.
    """
    if not (os.path.isfile(path_a) and os.path.isfile(path_b)):
        return {"reproducible": None, "error": "missing artifact(s)",
                "basis": "two_build_comparison"}
    ha = _hash_file(path_a)
    hb = _hash_file(path_b)
    if ha == hb:
        return {"reproducible": True, "hash": ha,
                "basis": "two_build_comparison"}
    first_diff = None
    with open(path_a, "rb") as fa, open(path_b, "rb") as fb:
        ba = fa.read(1 << 20)
        bb = fb.read(1 << 20)
    for i, (x, y) in enumerate(zip(ba, bb)):
        if x != y:
            first_diff = i
            break
    return {"reproducible": False, "hash_a": ha, "hash_b": hb,
            "first_diff_offset": first_diff,
            "size_match": len(ba) == len(bb),
            "basis": "two_build_comparison"}


def check_result_reproducibility(
    artifact_path: str,
    original_env: Optional[Dict[str, str]] = None,
) -> ReproducibilityResult:
    """Check reproducibility of a single artefact: hash, classify, compare environments, score."""
    current_env = snapshot_environment()
    env = original_env or current_env

    if not os.path.isfile(artifact_path):
        return ReproducibilityResult(
            artifact_type="unknown",
            artifact_path=artifact_path,
            content_hash="",
            metadata_hash="",
            environment_snapshot=env,
            reproducibility_score=0.0,
            notes=["Artifact file not found"],
        )

    content_hash = _hash_file(artifact_path)
    # LA-813: hashing ONE artifact proves nothing about reproducibility --
    # that requires comparing independent rebuilds (see
    # verify_rebuild_equivalence).  What follows is indirect determinism
    # evidence only, and the score is honestly capped to reflect it.
    try:
        stat = os.stat(artifact_path)
        meta_str = f"{stat.st_size}:{stat.st_mode}"
        metadata_hash = hashlib.sha256(meta_str.encode()).hexdigest()
    except OSError:
        metadata_hash = hashlib.sha256(b"unknown").hexdigest()

    artifact_type = _classify_type(artifact_path)
    score, notes = _compute_check_score(artifact_path, original_env, current_env)
    if score > 50.0:
        notes.append("LA-813: capped at 50 -- no rebuild comparison performed")
        score = 50.0

    return ReproducibilityResult(
        artifact_type=artifact_type,
        artifact_path=os.path.abspath(artifact_path),
        content_hash=content_hash,
        metadata_hash=metadata_hash,
        environment_snapshot=env,
        reproducibility_score=score,
        notes=notes,
    )


def _classify_type(path: str) -> str:
    """Classify an artefact type by filename (benchmark, attack, proof, test)."""
    bname = os.path.basename(path).lower()
    if "benchmark" in bname or "bench" in bname:
        return "benchmark"
    if "attack" in bname:
        return "attack"
    if "proof" in bname or "certificate" in bname:
        return "proof"
    if "test" in bname:
        return "test"
    if path.endswith(".ir"):
        return "proof"
    return "benchmark"


def _compute_check_score(
    path: str,
    original_env: Optional[Dict[str, str]],
    current_env: Dict[str, str],
) -> Tuple[float, List[str]]:
    """Compute a reproducibility score by comparing environments and checking file content for non-determinism."""
    notes: List[str] = []
    score = 100.0

    if original_env is not None:
        identical, diffs = compare_environments(original_env, current_env)
        if not identical:
            diff_keys = ", ".join(list(diffs.keys())[:5])
            notes.append(f"Environment differs: {diff_keys}")
            penalty = min(len(diffs) * 10.0, 60.0)
            score -= penalty
        else:
            notes.append("Environment identical")

    # LA-814: the pre-fix penalised byte substrings "random"/"time"
    # anywhere in the first 4096 bytes -- fixed strings, comments, and
    # identifiers containing those bytes triggered large penalties
    # while real nondeterminism past the cutoff was missed entirely.
    # Python artifacts are now AST-analysed for ACTUAL nondeterminism
    # sources: calls into random/secrets/time modules.  Non-parseable
    # (binary/packed) artifacts cannot be analysed this way at all and
    # are honestly reported as unverified rather than substring-guessed.
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        notes.append("Cannot read file content")
        score -= 30.0
        return round(max(0.0, min(100.0, score)), 1), notes

    import ast as _ast
    try:
        tree = _ast.parse(raw.decode("utf-8", errors="strict"))
    except (SyntaxError, UnicodeDecodeError, ValueError):
        notes.append(
            "LA-814: content is not parseable Python -- nondeterminism "
            "analysis not applicable, no substring penalty applied"
        )
        score = max(0.0, min(100.0, score))
        return round(score, 1), notes

    nondeterminism_calls = []
    time_calls = []
    for node in _ast.walk(tree):
        if not isinstance(node, _ast.Call):
            continue
        func = node.func
        dotted = ""
        parts = []
        while isinstance(func, _ast.Attribute):
            parts.append(func.attr)
            func = func.value
        if isinstance(func, _ast.Name):
            parts.append(func.id)
        dotted = ".".join(reversed(parts))
        if dotted.startswith(("random.", "secrets.", "os.urandom", "uuid.")):
            nondeterminism_calls.append(f"{dotted} line {getattr(node, 'lineno', '?')}")
        elif dotted.startswith(("time.time", "time.perf_counter", "time.monotonic", "datetime.datetime.now", "datetime.date.today")):
            time_calls.append(f"{dotted} line {getattr(node, 'lineno', '?')}")
    if nondeterminism_calls:
        notes.append(
            "AST-verified nondeterministic generation: "
            + "; ".join(nondeterminism_calls[:3])
        )
        score -= 40.0
    if time_calls:
        notes.append(
            "AST-verified time-dependent generation: "
            + "; ".join(time_calls[:3])
        )
        score -= 20.0

    score = max(0.0, min(100.0, score))
    return round(score, 1), notes


def check_benchmark_reproducibility(
    benchmark_file: str,
    original_env: Optional[Dict[str, str]] = None,
) -> ReproducibilityResult:
    """Check reproducibility of a benchmark result file (delegates to check_result_reproducibility)."""
    return check_result_reproducibility(benchmark_file, original_env)


def check_attack_reproducibility(
    attack_report: str,
    original_env: Optional[Dict[str, str]] = None,
) -> ReproducibilityResult:
    """Check reproducibility of an attack report: also checks for seed (bonus) and timestamp (penalty) fields."""
    if not os.path.isfile(attack_report):
        return ReproducibilityResult(
            artifact_type="attack",
            artifact_path=attack_report,
            content_hash="",
            metadata_hash="",
            environment_snapshot=snapshot_environment(),
            reproducibility_score=0.0,
            notes=["Attack report file not found"],
        )

    result = check_result_reproducibility(attack_report, original_env)
    try:
        with open(attack_report, encoding="utf-8") as f:
            data = json.load(f)
        if "seed" in data:
            result.notes.append("Contains seed — deterministic replay possible")
            result.reproducibility_score = min(100.0, result.reproducibility_score + 10.0)
        if "timestamp" in data:
            result.notes.append("Contains timestamp — may differ across runs")
            result.reproducibility_score = max(0.0, result.reproducibility_score - 10.0)
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass

    return result


def check_proof_reproducibility(
    proof_file: str,
    original_env: Optional[Dict[str, str]] = None,
) -> ReproducibilityResult:
    """Check reproducibility of a proof certificate (delegates to check_result_reproducibility)."""
    return check_result_reproducibility(proof_file, original_env)


def check_test_reproducibility(
    test_results: str,
    original_env: Optional[Dict[str, str]] = None,
) -> ReproducibilityResult:
    """Check reproducibility of test results: also checks empty files and pass/fail counts."""
    if not os.path.isfile(test_results):
        return ReproducibilityResult(
            artifact_type="test",
            artifact_path=test_results,
            content_hash="",
            metadata_hash="",
            environment_snapshot=snapshot_environment(),
            reproducibility_score=0.0,
            notes=["Test results file not found"],
        )

    result = check_result_reproducibility(test_results, original_env)

    try:
        stat = os.stat(test_results)
        if stat.st_size == 0:
            result.notes.append("Empty test results — scores 0")
            result.reproducibility_score = 0.0
    except OSError:
        pass

    try:
        import re as _re
        with open(test_results, encoding="utf-8") as f:
            content = f.read()
        # LA-815: the pre-fix counted raw substrings anywhere in the file --
        # "ok" inside "broken", "error" inside prose, and repeated log
        # fragments all distorted the pass rate.  Results are now extracted
        # structurally: the numeric pytest-style summary line when present,
        # otherwise line-terminal whole-word status tokens only.
        passed = 0
        failed = 0
        summary = _re.search(
            r"(?m)^=+\s+(.+?)\s+in\s+[\d.]+s(?:\s+\(.+?\))?\s*=+\s*$",
            content)
        if summary is not None:
            text = summary.group(1)
            passed = sum(int(n) for n in _re.findall(r"(\d+)\s+passed", text))
            failed = (
                sum(int(n) for n in _re.findall(r"(\d+)\s+failed", text))
                + sum(int(n) for n in _re.findall(r"(\d+)\s+errors?", text)))
        else:
            for line in content.splitlines():
                tokens = line.split()
                if len(tokens) < 2:
                    continue
                # exact bare tokens only -- a trailing period or any
                # punctuation means prose, not a test status line.
                last = tokens[-1]
                if last in ("PASS", "PASSED"):
                    passed += 1
                elif last in ("FAIL", "FAILED"):
                    failed += 1
                elif tokens[0] == "ok" and tokens[1].isdigit():
                    passed += 1  # TAP: "ok 3 - description"
                elif tokens[0] == "not" and tokens[1] == "ok":
                    failed += 1  # TAP: "not ok 4 - description"
        total = passed + failed
        if total > 0:
            result.notes.append(f"{passed}/{total} tests passed")
            if failed > 0:
                result.reproducibility_score = max(0.0, result.reproducibility_score - (failed / total) * 30.0)
    except (UnicodeDecodeError, OSError):
        pass

    return result
