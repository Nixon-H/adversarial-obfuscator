"""
workloads.py

Purpose:
    Declare the measurable workloads of this repository: what each one
    runs inside the frozen snapshot, how long it may take, and how
    many repeats it needs by default.

Architectural Role:
    The registry the sandbox CLI iterates over. A workload is a pure
    description -- paths are resolved against the snapshot and the
    scratch directory at run time -- so the same declaration works for
    any snapshot of any revision.

Dependencies:
    stdlib only.

Security Relevance:
    Every workload must write exclusively into the scratch directory.
    A workload that writes into the tree is rejected by the snapshot
    verification that runs after each execution, so the registry is
    also the list of things proven not to mutate their own inputs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable, Dict, List, Sequence, Tuple

DRIVERS = os.path.join("scripts", "perf_sandbox", "drivers")


@dataclass(frozen=True)
class Workload:
    """A measurable unit of repository work."""

    name: str
    summary: str
    build_argv: Callable[[str, str, str], Sequence[str]]
    timeout_s: float = 300.0
    default_repeats: int = 5
    default_warmups: int = 1
    # False for workloads whose stdout carries their own timings: identical
    # output across repeats is then not expected and not evidence of anything.
    deterministic_output: bool = True

    def argv(self, python_exe: str, snapshot: str, scratch: str) -> List[str]:
        return [str(part) for part in self.build_argv(python_exe, snapshot, scratch)]


def _import_pipeline(python_exe: str, snapshot: str, _scratch: str) -> Sequence[str]:
    return (python_exe, os.path.join(snapshot, DRIVERS, "import_pipeline.py"))


def _obfuscate_payload(python_exe: str, snapshot: str, _scratch: str) -> Sequence[str]:
    return (
        python_exe,
        os.path.join(snapshot, DRIVERS, "obfuscate_payload.py"),
        "--payload", os.path.join(snapshot, "examples", "hello.py"),
        "--iterations", "3",
    )


def _obfuscate_payload_large(python_exe: str, snapshot: str, _scratch: str) -> Sequence[str]:
    return (
        python_exe,
        os.path.join(snapshot, DRIVERS, "obfuscate_payload.py"),
        "--payload", os.path.join(snapshot, "examples", "crypto_v2_demo.py"),
        "--iterations", "1",
    )


def _lowering_shims(python_exe: str, snapshot: str, scratch: str) -> Sequence[str]:
    return (
        python_exe,
        os.path.join(snapshot, "scripts", "benchmark", "lowering_perf.py"),
        "--iterations", "2000",
        "--repeats", "3",
        "--json", os.path.join(scratch, "lowering_perf.json"),
    )


def _irgen_lower(python_exe: str, snapshot: str, scratch: str) -> Sequence[str]:
    return (
        python_exe, "-m", "irgen",
        os.path.join(snapshot, "examples", "hello.py"),
        "-o", os.path.join(scratch, "hello.ir"),
    )


WORKLOADS: Tuple[Workload, ...] = (
    Workload(
        name="import_pipeline",
        summary="Import obfuscator/irgen/vm/encrypt: the fixed startup tax of every build.",
        build_argv=_import_pipeline,
        timeout_s=120.0,
        default_repeats=7,
    ),
    Workload(
        name="obfuscate_payload",
        summary="Three seeded AST transforms of examples/hello.py.",
        build_argv=_obfuscate_payload,
        timeout_s=600.0,
    ),
    Workload(
        name="obfuscate_payload_large",
        summary="One seeded AST transform of the larger crypto_v2 example.",
        build_argv=_obfuscate_payload_large,
        timeout_s=900.0,
        default_repeats=3,
    ),
    Workload(
        name="lowering_shims",
        summary="Per-call cost of the semantic-lowering shims versus plain CPython.",
        build_argv=_lowering_shims,
        timeout_s=600.0,
        deterministic_output=False,
    ),
    Workload(
        name="irgen_lower",
        summary="Lower examples/hello.py to the SSA IR.",
        build_argv=_irgen_lower,
        timeout_s=300.0,
        default_repeats=7,
    ),
)

_BY_NAME: Dict[str, Workload] = {w.name: w for w in WORKLOADS}


def workload_names() -> List[str]:
    return [w.name for w in WORKLOADS]


def get_workload(name: str) -> Workload:
    try:
        return _BY_NAME[name]
    except KeyError:
        raise KeyError("unknown workload %r (known: %s)" % (name, ", ".join(workload_names())))
