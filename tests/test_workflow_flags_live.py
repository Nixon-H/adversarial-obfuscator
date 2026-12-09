"""Regression: workflow-invoked flags must exist in the live parser.

CI failure 2026-12-03: `portable-build-matrix` strict-mode and a
`portable-deep-matrix` leg passed `--strict-detections` through
NX_EXTRA_FLAGS/matrix args after the reduced path was deleted and strict
enforcement became unconditional — the flag no longer existed, so the job
died at argument parsing (`ai-obf: error: unrecognized arguments`). Every
structural workflow test passed: they validate yaml shape, triggers, and
tier coverage, never whether the flags are real. The drift class is the same
one the CLI-reference guard catches for docs, but workflows carry flags as
data (env strings, matrix args), invisible to that guard.

This test extracts every long-option token from workflow `args:` strings and
`NX_EXTRA_FLAGS` values and validates each against the live pipeline parser.
"""
import re
import sys
from pathlib import Path

import yaml

from obfuscator.core.pipeline import build_parser

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"


def _parser_flags():
    parser, subparsers = build_parser()
    flags = set()
    for action in parser._actions:
        for opt in action.option_strings:
            flags.add(opt)
    # CI builds invoke `ai-obf build ...` — the build flags live in the
    # subcommand parsers, not the top-level one.
    for sub in subparsers.choices.values():
        for action in sub._actions:
            for opt in action.option_strings:
                flags.add(opt)
    return flags


def _strings_in(node):
    """Yield every string scalar anywhere in a parsed YAML structure."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings_in(v)
    elif isinstance(node, list):
        for item in node:
            yield from _strings_in(item)


def _build_py_flags():
    """Long-option names scripts/build.py's argparse registers, extracted
    by the catalogue's AST walk (importing build.py would run the builder)."""
    sys.path.insert(0, str(ROOT / "scripts" / "ci"))
    import flag_catalogue  # type: ignore
    return set(flag_catalogue.collect().keys())


def _matrix_scalars(parsed):
    """Yield scalars from matrix include entries and NX_EXTRA_FLAGS env
    values -- the pipeline-flag-bearing YAML contexts, under ANY key name
    (LA-1279: keying on `args:` missed every `flag:`-named matrix leg)."""
    def walk(node, key_hint=""):
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).lower()
                if kl == "include" or kl == "nx_extra_flags":
                    yield from _strings_in(v)
                else:
                    yield from walk(v, kl)
        elif isinstance(node, list):
            for item in node:
                yield from walk(item, key_hint)
    yield from walk(parsed)


def _workflow_flag_tokens():
    """Harvest long-option tokens from pipeline-flag-bearing contexts.

    LA-1279: the regex harvester required a double-quote immediately after
    `args:`/`NX_EXTRA_FLAGS:`, missing unquoted/single-quoted scalars and
    every matrix leg keyed under another name (`flag:`).  The harvest now
    walks parsed YAML structure for matrix-include and NX_EXTRA_FLAGS
    scalars regardless of quoting or key name, plus inline build
    invocations in run commands."""
    tokens = []  # (file, where, token)
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        try:
            parsed = yaml.safe_load(text)
        except Exception:
            parsed = None
        if parsed is not None:
            # The portable-deep-matrix `flags` job is the deliberate
            # rejection matrix: its matrix scalars are the RETIRED spellings
            # fed to NX_REMOVED_FLAGS so the lane can assert they fail to
            # parse.  They are rejection data, not build invocations, so
            # they are exempt from the must-be-real validation (the lane
            # itself pins their absence from the parser).
            rejection = parsed.get("jobs", {}).get("flags") if isinstance(parsed, dict) else None
            skip_scalars = set()
            if rejection is not None and wf.name == "portable-deep-matrix.yml":
                for scalar in _strings_in(rejection.get("strategy", {})):
                    skip_scalars.add(scalar)
            for scalar in _matrix_scalars(parsed):
                if scalar in skip_scalars:
                    continue
                for tok in re.findall(r'--[a-z][a-z0-9-]+', scalar):
                    tokens.append((wf.name, "matrix/env", tok))
        # Inline invocations: harvest only inside parsed `run:` block values.
        # Raw-text regex matched comment prose (`--skip-*` in an explanatory
        # comment) as if it were an invocation.
        if parsed is not None:
            def _run_blocks(node):
                if isinstance(node, dict):
                    for k, v in node.items():
                        if str(k) == "run" and isinstance(v, str):
                            yield v
                        else:
                            yield from _run_blocks(v)
                elif isinstance(node, list):
                    for item in node:
                        yield from _run_blocks(item)
            for run_text in _run_blocks(parsed):
                for m in re.finditer(r'scripts/build\.py\s+([^\n]+)', run_text):
                    for tok in re.findall(r'--[a-z][a-z0-9-]+', m.group(1)):
                        tokens.append((wf.name, "inline-build.py", tok))
                for m in re.finditer(r'ai-obf\s+\w+\s+([^\n]+)', run_text):
                    for tok in re.findall(r'--[a-z][a-z0-9-]+', m.group(1)):
                        tokens.append((wf.name, "inline-ai-obf", tok))
    return tokens


def test_workflows_carry_no_unknown_long_flags():
    """Matrix/env scalars feed BOTH ai-obf (via build_on_platform.py) and
    scripts/build.py (via build_with_flag.py) depending on the leg, so they
    validate against the union.  Inline invocations validate against the
    parser of the binary they actually invoke."""
    ai_obf_flags = _parser_flags()
    build_py_flags = _build_py_flags()
    union = ai_obf_flags | build_py_flags
    unknown = []
    for wf, where, tok in _workflow_flag_tokens():
        if where == "inline-build.py":
            valid = tok in build_py_flags
        elif where == "inline-ai-obf":
            valid = tok in ai_obf_flags
        else:
            valid = tok in union
        # harness-owned switches on inline lines are legitimate builder
        # plumbing (payload paths, skip switches) only if the parser knows
        # them -- same check, no exceptions.
        if not valid:
            unknown.append("%s %s: %s" % (wf, where, tok))
    assert not unknown, (
        "workflow flags missing from the parser that consumes them (the "
        "strict-detections drift class):\n" + "\n".join(sorted(set(unknown))))


def test_the_harvest_actually_finds_flags():
    """Guard against a vacuous pass: the harvester must find real tokens, or
    the test above proves nothing."""
    tokens = _workflow_flag_tokens()
    # The honest surface shrank with the excision: protection-tier flags no
    # longer exist to harvest, the deep-matrix rejection legs are exempted
    # rejection data, and the ladder matrix sources its flags dynamically
    # from the live catalogue.  3 is the measured floor, not a vacuous pass.
    assert len(tokens) >= 3, "suspiciously few workflow flags harvested — check the regexes"
