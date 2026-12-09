"""Regression tests: the counter-REA CLI flags must control real behaviour.

Audit lineage: the ``--no-anti-rea`` / dedicated ``--exclude-rea*`` family was found (the dedicated flags were later removed per the operator no-new-flags rule; the generic --exclude rea.* namespace carries the wiring)
parsing cleanly with zero consuming references -- a operator could pass
``--no-anti-rea`` and ship a fully baited artefact, or pass nothing and ship
an unbaited one, and neither build nor operator could tell.  These tests pin
the whole chain the flags now travel:

    CLI argv -> argparse dests -> apply_unified_specs merging
    -> _anti_rea_ast_config keys -> every payload-mutation dict in
       build_project (ast_options, fallback_opts, _native_ast_opts)
    -> apply_ast_mutation -> the AntiReaInjector layers in the output

plus the two removals the same audit forced:

  * ``--exclude-android`` is gone because the Android build it claimed to
    skip went away with the Nuitka farm -- the surviving Cython matrix has
    no Android entry, which these tests lock in both directions (the parser
    rejects the flag AND the matrix stays android-free);
  * no ``--strip-all``/``--defined-only`` flags exist, because stripping in
    the local compile is already unconditionally ``strip --strip-all`` --
    the fullest level -- so a flag would have nothing to control.  That
    unconditionality is pinned here instead.
"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import (  # noqa: E402
    _anti_rea_ast_config,
    apply_unified_specs,
    build_parser,
)
from obfuscator.core.sources import apply_ast_mutation  # noqa: E402

PIPELINE_SRC = os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "core", "pipeline.py")
UTILS_SRC = os.path.join(os.path.dirname(__file__), "..",
                         "obfuscator", "core", "utils.py")

SOURCE = "def add(a, b):\n    return a + b\nprint(add(1, 2))\n"


def _parse(argv):
    """Parse argv exactly the way main() does before building."""
    parser, _subparsers = build_parser()
    args = parser.parse_args(argv)
    apply_unified_specs(args)
    return args


def _config(argv):
    return _anti_rea_ast_config(_parse(argv))


def _mutated(argv, source=SOURCE):
    """Run the real AST pipeline with the anti-REA keys the CLI yields."""
    cfg = _config(argv)
    out, _ = apply_ast_mutation(source, {"seed": 42, **cfg}, strict=True)
    compile(out, "<mutated>", "exec")
    return out


# ── parser composition: defaults and --no-anti-rea ──────────────────────

def test_default_build_has_every_shield_on():
    cfg = _config(["build", "x.py"])
    assert cfg["anti_rea"] is True
    assert cfg["anti_rea_compliance_bait"] is True
    assert cfg["anti_rea_cognitive_armor"] is True
    assert cfg["anti_rea_classifier_bait"] is True


def test_no_anti_rea_flag_does_not_parse():
    # Operator hard rule: the shields are unconditional, the weakening
    # switch must not exist.
    for dead in ("--no-anti-rea", "--anti-rea"):
        try:
            _parse(["build", "x.py", dead])
            raise AssertionError("%s must not parse" % dead)
        except SystemExit:
            pass
    assert _config(["build", "x.py"])["anti_rea"] is True


def test_anti_rea_level_is_fixed_at_maximum():
    # The level ladder is gone with the excision: maximum is the only
    # posture, and the selection spelling must fail to parse.
    assert _config(["build", "x.py"])["anti_rea_level"] == "maximum"
    for dead in ("stealth", "balanced", "maximum"):
        try:
            _parse(["build", "x.py", "--anti-rea-level", dead])
            raise AssertionError("--anti-rea-level must not parse")
        except SystemExit:
            pass


# ── the exclusion family is gone entirely ────────────────────────────────
#
# The 2026-12 operator rule removed every weakening input: the bait layers
# are unconditional, so there is no `--exclude` surface in any spelling.
# What these tests pin now is the ABSENCE the earlier behaviour tests
# depended on being impossible to express.

def test_exclude_spellings_do_not_parse():
    for argv in (
        ["build", "x.py", "--exclude", "rea"],
        ["build", "x.py", "--exclude", "rea.bio"],
        ["build", "x.py", "--exclude", "rea.cognitive"],
        ["build", "x.py", "--exclude", "rea.compliance"],
        ["build", "x.py", "--exclude", "rea.bio", "--exclude", "rea.compliance"],
    ):
        try:
            _parse(argv)
            raise AssertionError("%r must not parse" % (argv,))
        except SystemExit:
            pass


def test_default_config_carries_every_bait_layer_unconditionally():
    cfg = _config(["build", "x.py"])
    assert cfg["anti_rea_compliance_bait"] is True
    assert cfg["anti_rea_cognitive_armor"] is True
    assert cfg["anti_rea_classifier_bait"] is True
    assert cfg["anti_rea"] is True


# ── behaviour: the keys must change what the mutation emits ─────────────

def _exec_output(code):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(code, "<t>", "exec"), {"__name__": "__main__"})
    return buf.getvalue()


def test_default_build_injects_the_classifier_bait_corpus():
    out = _mutated(["build", "x.py"])
    assert "_interlockSafetyCorpus" in out


def test_anti_rea_cannot_be_disabled():
    # --no-anti-rea is gone (operator hard rule); every build carries the
    # full bait corpus.  The dead spelling is rejected by the parser.
    out = _mutated(["build", "x.py"])
    assert "_interlockSafetyCorpus" in out
    try:
        _parse(["build", "x.py", "--no-anti-rea"])
        raise AssertionError("--no-anti-rea must not parse")
    except SystemExit:
        pass


def test_no_composition_removes_the_bait_layers():
    # There is no input that strips the bait corpus out of a build: the
    # default output carries it, and the spelling that used to remove it
    # fails to parse (pinned above).
    out = _mutated(["build", "x.py"])
    assert "_interlockSafetyCorpus" in out
    assert len(out) > len(SOURCE) * 10


def test_the_injection_never_changes_payload_semantics():
    for argv in (["build", "x.py"],):
        assert _exec_output(_mutated(argv)) == "3\n"


# ── wiring: every payload-mutation dict in build_project shares the keys ──

def test_both_bytecode_mutation_dicts_merge_the_shared_resolver():
    """fallback_opts and ast_options must carry the keys; native must not.

    The sectioned path compiles the shipped payload with fallback_opts and
    the non-sectioned path with ast_options; before the wiring fix the
    sectioned dict had no anti-REA keys at all, so the flags were honoured
    only on the path almost nobody builds with.  A regression here re-deads
    the flags on the default build.

    The native dict is deliberately excluded (measured: bait through
    Cython + the C transform costs 45x compile time and 19x blob size --
    the exclusion flags are already satisfied on a path that emits no
    bait).  Pin both halves so the decision cannot drift silently in
    either direction.
    """
    # LA-1463: the pre-fix test sliced source text using hard-coded
    # closing-brace indentation -- a reformat false-fails and a merge moved
    # outside the slice false-passes. Inspect the runtime dictionaries
    # structurally instead: parse pipeline.py and check the `**` unpacking
    # entries of each dict literal, which is exact regardless of layout.
    import ast as _ast
    src = open(PIPELINE_SRC, encoding="utf-8").read()
    tree = _ast.parse(src)

    def dict_unpackings(target_name):
        found = []
        for node in _ast.walk(tree):
            if not (isinstance(node, _ast.Assign)
                    and isinstance(node.value, _ast.Dict)):
                continue
            names = [t.id for t in node.targets if isinstance(t, _ast.Name)]
            if target_name not in names:
                continue
            for key, val in zip(node.value.keys, node.value.values):
                if key is None and isinstance(val, _ast.Call) \
                        and isinstance(val.func, _ast.Name):
                    found.append(val.func.id)
        return found

    assert "_anti_rea_ast_config" in dict_unpackings("fallback_opts"), (
        "fallback_opts lost the anti-REA merge -- the flags are dead again "
        "on the default sectioned path")
    assert "_anti_rea_ast_config" in dict_unpackings("ast_options"), (
        "ast_options lost the anti-REA merge")
    assert "_anti_rea_ast_config" not in dict_unpackings("_native_ast_opts"), (
        "native path bait regression: measured 45x compile-time cost -- "
        "see the comment in _native_ast_opts")


def test_anti_rea_config_keys_are_exactly_the_injector_contract():
    # sources.py reads exactly these keys; a rename on either side
    # silently re-deads the flags.
    cfg = _config(["build", "x.py"])
    assert set(cfg) == {"anti_rea", "anti_rea_level",
                        "anti_rea_compliance_bait",
                        "anti_rea_cognitive_armor",
                        "anti_rea_classifier_bait",
                        "attention_poison"}
    sources = open(os.path.join(os.path.dirname(__file__), "..",
                                "obfuscator", "core", "sources.py"),
                   encoding="utf-8").read()
    for key in cfg:
        assert "options.get('%s'" % key in sources, key


# ── --exclude-android: removed because there is nothing it could skip ────

def test_build_farm_parser_rejects_exclude_android():
    parser, _subparsers = build_parser()
    import pytest
    with pytest.raises(SystemExit):
        parser.parse_args(["build-farm", "--exclude-android"])


def test_farm_matrix_has_no_android_entries():
    # The removal rationale, locked: the flag only ever configured the
    # Nuitka farm's QEMU/android matrix entries.  If an Android job ever
    # returns to the matrix this test fails -- and the flag discussion must
    # be re-opened with it, because then there WOULD be something to skip.
    src = open(UTILS_SRC, encoding="utf-8").read()
    matrix_at = src.index("matrix:")
    steps_at = src.index("steps:", matrix_at)
    matrix_block = src[matrix_at:steps_at]
    assert "android" not in matrix_block.lower()


def test_no_dead_strip_or_defined_only_flags_exist():
    # The audit expected --strip-all/--defined-only flags and they do not
    # exist anywhere in the parser surface: stripping in the local compile
    # is already unconditionally `strip --strip-all` (the fullest level),
    # so a flag would have nothing to control.  Pin both halves of that:
    # the flags stay absent, and the strip invocation stays unconditional.
    parser, subparsers = build_parser()
    surface = set()
    for sub in subparsers.choices.values():
        for action in sub._actions:
            surface.update(o for o in action.option_strings)
    assert "--strip-all" not in surface
    assert "--defined-only" not in surface
    src = open(PIPELINE_SRC, encoding="utf-8").read()
    assert '"--strip-all", _built' in src
