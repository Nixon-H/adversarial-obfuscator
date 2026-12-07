"""
independent_review/reviewer.py

# TWIN AUDITORS (different scopes, do not merge): scripts/self_check/
# reviewer.py (in-pipeline ten-category gate, F180) and scripts/
# claim_verifier/verifier.py (per-claim evidence scoring, F172).

Purpose:
Provides an INTERNAL self-review cross-check that examines the build pipeline
for reachability of phase functions, proof logic presence, benchmark validity,
evidence artifacts, and exaggerated security claims.

Architectural Role:
LA-615 truth-in-labeling: despite the module name, this reviewer is NOT an
independent audit. It ships inside the same repository, under the same author
control, as the pipeline it reviews -- independence cannot be manufactured
from within. Its checks are structural presence checks over source text and
file existence, NOT behavioral evidence: a check passing means the referenced
structure exists, never that it executes correctly. Genuine independence
requires an auditor outside author control; this module is a consistency
cross-check and must be read as such. Its output is consumed by the
meta-assurance reporting layer (F197, F200).

Security Relevance:
Detects unreachable code (dead features), missing proof logic, absent or
empty benchmark assertions, missing evidence artifacts, and exaggerated
claims that could mislead reviewers into over-trusting the system.
"""
from __future__ import annotations

import ast
import json
import os
import re


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# LA-619: claim scanning is single-pass per line and exact-token based.  The
# pre-fix loop scanned every line once for every keyword and emitted one
# overlapping row per keyword; substring matching also treated "provenance"
# as "proven" and ordinary prose containing never/always as an absolute claim.
# A master trigger keeps file scanning O(file bytes), while the bounded token
# classifier below discards non-claim grammar before a row is emitted.
_CLAIM_TRIGGER_RE = re.compile(
    r"(?:\b(?:secure|unbreakable|tamper-proof|perfect|guaranteed|impossible|never|always|proven)\b|100%)",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?%|[A-Za-z0-9]+(?:[-_'][A-Za-z0-9]+)*")

_SECRET_ASSETS = frozenset({
    "key", "keys", "secret", "secrets", "plaintext", "plaintexts",
    "ciphertext", "ciphertexts", "memory", "payload", "payloads",
    "artifact", "artifacts", "artefact", "artefacts", "proof", "proofs",
    "signature", "signatures", "seed", "seeds", "token", "tokens",
    "credential", "credentials", "password", "passwords", "enclave",
    "nonce", "nonces", "sensitive",
})
_ADVERSARIES = frozenset({"attack", "attacks", "attacker", "attackers", "adversary", "adversaries"})
_COMPROMISE_ACTIONS = frozenset({
    "leak", "leaks", "leaked", "expose", "exposes", "exposed",
    "reveal", "reveals", "revealed", "decrypt", "decrypts", "decrypted",
    "recover", "recovers", "recovered", "extract", "extracts", "extracted",
    "bypass", "bypasses", "bypassed", "tamper", "tampers", "tampered",
    "forge", "forges", "forged", "break", "breaks", "broken",
    "reverse", "reverses", "reversed", "compromise", "compromises",
    "compromised", "steal", "steals", "stolen",
})
_PROTECTIVE_MARKERS = frozenset({
    "encrypt", "encrypts", "encrypted", "authenticate", "authenticates",
    "authenticated", "sign", "signs", "signed", "zeroize", "zeroizes",
    "zeroized", "wipe", "wipes", "wiped", "protect", "protects",
    "protected", "verify", "verifies", "verified", "validate", "validates",
    "validated", "inaccessible", "unreadable", "immutable", "secure", "safe",
})
_SECURE_NOUNS = frozenset({
    "encryption", "security", "protection", "artifact", "artefact",
    "payload", "system", "channel", "memory", "enclave", "boot",
    "storage", "boundary",
})
_CLAIM_CONTEXT_TOKENS = _SECRET_ASSETS | _SECURE_NOUNS | _ADVERSARIES | frozenset({
    "correctness", "soundness", "attack", "secure", "security", "protection",
})
_MODAL_OR_COPULA = frozenset({
    "can", "could", "will", "would", "must", "shall", "is", "are",
    "be", "becomes", "become", "remains", "remain", "stays", "stay",
})
_NEGATORS = frozenset({
    "not", "no", "cannot", "can't", "cant", "isn't", "isnt",
    "aren't", "arent", "doesn't", "doesnt", "don't", "dont",
    "without", "hardly", "never",
})
_CLAIM_META_TOKENS = frozenset({
    # Rows discussing the detector, a remediation, or a disclaimed historical
    # claim are analytical prose, not assertions made by the software.
    "claim", "claims", "claimed", "claim_text", "claim_patterns",
    "overclaim", "overclaimed", "misleading", "false", "honest",
    "honestly", "audit", "scanner", "keyword", "keywords",
    "noise", "prose", "regression", "pin", "pins", "pre-fix",
    "disclaimer", "disclaimers", "pattern", "patterns", "pattern_regex",
    "example", "examples", "counted", "treated", "presented", "inconclusive",
})


def _near_token(tokens: list[str], index: int, needles: frozenset, radius: int) -> bool:
    """True when any needle occurs within a bounded token window."""
    return any(t in needles for t in tokens[max(0, index - radius):index + radius + 1])


def _negated_claim(tokens: list[str], index: int) -> bool:
    """True when a negator immediately qualifies the candidate claim token."""
    return any(t in _NEGATORS for t in tokens[max(0, index - 4):index])


def _classify_claim_line(line: str) -> list[str]:
    """Classify exact claim tokens in one already-scanned line.

    This is intentionally conservative: bare broad words are not enough.
    ``secure`` must appear in predicative/absolute grammar, formal terms must
    bind to a security property, and never/always must be modal assertions
    about compromise or protection of a security asset.  The result is still a
    lexical heuristic (not a semantic proof), but ordinary operational prose
    no longer becomes a claim merely because it contains a broad keyword.
    """
    tokens = [m.group(0).lower() for m in _TOKEN_RE.finditer(line)]
    if not tokens:
        return []
    if "e.g." in line.lower() or any(t in _CLAIM_META_TOKENS or t.startswith("la-") for t in tokens):
        return []

    hits: list[str] = []
    has_context = any(t in _CLAIM_CONTEXT_TOKENS for t in tokens)
    for index, token in enumerate(tokens):
        prev_tok = tokens[index - 1] if index else ""
        next_tok = tokens[index + 1] if index + 1 < len(tokens) else ""
        hit = False

        if token == "100%":
            hit = next_tok in {
                "protection", "secure", "safe", "coverage", "guaranteed",
                "effective", "effectiveness", "complete", "correct",
            }
        elif token == "secure":
            hit = (
                prev_tok in _MODAL_OR_COPULA
                or prev_tok in {"fully", "completely", "totally", "absolutely", "perfectly",
                                "provably", "cryptographically", "mathematically", "formally",
                                "unconditionally", "100%"}
                or next_tok in {"against", "forever"}
                or (next_tok == "by" and index + 2 < len(tokens) and tokens[index + 2] == "design")
            )
        elif token in {"unbreakable", "tamper-proof"}:
            hit = (
                any(t in _MODAL_OR_COPULA for t in tokens[max(0, index - 4):index])
                or next_tok in _SECURE_NOUNS
                or prev_tok in _SECURE_NOUNS
            )
        elif token == "perfect":
            hit = next_tok in {"secrecy", "security", "protection", "encryption", "forward", "correctness"}
        elif token == "guaranteed":
            hit = has_context and (
                prev_tok in _MODAL_OR_COPULA
                or next_tok == "to"
                or next_tok in {"protection", "security", "safety", "correctness", "prevention", "detection"}
            )
        elif token == "impossible":
            hit = (
                (next_tok == "to" and any(t in _COMPROMISE_ACTIONS for t in tokens[index + 2:index + 7]))
                or (next_tok == "for" and any(t in _ADVERSARIES for t in tokens[index + 2:index + 6]))
                or prev_tok in {"cryptographically", "mathematically", "computationally"}
            )
        elif token == "proven":
            hit = (
                prev_tok in {"cryptographically", "mathematically", "formally", "provably"}
                or next_tok in {"secure", "security", "correct", "correctness", "sound", "soundness", "protection"}
            )
        elif token in {"never", "always"}:
            modal_assertion = any(t in _MODAL_OR_COPULA for t in tokens[max(0, index - 3):index])
            asset_or_adversary = (
                _near_token(tokens, index, _SECRET_ASSETS, 8)
                or any(t in _ADVERSARIES for t in tokens)
            )
            if token == "never":
                hit = (modal_assertion and asset_or_adversary
                       and any(t in _COMPROMISE_ACTIONS for t in tokens[index + 1:index + 5]))
            else:
                hit = (modal_assertion and asset_or_adversary
                       and any(t in _PROTECTIVE_MARKERS for t in tokens[index + 1:index + 5]))

        if hit and not _negated_claim(tokens, index):
            hits.append(token)
    return list(dict.fromkeys(hits))


class IndependentReviewer:
    """
    IndependentReviewer

    Purpose:
    Audits the build pipeline by checking reachability, proof logic, benchmarks,
    evidence artifacts, and security claims. Each audit produces a findings list.

    Lifecycle:
    Created on demand by independent_review(); discarded after report generation.

    Security:
    Not a third-party check (LA-615): this is author-controlled internal
    self-review instrumentation -- it was historically mislabeled as an
    objective third-party check.  Reports carry an explicit independence
    provenance label so no consumer can mistake it for external audit.
    """
    def __init__(self, root_dir: str | None = None):
        self.root = root_dir or _ROOT
        self.scripts_dir = os.path.join(self.root, "scripts")
        self.build_dir = os.path.join(self.root, "build")
        self.tests_dir = os.path.join(self.root, "tests")

    def check_reachability(self) -> list[dict]:
        """
        check_reachability

        Purpose:
        Parses build.py to extract import/call references, then cross-references
        every phase_*.py file to determine whether it is reachable at runtime.

        Inputs:
        None (operates on self.scripts_dir)

        Outputs:
        List of dicts, each with phase, file, reachable flag, and detail.

        Security:
        Unreachable phase functions represent dead code that may bypass security
        guarantees.

        HONEST BOUNDARY (LA-616): this is a STATIC LEXICAL analysis of
        build.py imports and call references.  It cannot account for dynamic
        imports, CLI gates, conditional control flow, or indirect invocation;
        a positive result means "referenced in build.py source", not
        "executes at runtime".  Findings are labeled accordingly.
        """
        findings: list[dict] = []
        build_py = os.path.join(self.scripts_dir, "build.py")
        if not os.path.exists(build_py):
            findings.append({"issue": "build.py not found", "file": build_py})
            return findings
        with open(build_py, encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content)
        imports: set[str] = set()
        imported_modules: set[str] = set()
        calls: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module:
                    imported_modules.add(node.module)
                for alias in node.names:
                    imports.add(alias.name if alias.asname is None else alias.asname)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name if alias.asname is None else alias.asname)
                    imported_modules.add(alias.name)
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    calls.add(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    calls.add(node.func.attr)
        # Phase entry-point functions often differ from their module names
        # (e.g. stage01_obfuscate.py defines stage_obfuscate()), so matching
        # only the module name against called/imported symbols produces false
        # "unreachable" verdicts for correctly wired phases. The reliable
        # signal is the module path itself: `from scripts.stages.phaseX import ...`
        # records scripts.stages.phaseX as an imported module. As a secondary
        # signal, parse each phase file for its defined function names and
        # check those against build.py's call/import references.
        stage_dir = os.path.join(self.scripts_dir, "stages")
        if os.path.isdir(stage_dir):
            for fname in sorted(os.listdir(stage_dir)):
                if fname.endswith(".py") and fname != "__init__.py":
                    fpath = os.path.join(stage_dir, fname)
                    stage_name = fname.replace(".py", "")
                    module_referenced = any(
                        mod.split(".")[-1] == stage_name for mod in imported_modules
                    )
                    defined_functions: set[str] = set()
                    try:
                        with open(fpath, encoding="utf-8") as pf:
                            stage_tree = ast.parse(pf.read())
                        defined_functions = {
                            n.name for n in stage_tree.body
                            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and n.name.startswith("stage_")
                        }
                    except (SyntaxError, OSError, UnicodeDecodeError):
                        pass
                    reachable = (
                        module_referenced
                        or stage_name in calls
                        or stage_name in imports
                        or bool(defined_functions & (calls | imports))
                    )
                    findings.append({
                        "phase": stage_name,
                        "file": fpath,
                        "reachable": reachable,
                        "detail": "imported/called in build.py" if reachable else "NOT referenced in build.py",
                    })
        return findings

    def check_proofs(self) -> list[dict]:
        """
        check_proofs

        Purpose:
        Scans the proofs/ directory for files containing proof-related keywords
        (prove, Prover, z3, solver, theorem, lemma).

        Inputs:
        None

        Outputs:
        List of dicts with file path, has_proof_logic flag, and detail.

        Security:
        Features claiming formal verification must be backed by actual proof
        logic; this check detects unsupported claims.
        """
        findings: list[dict] = []
        proofs_dir = os.path.join(self.root, "scripts", "proofs")
        if not os.path.isdir(proofs_dir):
            findings.append({"issue": "proofs directory missing", "path": proofs_dir})
            return findings
        for fname in sorted(os.listdir(proofs_dir)):
            if fname.endswith(".py") and fname != "__init__.py":
                fpath = os.path.join(proofs_dir, fname)
                with open(fpath, encoding="utf-8") as f:
                    content = f.read()
                # LA-617: the pre-fix substring-matched proof keywords
                # anywhere in the file -- comments, docstrings, dead code,
                # and inactive strings all counted as proof logic.  The
                # check is now AST-based: proof logic means an executable
                # invocation of a solver/prover API (z3 Solver construction,
                # prove/check calls) in live code, not keyword presence.
                try:
                    tree = ast.parse(content)
                except SyntaxError:
                    findings.append({
                        "file": fpath,
                        "has_proof_logic": False,
                        "detail": "unparseable file; cannot assess proof logic",
                        "evidence_type": "ast_analysis",
                    })
                    continue
                solver_constructions = 0
                proof_calls = 0
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        func = node.func
                        name = ""
                        if isinstance(func, ast.Attribute):
                            name = func.attr
                            base = func.value
                            if isinstance(base, ast.Name) and base.id in ("z3", "Solver"):
                                solver_constructions += 1
                        elif isinstance(func, ast.Name):
                            name = func.id
                        if name in ("Solver", "SolverFor", "Tactic"):
                            solver_constructions += 1
                        elif name in ("prove", "check", "is_valid", "prove_implies"):
                            proof_calls += 1
                has_proof_logic = solver_constructions > 0 or proof_calls > 0
                findings.append({
                    "file": fpath,
                    "has_proof_logic": has_proof_logic,
                    "solver_constructions": solver_constructions,
                    "proof_calls": proof_calls,
                    "detail": (
                        "executable solver/proof invocations detected"
                        if has_proof_logic else
                        "no executable solver/proof invocation detected"
                    ),
                    "evidence_type": "ast_analysis",
                    "boundary": "AST detection of solver API invocation; does not verify the proofs succeed",
                })
        return findings

    def check_benchmarks(self) -> list[dict]:
        """
        check_benchmarks

        Purpose:
        Scans the tests/ directory for bench_*.py files and checks whether they
        contain assertions and benchmark function definitions.

        Inputs:
        None

        Outputs:
        List of dicts with file path, existence, assertion flag, benchmark flag.

        Security:
        Benchmarks without assertions cannot validate security properties.
        """
        findings: list[dict] = []
        if not os.path.isdir(self.tests_dir):
            findings.append({"issue": "tests directory missing", "path": self.tests_dir})
            return findings
        for fname in sorted(os.listdir(self.tests_dir)):
            if fname.startswith("bench_") and fname.endswith(".py"):
                fpath = os.path.join(self.tests_dir, fname)
                with open(fpath, encoding="utf-8") as f:
                    content = f.read()
                # LA-617: AST-based -- count real assert statements and
                # real bench function definitions, not substring presence
                # (the pre-fix matched "assert" anywhere, including the
                # word inside comments or string data).
                try:
                    tree = ast.parse(content)
                except SyntaxError:
                    findings.append({
                        "file": fpath,
                        "exists": True,
                        "has_assertions": False,
                        "has_benchmark_fn": False,
                        "detail": "unparseable file",
                        "evidence_type": "ast_analysis",
                    })
                    continue
                assert_count = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Assert))
                bench_fns = [
                    n.name for n in ast.walk(tree)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name.startswith(("bench_", "test_"))
                ]
                has_assertion = assert_count > 0
                has_benchmark_fn = len(bench_fns) > 0
                findings.append({
                    "file": fpath,
                    "exists": True,
                    "has_assertions": has_assertion,
                    "assert_count": assert_count,
                    "has_benchmark_fn": has_benchmark_fn,
                    "benchmark_functions": bench_fns,
                    "detail": f"asserts={assert_count}, bench_fns={len(bench_fns)}",
                    "evidence_type": "ast_analysis",
                    "boundary": "AST detection of assert statements and bench functions; does not execute the benchmarks",
                })
        return findings

    def check_evidence(self) -> list[dict]:
        """
        check_evidence

        Purpose:
        Inventories the build/ directory for report files (json, md, txt) that
        serve as evidence artifacts.

        Inputs:
        None

        Outputs:
        List of dicts with file path, existence, and size in bytes.

        Security:
        Missing evidence artifacts indicate that the build process did not
        generate expected audit trails.
        """
        findings: list[dict] = []
        reports_dir = self.build_dir
        if not os.path.isdir(reports_dir):
            findings.append({"issue": "build directory missing", "path": reports_dir})
            return findings
        for fname in sorted(os.listdir(reports_dir)):
            if fname.endswith(".json") or fname.endswith(".md") or fname.endswith(".txt"):
                fpath = os.path.join(reports_dir, fname)
                # LA-618: the pre-fix counted any file with an evidence-like
                # extension as evidence solely by existing -- an empty or
                # garbage JSON file counted identically to a real artifact.
                # Files are now content-validated: JSON must parse and be
                # non-empty, markdown/text must have non-whitespace content;
                # each entry records parse status so the distinction between
                # "artifact exists" and "artifact is structurally valid" is
                # visible.  HONEST BOUNDARY: structural validity is not
                # content correctness -- this still does not verify the
                # claims inside the artifact.
                size = os.path.getsize(fpath)
                entry = {
                    "file": fpath,
                    "exists": True,
                    "size_bytes": size,
                    "evidence_type": "structural_validation",
                    "boundary": "structural validity only; artifact claims not verified",
                }
                if fname.endswith(".json"):
                    try:
                        with open(fpath, encoding="utf-8") as fh:
                            parsed = json.load(fh)
                        entry["json_parses"] = True
                        entry["json_keys"] = (
                            sorted(parsed.keys())[:20] if isinstance(parsed, dict) else None
                        )
                        entry["non_empty"] = bool(parsed)
                    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
                        entry["json_parses"] = False
                        entry["non_empty"] = False
                        entry["parse_error"] = str(e)[:120]
                else:
                    try:
                        with open(fpath, encoding="utf-8") as fh:
                            text = fh.read()
                        entry["non_empty"] = bool(text.strip())
                    except (UnicodeDecodeError, OSError):
                        entry["non_empty"] = False
                findings.append(entry)
        return findings

    def check_claims(self) -> list[dict]:
        """
        check_claims

        Purpose:
        Walks the scripts/ tree once and flags lines that look like exaggerated
        security claims.  Matching is exact-token and context-sensitive rather
        than substring based; each line emits at most one consolidated finding.

        Inputs:
        None

        Outputs:
        List of dicts with file path, line number, primary keyword, all matched
        keywords, and context.  These remain lexical candidates for human or
        evidence-backed review, not semantic proof that an overclaim exists.

        Security:
        Inflated language in source code may mislead auditors and reviewers
        about the true security posture.
        """
        findings: list[dict] = []
        for root_dir, dirs, files in os.walk(self.scripts_dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith("__") and not d.startswith("."))
            for fname in sorted(files):
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(root_dir, fname)
                with open(fpath, encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                for lineno, line in enumerate(content.splitlines(), 1):
                    if not _CLAIM_TRIGGER_RE.search(line):
                        continue
                    keywords = _classify_claim_line(line)
                    if not keywords:
                        continue
                    findings.append({
                        "file": fpath,
                        "line": lineno,
                        # Backward-compatible primary keyword; consumers that
                        # need the complete non-duplicated set use "keywords".
                        "keyword": keywords[0],
                        "keywords": keywords,
                        "context": line.strip()[:120],
                        "match_basis": "single_pass_exact_token_lexical_heuristic",
                    })
        return findings


def independent_review() -> dict:
    """
    independent_review

    Purpose:
    Convenience function that instantiates IndependentReviewer and runs all
    five audit checks, returning a consolidated dict.

    Inputs:
    None

    Outputs:
    Dict with keys: reachability_review, proof_review, benchmark_review,
    evidence_review, claim_verification.

    Security:
    Entry point for the independent auditor mode (F181).
    """
    reviewer = IndependentReviewer()
    result = {
        # LA-615: consumers must not read this output as independent or
        # as behavioral evidence.  It is internal self-review of structural
        # presence only.
        "independence": "internal_self_review_not_independent",
        "evidence_basis": "structural_presence_not_execution",
        "reachability_review": reviewer.check_reachability(),
        "proof_review": reviewer.check_proofs(),
        "benchmark_review": reviewer.check_benchmarks(),
        "evidence_review": reviewer.check_evidence(),
        "claim_verification": reviewer.check_claims(),
    }
    return result
