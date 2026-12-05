"""LA-257: enabled semantic-fragmentation protection was only a log message.

Both config tables enabled ``semantic_fragmentation`` and the native
pipeline entered the feature branch, but the implementation was
``log("FRAGMENT", "Semantic fragmentation would run here on IR")`` --
no fragmentation, no artefact change, no evidence of absence.  Correct
LLVM-level fragmentation is SSA-sensitive compiler work; the fix is
fail-closed honesty: enabling the feature fails the build with a clear
message, and the shipped config no longer claims it.
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_no_would_run_placeholder_survives():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    assert "Semantic fragmentation would run" not in src, (
        "the placeholder log message is the defect: it must not survive; "
        "unrelated micro-JIT FRAGMENT log lines are a real feature")


def test_enabled_feature_fails_closed():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    branch = src[src.index('get("semantic_fragmentation", False)'):]
    branch = branch[:branch.index("else:")]
    assert "raise SystemExit" in branch, (
        "an enabled-but-unimplemented protection must fail the build, "
        "not log and continue")


def test_shipped_config_does_not_claim_the_protection():
    cfg = json.load(open(os.path.join(ROOT, "config", "default.json")))
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "semantic_fragmentation":
                    yield v
                yield from walk(v)
    values = list(walk(cfg))
    assert values, "no semantic_fragmentation key found at all"
    assert all(v is False for v in values), (
        "every semantic_fragmentation entry must be false: the feature is "
        "unimplemented and the config must not claim it, got %r" % values)


def test_schema_default_cannot_resurrect_the_claim():
    src = open(os.path.join(ROOT, "scripts", "config_schema.py"), encoding="utf-8").read()
    m = re.search(r'"shadow_compiler\.irgen\.semantic_fragmentation":\s*_BOOL_SEC\((\w+)\)', src)
    assert m, "schema entry missing"
    assert m.group(1) == "False", (
        "the schema re-fills missing keys; its default must be False or "
        "deleting the config key silently re-enables the phantom")
