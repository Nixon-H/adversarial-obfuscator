"""
proof_coverage/inspector.py

Purpose:
Inspects proof modules by importing them and checking for Prover classes,
Z3 availability, and proof validity. Used by the ProofCoverageScanner to
determine which stages have working proofs.

Security Relevance:
If a proof module imports fail (e.g., due to missing dependencies or
syntax errors), the scanner cannot detect that the proof exists, and the
coverage report will show the stage as uncovered. This creates a false
sense of missing coverage.

Dependencies:
- importlib, pkgutil (standard library)
- scripts.proof_coverage.coverage (ProofCoverage)
"""
from __future__ import annotations

import importlib
import os
import pkgutil
from typing import Any, Dict, Optional, Tuple

from scripts.proof_coverage.coverage import ProofCoverage  # noqa: F401 (this line binds a name used by an embedded template)


def inspect_preservation_module() -> Dict[str, bool]:
    results: Dict[str, bool] = {}
    preservation_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "preservation"
    )
    if not os.path.isdir(preservation_dir):
        return results

    stage_files = [f for f in os.listdir(preservation_dir) if f.startswith("stage_") and f.endswith(".py")]
    for sf in stage_files:
        stage_name = sf.replace("stage_", "").replace(".py", "")
        mod_path = f"scripts.preservation.stage_{stage_name}"
        try:
            mod = importlib.import_module(mod_path)
            check_fn_name = f"check_{stage_name}"
            if hasattr(mod, check_fn_name):
                fn = getattr(mod, check_fn_name)
                # LA-728: source LENGTH is not proof substance -- the
                # pre-fix marked a checker 'substantive' when its source
                # exceeded 100 characters, so any long function certified
                # the stage as proven.  The honest structural minimum is
                # that the checker is callable with real verification
                # machinery in its body: z3/solver invocation, proof
                # construction, or comparison logic -- not mere length.
                import inspect
                spec = inspect.getsource(fn)
                proof_signals = ("z3.", "Solver(", "prove_", "verify_",
                                 "check_sat", "equivalence", "constraints")
                has_substance = any(sig in spec for sig in proof_signals)
                results[stage_name] = has_substance
            else:
                results[stage_name] = False
        except (ImportError, AttributeError):
            results[stage_name] = False

    return results


def inspect_proofs_module() -> Dict[str, Dict[str, Any]]:
    results: Dict[str, Dict[str, Any]] = {}
    proofs_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "proofs"
    )
    if not os.path.isdir(proofs_dir):
        return results

    for importer, modname, ispkg in pkgutil.iter_modules([proofs_dir]):
        if modname.startswith("__") or modname == "proof_carrying":
            continue
        try:
            mod = importlib.import_module(f"scripts.proofs.{modname}")
            prover_classes = []
            for name in dir(mod):
                obj = getattr(mod, name)
                if isinstance(obj, type) and ("Prover" in name or "Proof" in name):
                    # LA-726: a class whose NAME contains Prover/Proof is
                    # not evidence of proving capability -- the pre-fix
                    # credited hollow classes outright.  Crediting now
                    # requires a callable proof-shaped method (prove/verify/
                    # check) whose body references real verification
                    # machinery; name-matched hollow shells are excluded.
                    import inspect as _inspect
                    proof_methods = []
                    for attr in dir(obj):
                        if attr.startswith("__"):
                            continue
                        member = getattr(obj, attr, None)
                        if not callable(member):
                            continue
                        if not any(k in attr.lower() for k in ("prove", "verify", "check")):
                            continue
                        try:
                            body = _inspect.getsource(member)
                        except (OSError, TypeError):
                            continue
                        if any(sig in body for sig in
                               ("z3.", "Solver(", "solve", "equivalence",
                                "constraints", "prove_", "verify_")):
                            proof_methods.append(attr)
                    if proof_methods:
                        prover_classes.append(name)
            has_z3 = hasattr(mod, "z3") or any(
                "z3" in (getattr(mod, name, None).__module__ if hasattr(getattr(mod, name, None), "__module__") else "")
                for name in dir(mod)
                if not name.startswith("_")
            )
            results[modname] = {
                "has_prover": len(prover_classes) > 0,
                "prover_classes": prover_classes,
                "has_z3": has_z3,
                "module_path": f"scripts.proofs.{modname}",
            }
        except (ImportError, AttributeError) as e:
            results[modname] = {
                "has_prover": False,
                "prover_classes": [],
                "has_z3": False,
                "error": str(e),
            }

    return results


def probe_z3_availability() -> Tuple[bool, Optional[str]]:
    try:
        import z3
        solver = z3.Solver()
        solver.set("timeout", 1000)
        x = z3.BitVec("x", 8)
        solver.add(x == x)
        result = solver.check()
        # LA-727: the pre-fix returned success for ANY non-exception
        # outcome -- unknown/unsat read as a working solver.  Only sat
        # on a trivially satisfiable formula is positive evidence.
        if result == z3.sat:
            return True, None
        return False, "z3 solver returned %r on a trivially-sat formula" % str(result)
    except ImportError:
        return False, "z3 not installed"
    except Exception as e:
        return False, str(e)


def check_proof_validity(
    proof_module: str,
    class_name: Optional[str] = None,
    method_name: Optional[str] = None,
) -> bool:
    try:
        mod = importlib.import_module(proof_module)
        for name in dir(mod):
            obj = getattr(mod, name)
            if not (isinstance(obj, type) and "Prover" in name):
                continue
            if class_name is not None and name != class_name:
                continue
            if method_name is not None and not callable(getattr(obj, method_name, None)):
                continue
            try:
                instance = obj(timeout_ms=5000)
            except Exception:
                continue
            # LA-725: a successful CONSTRUCTOR is not proof validity --
            # the pre-fix returned True for any instantiatable class
            # named *Prover* without ever invoking a proof.  Validity
            # requires a real proof-producing method surface: at least
            # one callable prove*/verify*/validate* method beyond the
            # constructor.  Honest scope note: this validates interface
            # capability, not the soundness of any produced proof.
            proof_methods = [
                m for m in dir(instance)
                if not m.startswith("_")
                and callable(getattr(instance, m, None))
                and (m.startswith("prove") or m.startswith("verify")
                     or m.startswith("validate"))
            ]
            if proof_methods:
                return True
            continue
        return False
    except (ImportError, AttributeError):
        return False
