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
import os


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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
                has_proof_logic = any(kw in content for kw in ["prove", "Prover", "z3", "solver", "theorem", "lemma"])
                findings.append({
                    "file": fpath,
                    "has_proof_logic": has_proof_logic,
                    "detail": "Contains proof logic" if has_proof_logic else "No proof logic detected",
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
                has_assertion = "assert" in content
                has_benchmark_fn = "bench_" in content or "def bench_" in content
                findings.append({
                    "file": fpath,
                    "exists": True,
                    "has_assertions": has_assertion,
                    "has_benchmark_fn": has_benchmark_fn,
                    "detail": f"assertions={has_assertion}, benchmark_fn={has_benchmark_fn}",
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
                findings.append({
                    "file": fpath,
                    "exists": True,
                    "size_bytes": os.path.getsize(fpath),
                })
        return findings

    def check_claims(self) -> list[dict]:
        """
        check_claims

        Purpose:
        Walks the entire scripts/ tree and flags lines containing exaggerated
        security claims (secure, unbreakable, tamper-proof, 100%, perfect, etc.).

        Inputs:
        None

        Outputs:
        List of dicts with file path, line number, keyword, and context.

        Security:
        Inflated language in source code may mislead auditors and reviewers
        about the true security posture.
        """
        findings: list[dict] = []
        claim_keywords = [
            "secure", "unbreakable", "tamper-proof", "100%", "perfect",
            "guaranteed", "impossible", "never", "always", "proven",
        ]
        for root_dir, dirs, files in os.walk(self.scripts_dir):
            dirs[:] = [d for d in dirs if not d.startswith("__") and not d.startswith(".")]
            for fname in files:
                if fname.endswith(".py"):
                    fpath = os.path.join(root_dir, fname)
                    with open(fpath, encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                    for kw in claim_keywords:
                        for lineno, line in enumerate(content.splitlines(), 1):
                            if kw.lower() in line.lower():
                                findings.append({
                                    "file": fpath,
                                    "line": lineno,
                                    "keyword": kw,
                                    "context": line.strip()[:120],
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
