#!/usr/bin/env python3
"""Export canonical scenario metadata from re-bench/tools/ai_bench.py.

The validity matrix must not maintain a second copy of scenario endpoint/source
classifications.  This script imports the live canonical catalog and writes a
deterministic snapshot (scenario_metadata.json) consumed by
make_validity_matrix.py and cross-checked by tests.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("ABSMAX_REPO_ROOT", str(HERE.parents[1])))
CATALOG = REPO / "re-bench" / "tools" / "ai_bench.py"
if not CATALOG.is_file():
    raise SystemExit("Set ABSMAX_REPO_ROOT to the repository root containing re-bench/tools/ai_bench.py")
spec = importlib.util.spec_from_file_location("absmax_ai_bench_catalog", CATALOG)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
metadata = module.scenario_metadata()
canonical_json = json.dumps(metadata, sort_keys=True, separators=(",", ":"))
out = {
    "schema": "absmax-g2-scenario-metadata/v1",
    "canonical_source": "re-bench/tools/ai_bench.py::scenario_metadata()",
    "scenario_count": len(metadata),
    "metadata_sha256": hashlib.sha256(canonical_json.encode("utf-8")).hexdigest(),
    "classification_rules": {
        "endpoint_required": "dynamic_required is true and self_backed_control is false (Policy B primary; Policy A uses dynamic_allowed only as a sensitivity analysis)",
        "source_granted": "canonical source_granted set: original/partial payload source, obfuscated intermediate, or protector source tree granted",
        "self_backed_control": "chain-control and totp-control use host-side control services and are excluded from endpoint-required classification",
    },
    "scenarios": metadata,
}
(HERE / "scenario_metadata.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
print("wrote scenario_metadata.json (%d scenarios, sha256=%s)" % (len(metadata), out["metadata_sha256"]))
