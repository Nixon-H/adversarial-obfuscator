"""
builder.py

Purpose:
Orchestrates the generation of all research artifacts. Collects
build outputs, coverage maps, metrics, and knowledge graphs, then
dispatches to diagram/table/report/bundle generators.

Architectural Role:
Top-level coordinator for the artifacts module. ArtifactBuilder
calls each generator function with the appropriate data and writes
output files to the artifact output directory.

Execution Context:
Instantiated at build completion with build_dir and output_dir paths.
The generate_all() method produces diagrams, tables, reports, and a
reproducibility bundle sequentially.

Dependencies:
- diagram_generator, table_generator, report_generator
- bundler (ReproducibilityBundle)
- Standard library (json, os, shutil, time)

Security Relevance:
ArtifactBuilder ensures that all security-relevant measurements
(coverage, metrics, proofs) are included in the output artifacts.
Missing artifacts would leave gaps in the security documentation.

Maintenance Notes:
- The _scan_build_for_modules() fallback is a rough heuristic
  (estimates block count from file size). It should only be used
  when no real coverage map is available.
- The knowledge_graph_data() function at the bottom returns defaults
  wired to the canonical ATTACK_VECTORS registry
  (scripts/knowledge_graph/builder.py) with honest unknown-status
  fields; pass a richer build-specific graph to generate_all() when
  available.
"""

from __future__ import annotations

import json
import os
import shutil  # noqa: F401 (this line binds a name used by an embedded template)
import time

from .diagram_generator import (
    generate_architecture_diagram,
    generate_protection_flowchart,
    generate_attack_surface_diagram,
    generate_comparison_chart,
)
from .table_generator import (
    generate_benchmark_table,
    generate_comparison_table,
    generate_threat_model_table,
    generate_coverage_table,
)
from .report_generator import generate_verification_report, generate_security_summary, generate_executive_summary
from .bundler import ReproducibilityBundle


def _normalize_test_results(test_results: dict) -> dict:
    """Normalize both supported shapes to the report generator's summary."""
    if not isinstance(test_results, dict) or not test_results:
        return {}
    if {"total", "passed", "failed"} & set(test_results):
        return test_results
    total = len(test_results)
    failed = [name for name, t in test_results.items()
              if not (isinstance(t, dict) and t.get("status") == "PASS")]
    return {
        "total": total,
        "passed": total - len(failed),
        "failed": len(failed),
        "skipped": 0,
        "failed_tests": [{"name": n, "error": "not PASS"} for n in failed],
    }


def _tests_passed(test_results: dict) -> bool:
    """True only when every reported test passed.

    ``test_results`` has two shapes in this codebase: the report
    generator's summary (``{"total", "passed", "failed", ...}``) and a
    per-test map (``{name: {"status": "PASS"}}``).  The old check only
    understood the second, so a summary with ``failed == 0`` was
    reported as NOT ALL PASSED.
    """
    summary = _normalize_test_results(test_results)
    if not summary:
        return False
    return bool(summary.get("total", 0)) and summary.get("failed", 0) == 0


class ArtifactBuilder:
    def __init__(self, build_dir: str, output_dir: str):
        self.build_dir = os.path.abspath(build_dir)
        self.output_dir = os.path.abspath(output_dir)
        self._collected: dict = {}
        os.makedirs(self.output_dir, exist_ok=True)

    def collect_artifacts(self) -> dict:
        # LA-1530: a nonexistent build directory is a wrong path or a
        # failed build -- NOT a valid empty artifact set. The old silent
        # zero-file result made broken builds indistinguishable from
        # intentionally empty ones. Fail closed.
        if not os.path.isdir(self.build_dir):
            raise FileNotFoundError(
                "build directory %r does not exist -- refusing to report "
                "an artifact inventory for a build that never happened"
                % self.build_dir)
        artifacts = {}
        artifacts["build_dir"] = self.build_dir
        artifacts["output_dir"] = self.output_dir

        build_files = []
        if os.path.isdir(self.build_dir):
            for entry in sorted(os.listdir(self.build_dir)):
                epath = os.path.join(self.build_dir, entry)
                if os.path.isfile(epath):
                    build_files.append(entry)
        artifacts["build_files"] = build_files
        artifacts["file_count"] = len(build_files)

        coverage_map = None
        coverage_paths = [
            os.path.join(self.build_dir, "coverage", "protection_coverage.json"),
            os.path.join(self.build_dir, "protection_coverage.json"),
        ]
        for cp in coverage_paths:
            if os.path.isfile(cp):
                try:
                    with open(cp) as f:
                        coverage_map = json.load(f)
                    break
                except (json.JSONDecodeError, Exception):
                    pass

        if coverage_map:
            artifacts["coverage_map"] = coverage_map
        else:
            artifacts["coverage_map"] = self._scan_build_for_modules()

        artifacts["has_payload"] = any(
            f.endswith(".py") and "obfuscated" in f
            for f in build_files
        )

        obfuscated_files = [f for f in build_files if f.endswith(".py") and "obfuscated" in f]
        artifacts["obfuscated_files"] = obfuscated_files

        self._collected = artifacts
        return artifacts

    def _scan_build_for_modules(self) -> dict:
        functions = {}
        if not os.path.isdir(self.build_dir):
            return {"functions": {}, "per_protection_stats": {}, "summary": {"total_functions": 0}}

        for entry in sorted(os.listdir(self.build_dir)):
            epath = os.path.join(self.build_dir, entry)
            if os.path.isfile(epath) and entry.endswith((".json", ".py", ".ir", ".ll")):
                try:
                    fsize = os.path.getsize(epath)
                    functions[entry] = {
                        "ir_block_count": max(1, fsize // 100),
                        "protections": {},
                        "uncovered_paths": [],
                    }
                except OSError:
                    pass

        return {
            "functions": functions,
            "per_protection_stats": {},
            "summary": {"total_functions": len(functions)},
        }

    def generate_all(
        self,
        modules_list: list[dict],
        coverage_map: dict,
        benchmark_data: dict,
        metrics: dict,
        knowledge_graph: dict,
    ) -> dict:
        # LA-1529: release evidence for NOTHING is fabrication. With zero
        # build files and no payload, diagrams/tables/reports/bundle made
        # a missing or failed build look like a complete release. Refuse.
        inventory = self.collect_artifacts()
        if inventory["file_count"] == 0 and not inventory.get("has_payload"):
            raise ValueError(
                "refusing to generate release evidence for an empty build "
                "in %r -- zero files and no payload means nothing was "
                "built or protected" % self.build_dir)
        output = {}
        diagrams_dir = os.path.join(self.output_dir, "diagrams")
        tables_dir = os.path.join(self.output_dir, "tables")
        reports_dir = os.path.join(self.output_dir, "reports")
        bundle_dir = os.path.join(self.output_dir, "bundle")
        os.makedirs(diagrams_dir, exist_ok=True)
        os.makedirs(tables_dir, exist_ok=True)
        os.makedirs(reports_dir, exist_ok=True)

        output["diagrams"] = self._generate_diagrams(
            modules_list, coverage_map, knowledge_graph, diagrams_dir
        )
        output["tables"] = self._generate_tables(
            benchmark_data, coverage_map, tables_dir,
            knowledge_graph=knowledge_graph,
        )
        output["reports"] = self._generate_reports(
            metrics, benchmark_data, coverage_map, reports_dir
        )
        output["bundle"] = self._bundle_reproducibility_package(bundle_dir)

        summary_path = os.path.join(self.output_dir, "artifact_summary.json")
        summary = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "diagrams": list(output.get("diagrams", {}).keys()),
            "tables": list(output.get("tables", {}).keys()),
            "reports": list(output.get("reports", {}).keys()),
            "bundle": output.get("bundle", ""),
        }
        with open(summary_path, "w") as f:
            json.dump(summary, f, indent=2)

        return output

    def _generate_diagrams(
        self,
        modules_list: list[dict],
        coverage_map: dict,
        knowledge_graph: dict,
        diagrams_dir: str,
    ) -> dict:
        result = {}
        arch_path = os.path.join(diagrams_dir, "architecture.mmd")
        result["architecture"] = generate_architecture_diagram(modules_list, arch_path)

        flow_path = os.path.join(diagrams_dir, "protection_flow.mmd")
        result["protection_flow"] = generate_protection_flowchart(coverage_map, flow_path)

        attack_path = os.path.join(diagrams_dir, "attack_surface.mmd")
        result["attack_surface"] = generate_attack_surface_diagram(knowledge_graph, attack_path)

        comp_path = os.path.join(diagrams_dir, "comparison.mmd")
        before = knowledge_graph.get("before_metrics", {})
        after = knowledge_graph.get("after_metrics", {})
        if before and after:
            result["comparison"] = generate_comparison_chart(before, after, comp_path)

        return result

    def _generate_tables(
        self,
        benchmark_data: dict,
        coverage_map: dict,
        tables_dir: str,
        knowledge_graph: dict = None,
    ) -> dict:
        result = {}
        if benchmark_data:
            bench_path = os.path.join(tables_dir, "benchmark_results.md")
            result["benchmark"] = generate_benchmark_table(benchmark_data, bench_path)

        if coverage_map:
            cov_path = os.path.join(tables_dir, "coverage_matrix.md")
            result["coverage"] = generate_coverage_table(coverage_map, cov_path)

        baseline = coverage_map.get("baseline_metrics", {}) if coverage_map else {}
        current = coverage_map.get("metrics", {}) if coverage_map else {}
        if baseline or current:
            comp_path = os.path.join(tables_dir, "comparison.md")
            result["comparison"] = generate_comparison_table(baseline, current, comp_path)

        # Line audit LA-308: the threat table used to ignore the
        # build-specific knowledge graph entirely, always falling back to
        # the static default registry -- so the table diverged from the
        # diagrams drawn from the same build's graph.  When the build
        # graph carries attack vectors, derive threat entries from THEM,
        # linking mitigations/targets through the graph's own maps.  The
        # static default is the fallback for callers with no graph.
        threats = []
        if knowledge_graph and knowledge_graph.get("attack_vectors"):
            _avs = knowledge_graph["attack_vectors"]
            _mit = knowledge_graph.get("mitigations", [])
            _tgt = knowledge_graph.get("targets", [])
            _mmap = knowledge_graph.get("mitigation_map", {})
            _tmap = knowledge_graph.get("attack_target_map", {})
            for i, av in enumerate(_avs):
                _midx = _mmap.get(str(i), [])
                _tidx = _tmap.get(str(i), [])
                threats.append({
                    "name": av.get("name", "unknown"),
                    "severity": av.get("severity", "unknown"),
                    "mitigation": "; ".join(
                        _mit[m]["name"] for m in _midx
                        if isinstance(m, int) and m < len(_mit)),
                    "status": "unassessed",  # taxonomy, not assessment
                    "targets": [
                        _tgt[t]["name"] for t in _tidx
                        if isinstance(t, int) and t < len(_tgt)],
                })
        else:
            threats = knowledge_graph_data().get("threats", [])
        if threats:
            threat_path = os.path.join(tables_dir, "threat_model.md")
            result["threat_model"] = generate_threat_model_table(threats, threat_path)

        return result

    def _generate_reports(
        self,
        metrics: dict,
        benchmark_data: dict,
        coverage_map: dict,
        reports_dir: str,
    ) -> dict:
        result = {}
        if metrics or benchmark_data:
            verif_path = os.path.join(reports_dir, "verification_report.md")
            _test_results = metrics.get("test_results", {})
            _normalized = _normalize_test_results(_test_results)
            _passed = _tests_passed(_test_results)
            result["verification"] = generate_verification_report(
                {
                    "test_results": _normalized,
                    "benchmark_results": benchmark_data,
                    "metrics": metrics,
                    "passed": _passed,
                },
                verif_path,
            )

        sec_path = os.path.join(reports_dir, "security_summary.md")
        result["security"] = generate_security_summary(metrics, sec_path)

        exec_path = os.path.join(reports_dir, "executive_summary.md")
        result["executive"] = generate_executive_summary(
            {
                "overview": {"Build": "Complete", "Output": self.output_dir},
                "key_metrics": {k: str(v) for k, v in metrics.items() if not isinstance(v, dict)},
                "protection_summary": {
                    "layers_applied": coverage_map.get("summary", {}).get("total_functions", 0) if coverage_map else 0,
                    "coverage_percent": f"{coverage_map.get('coverage_percent', 0) if coverage_map else 0}%",
                },
                "recommendations": [],
            },
            exec_path,
        )

        return result

    def _bundle_reproducibility_package(self, bundle_dir: str) -> str:
        bundle = ReproducibilityBundle(bundle_dir)

        if os.path.isdir(self.output_dir):
            for entry in sorted(os.listdir(self.output_dir)):
                if entry == "bundle" or entry.startswith("reproducibility_package"):
                    continue
                epath = os.path.join(self.output_dir, entry)
                if os.path.isfile(epath):
                    bundle.add_file(epath, entry)
                elif os.path.isdir(epath):
                    for root, _dirs, files in os.walk(epath):
                        for fn in files:
                            fpath = os.path.join(root, fn)
                            rel = os.path.relpath(fpath, self.output_dir)
                            bundle.add_file(fpath, rel)

        if os.path.isdir(self.build_dir) and self.build_dir != self.output_dir:
            output_entries = set(os.listdir(self.output_dir)) if os.path.isdir(self.output_dir) else set()
            for entry in sorted(os.listdir(self.build_dir)):
                if entry in output_entries:
                    continue
                epath = os.path.join(self.build_dir, entry)
                if os.path.isfile(epath):
                    bundle.add_file(epath, f"build/{entry}")

        bundle_path = os.path.join(self.output_dir, "reproducibility_package.tar.gz")
        return bundle.bundle(bundle_path)

    def build_complete(self, output_path: str) -> str:
        self.collect_artifacts()
        summary_path = os.path.join(output_path, "artifact_summary.json") if output_path else None
        if output_path:
            os.makedirs(output_path, exist_ok=True)
        return summary_path or self.output_dir


def knowledge_graph_data() -> dict:
    """Default threat/attack data for the artifact threat-model table.

    Wired (trivially) to the canonical ATTACK_VECTORS registry in
    scripts/knowledge_graph/builder.py — no longer an empty stub. Each
    attack vector becomes a threat entry with honest unknown-status
    fields (severity/status are NOT fabricated: "unknown"/"unassessed").
    Callers that have a richer, build-specific graph should still pass
    it to generate_all() instead of relying on these defaults.
    """
    try:
        from scripts.knowledge_graph.builder import ATTACK_VECTORS
    except Exception:
        ATTACK_VECTORS = []
    threats = [
        {
            "name": a.get("name", a.get("id", "unknown")),
            "severity": "unknown",
            "mitigation": "",
            "status": "unassessed",
            "targets": list(a.get("targets", [])),
        }
        for a in ATTACK_VECTORS
    ]
    targets = sorted({t for a in ATTACK_VECTORS for t in a.get("targets", [])})
    # attack_vectors/targets must be dict-shaped: generate_attack_surface_diagram
    # calls .get("name")/.get("severity") on every entry. As plain strings
    # (ids) the module's own default graph crashed its own diagram generation
    # with AttributeError when passed to generate_all().
    return {
        "threats": threats,
        "attack_vectors": [
            {"name": a.get("name", a.get("id", "unknown")), "severity": "unknown"}
            for a in ATTACK_VECTORS
        ],
        "targets": [{"name": t} for t in targets],
        "mitigations": [],
    }
