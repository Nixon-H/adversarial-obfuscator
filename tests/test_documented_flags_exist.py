"""Every flag the docs tell a user to run must exist.

A flag that is documented but does not exist is worse than one that is
not documented: the user types it, gets "unrecognized arguments", and
has no reason to suspect the documentation.  That is exactly the class
of defect this repository's audits have been finding -- flags that are
accepted and do nothing, and flags that are documented and do not
exist at all.

This test collects the long flags the CLIs actually accept and checks
the user-facing documentation against them.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from obfuscator.core.pipeline import build_parser as pipeline_parser  # noqa: E402

#: The documents that tell a USER what to type.  The audit reports are
#: dated snapshots and legitimately mention flags that have since been
#: removed, so they are checked separately (they carry RESOLVED notes).
# docs/CHANGELOG.md is deliberately absent: it is a dated historical record
# (per AGENTS.md, dated snapshots must not be rewritten), so its entries
# describe flags as they existed WHEN WRITTEN -- including flags since
# removed. Scanning it for live flag existence is incoherent. Current
# documentation must resolve live; history stays frozen.
USER_DOCS = ("README.md", "docs/CLI.md", "docs/USER_GUIDE.md",
             "docs/DEVELOPER.md", "SECURITY.md",
             "THREAT_MODEL.md", "docs/PLATFORMS.md")

#: Flags that belong to OTHER tools and are quoted in the docs.  They
#: are not project flags and must not be checked against ours.
FOREIGN_FLAGS = frozenset({
    # ruff
    "--fix", "--no-cache", "--select", "--ignore-glob", "--include",
    "--target-version",
    # pip
    "--require-hashes",
    # cargo
    "--target",
    # the repo's own tooling (scripts/lint/*.py)
    "--apply", "--calls-only", "--range", "--only",
    # scripts/run_test_partitions.py (documented in DEVELOPER.md)
    "--test-timeout", "--out-dir",
    # binutils strip (THREAT_MODEL.md cites the exact hardening mode the
    # c-core build applies to nixon_core.so)
    "--strip-all",
})

#: Prose fragments, not flags: the docs write "--no-" and "--skip-" when
#: talking about a family of switches. "--exclude-rea-*" appears verbatim in
#: the parser's own help text for the three exclusion flags.
FRAGMENTS = frozenset({"--no-", "--skip-", "--exclude-rea-"})


def _pipeline_flags():
    flags = set()
    parser, _subparsers = pipeline_parser()
    for sub in parser._subparsers._group_actions[0].choices.values():
        for action in sub._actions:
            flags.update(o for o in action.option_strings if o.startswith("--"))
    return flags


def _build_py_flags():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    return set(re.findall(r'add_argument\(\s*"(--[a-z0-9][a-z0-9\-]*)"', src))


def _other_tool_flags():
    """Flags of the smaller tools the docs also mention."""
    flags = set()
    for rel in ("scripts/artifact_sign.py", "llvmgen/codegen.py",
                "irgen/chaff_circuits.py", "irgen/fragmentation.py",
                "irgen/variant_pool.py", "irgen/watermark.py",
                "scripts/sbom.py", "scripts/secure_cleanup.py",
                # The research instruments the README documents alongside the
                # build CLI. Their flags are real; the guard just had not been
                # told where to look.
                "scripts/transfer/artefact_gate.py",
                "scripts/transfer/reproduce.py",
                # The offline licence-token CLI (issue/verify/pubkey), whose
                # flags LICENSING.md and CLI.md document. Same class: real
                # user-facing parser the guard had not been told about.
                "obfuscator/licensing.py"):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        src = open(path, encoding="utf-8").read()
        flags.update(re.findall(
            r'add_argument\(\s*["\'](--[a-z0-9][a-z0-9\-]*)', src))
    return flags


def _relay_flags():
    """Flags of the Rust relay (clap derive).

    Worth scanning: the relay is the launcher the docs talk about, and a
    flag documented there but absent from cli.rs is the same class of
    mistake this test exists to catch.
    """
    path = os.path.join(ROOT, "relay", "src", "cli.rs")
    if not os.path.exists(path):
        return set()
    src = open(path, encoding="utf-8").read()
    flags = set()
    for m in re.finditer(r'long\s*=\s*"(--)?([a-z0-9][a-z0-9\-]*)"', src):
        flags.add("--" + m.group(2))
    # `#[arg(short, long)]` derives the flag from the field name.
    for m in re.finditer(r"#\[arg\(([^\]]*)\)\]\s*\n\s*pub\s+([a-z0-9_]+):", src):
        opts, field = m.group(1), m.group(2)
        if "long" in opts and "long =" not in opts:
            flags.add("--" + field.replace("_", "-"))
    return flags


def _documented_flags():
    found = {}
    for rel in USER_DOCS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        # Lines whose purpose is documenting RETIRED spellings legitimately
        # mention flags no CLI accepts -- that is their point.  Flag
        # mentions everywhere else must resolve live.
        for line in text.splitlines():
            lowered = line.lower()
            for match in re.finditer(r"(?<![\w-])(--[a-z0-9][a-z0-9\-]*)", line):
                # LA-1355: skipping the whole line let a LIVE flag evade
                # the gate merely by sharing a line with retirement prose.
                # Only a mention that the word "retired" introduces -- i.e.
                # appears after it on the line -- is exempt.
                retired_at = lowered.find("retired")
                if retired_at >= 0 and match.start() > retired_at:
                    continue
                found.setdefault(match.group(1), set()).add(rel)
    return found


def test_every_documented_flag_exists():
    known = (_pipeline_flags() | _build_py_flags() | _other_tool_flags()
             | _relay_flags() | FOREIGN_FLAGS | FRAGMENTS)
    unknown = {}
    for flag, docs in _documented_flags().items():
        if flag not in known:
            unknown[flag] = sorted(docs)
    assert not unknown, (
        "the documentation mentions flags that no CLI accepts: %r" % (unknown,))


def test_the_loader_cli_separates_the_watermark_from_the_licence_target():
    """Two different controls must not share a name on one CLI.

    ``--watermark`` used to mean "license target" in the loader CLI and
    "semantic watermark in the IR" in the native pipeline.  The loader
    CLI now has BOTH, under names that say which is which:
    ``--lock-hwid`` is the licence target and ``--watermark`` is the
    owner-supplied message the loader's watermark gate checks.
    """
    parser, subparsers = pipeline_parser()
    build_sub = subparsers.choices["build"]
    dests = {}
    for action in build_sub._actions:
        for opt in action.option_strings:
            if opt.startswith("--"):
                dests[opt] = action.dest
    assert "--access" in dests, "the loader CLI must offer --access"
    assert "--watermark" in dests, "the loader CLI must offer --watermark"
    assert dests["--watermark"] == "watermark"
    # The HWID lock moved under --access on 2026-11-12; its sub-option must
    # still resolve to the distinct lock_hwid destination.
    from obfuscator.core.pipeline import _ACCESS_SPEC_FIELDS
    assert _ACCESS_SPEC_FIELDS["lock-hwid"] == "lock_hwid"
    assert _ACCESS_SPEC_FIELDS["lock-hwid"] != dests["--watermark"], (
        "--watermark and the HWID lock are different controls and must not "
        "resolve to the same destination")

    assert "--access" in _build_py_flags()


def test_the_retired_rename_internal_spelling_exists_nowhere():
    """The direct ``--rename-internal`` spelling must stay absent.

    Removed with the rest of the weakening surface on 2026-12-09: internal
    renaming is unconditional where the proof supports it, and the loader's
    opt-in rename gate lives under ``--access rename-internal`` — never a
    bare flag on any subcommand.  A regression here recreates a per-knob
    spelling the consolidation rule forbids.
    """
    parser, subparsers = pipeline_parser()
    for name, sub in subparsers.choices.items():
        for action in sub._actions:
            assert "--rename-internal" not in action.option_strings, (
                "--rename-internal must not exist on the %r subcommand" % name)
    assert "--rename-internal" not in _build_py_flags(), (
        "--rename-internal must not exist on scripts/build.py")


def test_the_audit_reports_flag_removals_are_annotated():
    """A historical report may mention a removed flag, but must say so."""
    for rel in ("docs/AUDIT-HISTORY.md",):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        if "--no-section-split" in text:
            assert "RESOLVED" in text, (
                "%s mentions --no-section-split without a RESOLVED note; "
                "that switch never existed" % rel)
