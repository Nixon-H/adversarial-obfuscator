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


def _workflow_flag_tokens():
    """Harvest long-option tokens from args: entries and NX_EXTRA_FLAGS."""
    tokens = []  # (file, where, token)
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        try:
            yaml.safe_load(text)  # parse check only; values harvested by regex
        except Exception:
            pass
        # matrix legs: `args: "--flag value --flag2"`
        for m in re.finditer(r'args:\s*"([^"]+)"', text):
            for tok in re.findall(r'--[a-z][a-z0-9-]+', m.group(1)):
                tokens.append((wf.name, "args", tok))
        # env extra flags: NX_EXTRA_FLAGS: "--flag" or "--flag x --flag2"
        for m in re.finditer(r'NX_EXTRA_FLAGS:\s*"([^"]*)"', text):
            for tok in re.findall(r'--[a-z][a-z0-9-]+', m.group(1)):
                tokens.append((wf.name, "NX_EXTRA_FLAGS", tok))
    return tokens


def test_workflows_carry_no_unknown_long_flags():
    flags = _parser_flags()
    unknown = []
    for wf, where, tok in _workflow_flag_tokens():
        if tok not in flags:
            unknown.append("%s %s: %s" % (wf, where, tok))
    assert not unknown, (
        "workflow flags missing from the live parser (the strict-detections "
        "drift class):\n" + "\n".join(sorted(set(unknown))))


def test_the_harvest_actually_finds_flags():
    """Guard against a vacuous pass: the harvester must find real tokens, or
    the test above proves nothing."""
    tokens = _workflow_flag_tokens()
    assert len(tokens) >= 5, "suspiciously few workflow flags harvested — check the regexes"
