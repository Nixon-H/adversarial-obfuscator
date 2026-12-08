"""Op-count truth lock (verified-140 audit; was 141 before str.decode was
removed — Python 3 has no str.decode, only bytes.decode).

The "140 lowered operations" claim is now TRUE and enforced here:

- 20 families, 148 registry entries (147 unique names)
- 139 callable ops + 8 AST node-kind markers (BinOp, Compare, BoolOp,
  Not, Subscript, JoinedStr, FormattedValue, AugAssign — Phase-2 only,
  no runtime function yet)
- 140 native kernel ops (NATIVE_OPS): the 139 callable ops + fuse dispatch
- Every kernel op routes at least one real call site through the kernel
  (behavioral parity locked by tests/test_lowering_parity_141.py — file
  name kept for stable references; content asserts 140); the
  original 51 op names/shapes are untouched.

Python 3.10 compatible: stdlib only, no match statements.
"""
import ast
import os
import re
import subprocess

from obfuscator import lowering
from obfuscator.kernel_gen import NATIVE_OPS
import obfuscator.lowering_shim as shim

NODE_KINDS = frozenset({
    "BinOp", "Compare", "BoolOp", "Not",
    "Subscript", "JoinedStr", "FormattedValue", "AugAssign",
})

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The original 51 kernel entries (order-independent): additive growth
# must never rename, drop, or reshape these. ("str.decode" was removed
# outright per audit: Python 3 has no str.decode — only bytes.decode —
# so it was never a real op, just a misroute hazard.)
ORIGINAL_OPS = frozenset({
    "print", "input", "open",
    "int", "float", "str", "bool", "chr", "ord", "hex", "oct", "bin",
    "abs", "round", "len",
    "str.join", "str.split", "str.format", "str.encode",
    "str.upper", "str.lower",
    "list", "tuple", "dict", "set", "frozenset", "sorted", "reversed",
    "enumerate", "zip",
    "getattr", "setattr", "hasattr", "isinstance", "issubclass",
    "callable", "id", "hash",
    "iter", "next", "repr", "bytes",
    "map", "filter", "any", "all", "sum", "min", "max",
    "__import__", "fuse",
})


def test_registry_counts():
    assert len(lowering.FAMILIES) == 20
    total = sum(len(info["ops"]) for info in lowering.FAMILIES.values())
    assert total == 148
    unique = {op for info in lowering.FAMILIES.values() for op in info["ops"]}
    assert len(unique) == 147
    assert (unique & NODE_KINDS) == NODE_KINDS  # all 8 node-kind markers
    assert len(unique - NODE_KINDS) == 139  # callable ops


def test_native_kernel_counts():
    assert len(NATIVE_OPS) == 140
    assert len(set(NATIVE_OPS)) == 140  # no duplicate entries
    callable_ops = (
        {op for info in lowering.FAMILIES.values() for op in info["ops"]}
        - NODE_KINDS
    )
    assert set(NATIVE_OPS) - {"fuse"} == callable_ops


def test_original_51_untouched():
    assert ORIGINAL_OPS <= set(NATIVE_OPS)
    for op in ORIGINAL_OPS - {"fuse"}:
        fam_hit = [n for n, i in lowering.FAMILIES.items()
                   if op in i["ops"]]
        assert fam_hit, op
        assert hasattr(shim, "_nxk_" + op.replace(".", "_")), op


def test_shim_kernel_parity():
    shim_names = {n for n in dir(shim) if n.startswith("_nxk_")}
    native_tokens = {"_nxk_" + op.replace(".", "_") for op in NATIVE_OPS}
    assert shim_names == native_tokens
    assert len(shim_names) == 140


def test_truth_lock_executes_every_kernel_op():
    """LA-1422: the count lock itself executes the 139 callable ops.

    Hard-coded counts cannot distinguish a real kernel registry from a list
    of names.  This lock runs the shared behavioral checker for every parity
    case in-process; ``fuse`` is dispatch machinery rather than a callable
    builtin op and its routing is covered by the same parity module's token
    assertions.  Any broken helper, missing case, or semantic mismatch fails
    here even if all counts remain perfectly stable.
    """
    import pytest
    from tests.test_lowering_parity_141 import CASES, CASE_OPS, check_op_parity

    assert set(CASE_OPS) == set(NATIVE_OPS) - {"fuse"}
    for op, setup, expr in CASES:
        patcher = pytest.MonkeyPatch()
        try:
            check_op_parity(op, setup, expr, patcher)
        finally:
            patcher.undo()


def test_design_doc_states_verified_140():
    path = os.path.join(REPO_ROOT, "obfuscator", "lowering_DESIGN.md")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "verified-140" in text.lower() or "verified 140" in text.lower()
    assert "140" in text
    # No stale debunk framing may survive.
    for line in text.splitlines():
        low = line.lower()
        if "141" in line and ("debunk" in low or "does not match" in low
                              or "unverified" in low):
            raise AssertionError(line)


def _is_ignored(path):
    """True when git ignores *path* (a build leftover, not source)."""
    try:
        rel = os.path.relpath(path, REPO_ROOT)
    except ValueError:
        return False
    if rel.startswith(".."):
        return False
    try:
        out = subprocess.run(["git", "-C", REPO_ROOT, "check-ignore", "-q", rel],
                             capture_output=True, timeout=30)
        return out.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def test_no_bare_141_claim_in_code():
    # Only archive fixtures, generated build outputs, and test fixture
    # data may contain the digits 141; live code + user docs must frame
    # it as the verified count (or vendor/unverified for history).
    # File-path mentions (tests/...parity_141.py) are self-referential,
    # not claims, and are also allowed.
    # "h0h5-results" holds generated transfer-experiment artifacts: their
    # CFI constants are random integers, so the digits "141" appear by
    # coincidence (e.g. 314182922) — not as an op-count claim.
    bad = []
    skip_dirs = {"archive", "build", "ci-artifacts", ".git", ".opencode", ".mypy_cache",
                 ".pytest_cache", "__pycache__", "h0h5-results",
                 # Committed generated artefacts (the portable fixture): their
                 # MORPH_MAP and seed constants are random, so "141" appears by
                 # coincidence inside a hex string. Generated output is not a
                 # claim, exactly like build/.
                 "fixtures",
                 # Vendored third-party code for the external corpus: its
                 # constants are not this project's claims. recipes.py's
                 # Miller-Rabin base 4759123141 contains the digits by accident.
                 # re-bench/ is generated adversarial-benchmark evidence: embedded
                 # artefact literals can contain these digits by coincidence and
                 # are not implementation claims.
                 "re-bench",
                 # docs/research holds generated experiment corpora (for example
                 # full_source.py dumps of obfuscated artefacts). Their random
                 # constants can contain 141 by coincidence; they are not
                 # claim-bearing source. This must be skipped by path because
                 # container builds have no .git for _is_ignored() to consult.
                 "research",
                 }
    skip_files = {"test_opcount_truth.py", "test_multi_func.py",
                  "test_lowering_parity_141.py",
                  # The working log quotes verification digests (e.g. sha256
                  # fragments); "141" appears inside hex by coincidence,
                  # never as an op-count claim.
                  "mistral.md"}
    # The claim lock governs version-controlled source and docs, not arbitrary
    # untracked scratch/build artefacts a concurrent experiment happened to
    # leave in the worktree (for example generated sched_k*.py payloads).  In
    # a VCS-less source export there is no tracked inventory, so fall back to
    # the filesystem walk below.
    tracked = None
    try:
        out = subprocess.run(["git", "-C", REPO_ROOT, "ls-files", "-z"],
                             capture_output=True, timeout=30)
        if out.returncode == 0:
            tracked = {os.path.join(REPO_ROOT, rel)
                       for rel in out.stdout.decode("utf-8", "surrogateescape").split("\0") if rel}
    except (OSError, subprocess.SubprocessError):
        tracked = None
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fn in files:
            if not (fn.endswith(".py") or fn.endswith(".md")):
                continue
            if fn in skip_files or ".decoy.py" in fn or "attention_poison" in fn:
                continue
            # Vendored third-party code for the external corpus: its constants
            # are not this project's claims. recipes.py's Miller-Rabin base
            # 4759123141 contains the digits by accident.
            _vendored = os.path.join(root, fn)
            if any(os.sep + os.path.join("corpus", part) in _vendored
                   for part in ("external", "bulk", "pkg")):
                continue
            p = os.path.join(root, fn)
            if tracked is not None and p not in tracked:
                continue
            # audit/ holds dated audit notes: line numbers such as jit.rs:141
            # are locations, not op-count claims about the current source.
            if os.sep + "audit" + os.sep in p:
                continue
            # docs/research/ai-layer-bench-*/[a-z]*.py files are generated
            # per-arm benchmark artefacts (the same classification .gitignore
            # uses), not live implementation claims.  Match them explicitly:
            # a VCS-less Docker context cannot use `git check-ignore`.
            _rel = os.path.relpath(p, REPO_ROOT).replace(os.sep, "/")
            if re.match(r"docs/research/ai-layer-bench-[^/]+/[a-z][^/]*\.py$", _rel):
                continue
            # Git-ignored files are build leftovers, not source: a failed
            # build used to leave its staging file in the repository root,
            # and the check is about the SOURCE, not about whatever a
            # half-finished build left behind.
            if _is_ignored(p):
                continue
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    src = f.read()
            except OSError:
                continue
            for i, line in enumerate(src.splitlines(), 1):
                s = line.strip()
                if s.startswith("#") or s.startswith("//"):
                    continue
                # A DOI can contain the digits by accident: "141" appears
                # inside 10.3390/app14125056.  That is a citation, not an
                # op-count claim, so strip DOIs before looking.
                _nodoiline = re.sub(r"10\.\d{4,}/[^\s)\]}]*", "<DOI>", line)
                # LA-141 is an audit-finding identifier, not a claim that the
                # lowering kernel has 141 operations.  Strip audit identifiers
                # before evaluating the numeric claim surface.
                _nodoiline = re.sub(r"\bLA-\d+\b", "<AUDIT-ID>", _nodoiline)
                # STANDALONE 141 ONLY. A substring test matches any number
                # containing those digits: measured 2026-11-19, a report line
                # reading "time_to_recovery_s: 22.141" was flagged as an
                # op-count claim because "141" occurs inside the float. The
                # guard must match the CLAIM, which is 141 as a whole number.
                # Hex letters flank it too: sha256 fragments such as
                # d32e3e141f3db162 carry the digits by coincidence (the
                # mistral.md exemption below documented exactly this case;
                # when that log merged into AUDIT-HISTORY.md the exemption
                # no longer covered the content, so the lookarounds now
                # exclude hex-digit contexts in every file).
                if re.search(r"(?<![\d.a-fA-F])141(?![\d.a-fA-F])", _nodoiline):
                    # Allowed only if framed as vendor/unverified history,
                    # as the verified count, or as a file-path reference
                    # to the parity test module itself.
                    low = line.lower()
                    if ("vendor" in low or "unverif" in low
                            or "verified" in low or "verif" in low
                            or "test_lowering_parity_141" in line
                            or "test_opcount_truth" in line
                            # CPU-silicon model numbers are a different
                            # domain entirely: 140/141/142 are Tiger Lake
                            # CPUID models, not an op-count claim. Same
                            # exemption class as the DOI/hex guards above.
                            or "cpuid" in low or "silicon" in low
                            or "tiger lake" in low or "raptor lake" in low):
                        continue
                    bad.append("%s:%d: %s" % (p, i, line.strip()[:120]))
    assert not bad, bad


def test_touched_files_parse_on_310():
    for rel in ("obfuscator/lowering.py", "obfuscator/lowering_shim.py",
                "obfuscator/kernel_gen.py",
                "tests/test_lowering_parity_141.py"):
        path = os.path.join(REPO_ROOT, rel)
        with open(path, encoding="utf-8") as f:
            src = f.read()
        ast.parse(src, feature_version=(3, 10))
    import obfuscator.kernel_gen  # noqa: F401
    import obfuscator.lowering  # noqa: F401
    assert True
