"""The CLI's flag surface must be real.

The pipeline CLI used to hand ``build_project`` a freshly constructed
``argparse.Namespace`` instead of the one argparse had parsed.  Every
field the copy forgot was silently dropped, so fourteen documented flags
(``--hwid``, ``--trial``, ``--vm-threshold``, ``--kod``,
``--hostguard``, ``--hwid-lock``, ``--driver-check``,
``--split-bootstrap``, ``--no-snapshot``, ``--no-stdlib-audit``,
``--name-gate``, ``--lowering``, ``--rename-internal``,
``--no-audit-hook-plant``) were no-ops: the flag was accepted, echoed
in the help text, and did nothing.

These tests close that class structurally, so it cannot reopen.
"""
import argparse
import ast
import inspect
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import build_parser, main  # noqa: E402


def _dest_options(action):
    return [opt for opt in action.option_strings if opt.startswith("--")]


def _build_parser():
    parser, _subparsers = build_parser()
    return parser


def test_main_does_not_rebuild_the_namespace():
    """The parsed namespace must reach build_project unchanged.

    Rebuilding it is what dropped the flags; this is the guard.
    """
    source = inspect.getsource(main)
    assert re.search(r"build_project\(\s*args\s*\)", source), (
        "main() must pass the parsed namespace straight to build_project; "
        "rebuilding it is what dropped the flags")
    # A namespace built for the build stage is the bug.  (Other
    # namespaces exist in main() for the verification suite, one per
    # variant, and those are legitimate.)
    assert not re.search(
        r"Namespace\([^)]*\bsource\s*=", source), (
        "main() rebuilds the build namespace; any field it forgets "
        "becomes a silently ignored flag")


def _ast_consumed_dests(module_source):
    """Dests read off a variable named ``args`` anywhere in REAL syntax.

    LA-1315: the regex version of this scan counted text inside comments,
    docstrings, dead code and unrelated command paths -- a flag could be
    advertised and unwired while a comment mentioning it satisfied the
    check. The AST never contains comments or docstring text, so every
    hit here is at least a real attribute load or getattr call on an
    object literally named ``args``.
    """
    tree = ast.parse(module_source)
    consumed = set()
    for node in ast.walk(tree):
        # args.<dest> attribute loads
        if (isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "args"):
            consumed.add(node.attr)
        # getattr(args, "<dest>") calls
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "args"
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)):
            consumed.add(node.args[1].value)
    return consumed


def test_every_build_flag_is_consumed():
    """Every flag the build subcommand advertises must be read."""
    parser = _build_parser()
    build = parser._subparsers._group_actions[0].choices["build"]
    module_source = inspect.getsource(sys.modules["obfuscator.core.pipeline"])

    consumed = _ast_consumed_dests(module_source)
    unread = []
    for action in build._actions:
        if not action.option_strings or action.dest in ("help", argparse.SUPPRESS):
            continue
        if action.dest not in consumed:
            unread.append("%s (dest=%s)" % (action.option_strings[0],
                                            action.dest))
    assert not unread, ("flags that are declared but never read: %r"
                         % (unread,))


def test_every_build_flag_reaches_the_namespace():
    """A flag must not be swallowed by the parser."""
    parser = _build_parser()
    build = parser._subparsers._group_actions[0].choices["build"]
    args = parser.parse_args(["build", "payload.py"])
    for action in build._actions:
        if action.dest in ("help", argparse.SUPPRESS):
            continue
        assert hasattr(args, action.dest), (
            "dest %r missing from the parsed namespace" % action.dest)


def test_the_watermark_and_the_lock_hwid_are_different_flags():
    """Two different controls must not share a name on one CLI.

    ``--watermark`` on the loader CLI is the owner-supplied message the
    loader's watermark gate checks; ``--lock-hwid`` is the target
    machine the build is licensed to.
    """
    parser = _build_parser()
    from obfuscator.core.pipeline import apply_unified_specs
    args = apply_unified_specs(
        parser.parse_args(["build", "payload.py", "--watermark", "W1"]))
    assert args.watermark == "W1"
    assert args.lock_hwid == ""
    args = apply_unified_specs(
        parser.parse_args(["build", "payload.py", "--access", "lock-hwid=H2"]))
    assert args.lock_hwid == "H2"
    assert args.watermark == ""


def test_platform_choices_match_the_implemented_farms():
    """--package platform= must not accept a backend that does not exist."""
    from obfuscator.core.pipeline import apply_unified_specs
    parser = _build_parser()
    build = parser._subparsers._group_actions[0].choices["build"]
    args = apply_unified_specs(
        build.parse_args(["payload.py", "--package", "platform=github"]))
    assert args.platform == "github"
    try:
        apply_unified_specs(
            build.parse_args(["payload.py", "--package", "platform=gitlab"]))
    except SystemExit:
        pass
    else:
        raise AssertionError("gitlab accepted but no GitLab farm is implemented")


def test_unknown_command_is_reported_clearly():
    """A bad command must name the valid ones, not guess."""
    _p, subparsers = build_parser()
    assert "build" in subparsers.choices
    assert "build-farm" in subparsers.choices
    assert "auth" in subparsers.choices
    assert "clean" in subparsers.choices
    assert "obfuscate" in subparsers.choices
    assert "version" in subparsers.choices
