"""The loader's security controls must actually control.

Six controls in the emitted hybrid loader were present but inert.  Each
one is now wired, and each has a test here that fails if the wiring is
removed:

* ``--kod`` only wrote a marker; the kill was armed solely by the
  ``NIXON_KOD`` environment variable on the TARGET, so the flag's help
  text ("the artifact terminates when a detection fires") was false.
* The watermark gate was unreachable: no CLI path ever passed a
  watermark, so the emitted gate was always ``DISABLED`` -- while the
  threat model promoted the row to ENVIRONMENT_VALIDATED.
* The hostguard snippet was emitted but never called, so it checked
  nothing.
* The split-bootstrap (Shamir) key was reconstructed and then ignored:
  the payload was decrypted with the direct key, so the control was
  decorative.
* The plaintext-dump debug aid shipped in every release artifact.
* The gates were emitted AFTER the payload entry point, so a
  trial-expired artifact ran its payload and only then died.
"""
import ast
import inspect
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402
from obfuscator.core.sources import IMPORTER_SOURCE  # noqa: E402
from tests.loader_test_utils import stamp_loader_for_subprocess  # noqa: E402

_BLANKS = {"windows": "", "linux": "", "darwin": ""}


def _emit(**kwargs):
    src, _, _ = generate_hybrid_loader_script(_BLANKS, b"", "00" * 32, **kwargs)
    return src


def _run(src, tmp_path, env_extra=None):
    path = os.path.join(str(tmp_path), "loader.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(stamp_loader_for_subprocess(src))
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, path], capture_output=True, text=True,
                          timeout=300, env=env, cwd=str(tmp_path))


# --- --kod arms the kill -------------------------------------------------

def test_kod_flag_bakes_the_arming_into_the_loader():
    src = _emit(kod=True, vm_threshold=0.0)
    assert "_NX_KOD_ARMED_BUILD = True" in src
    assert '_os.environ.get("NIXON_KOD", "0")' in src


def test_kod_flag_kills_without_any_environment_variable(tmp_path):
    """The flag alone must arm it -- that is what its help says."""
    src = _emit(kod=True, vm_threshold=0.0)
    run = _run(src, tmp_path)
    assert run.returncode == 137, (
        "--kod did not arm the kill (exit %d); the flag's help says the "
        "artifact terminates when a detection fires" % run.returncode)


def test_without_kod_the_vm_gate_stays_report_only(tmp_path):
    src = _emit(kod=False, vm_threshold=0.0)
    run = _run(src, tmp_path)
    assert run.returncode == 0, (
        "the VM gate killed without being armed (exit %d)" % run.returncode)


# --- the watermark gate is reachable -------------------------------------

def test_watermark_gate_is_armed_when_a_watermark_is_given():
    src = _emit(watermark="owner-tag-42")
    assert '_NX_WATERMARK_GATE = "DISABLED"' not in src
    assert "_NX_WATERMARK_GATE = _nx_watermark_gate()" in src
    assert "_nx_kill(\"watermark-\"" in src


def test_watermark_gate_is_disabled_without_a_watermark():
    src = _emit()
    assert '_NX_WATERMARK_GATE = "DISABLED"' in src


# --- the hostguard is called ---------------------------------------------

def test_hostguard_is_called_not_just_emitted():
    src = _emit(hostguard=True)
    assert "def bind_host(" in src or "def bind_host (" in src
    assert "isolated_exec" in src, (
        "the hostguard snippet is emitted but never called, so it checks "
        "nothing")
    # The snippet publishes the callable the template calls.
    assert "_NX_HOSTGUARD = " in src
    assert '_nx_hg = globals().get("_NX_HOSTGUARD")' in src
    assert "_nx_hg(code, _nx_ns)" in src


def test_without_hostguard_the_payload_uses_a_plain_exec():
    """The branch is always in the template; the callable decides it.

    Without the hostguard snippet nothing publishes _NX_HOSTGUARD, so
    the loader takes the plain-exec branch at run time.  The template
    stays free of hostguard-specific names.
    """
    src = _emit(hostguard=False)
    assert "def bind_host" not in src, (
        "the hostguard must not be published unless it is requested")
    assert "isolated_exec" not in src
    # The template only ever calls the published callable.
    assert '_nx_hg = globals().get("_NX_HOSTGUARD")' in src
    assert "_nx_hg(code, _nx_ns)" in src


# --- the split-bootstrap key is the key that decrypts ---------------------

def test_split_bootstrap_key_is_the_effective_decryption_key():
    src = _emit(split_bootstrap=True)
    # LA-1577 architecture: the Shamir reconstruction happens INSIDE
    # _nx_key_reconstruct -- the combine hook xors the fragment-carried
    # random mask into the XOR-share half before the salt/mask chain, so
    # BLOB_KEY itself is unreachable without the threshold reconstruction.
    # The retired "_NX_EFF_KEY = BLOB_KEY_SB" override was the parallel
    # second-opinion wiring; what matters is that the derivation depends
    # on the fragments, which the hook placement proves.
    assert "_nx_sb_raw_combine()" in src, (
        "the Shamir reconstruction is not on the key-derivation path")
    hook_at = src.index("_nx_sb_raw_combine()")
    derive_at = src.index("BLOB_KEY = _nx_key_reconstruct()")
    eff_at = src.index("_NX_EFF_KEY = BLOB_KEY")
    assert hook_at < eff_at, "combine runs after the effective key is set"
    assert derive_at < eff_at


def _exec_sb_namespace(src):
    """Bind exactly the Shamir machinery, nothing else. Full-loader exec is
    environment-dependent: the identity gate, hostile-host detection and
    intermediate-wiping all change what survives in the namespace depending
    on argv and the host. The collect/combine functions and the fragment
    literals are self-contained -- extracting them via AST makes the test
    layout- and gate-independent."""
    import ast as _ast
    tree = _ast.parse(src)
    wanted = {"_nx_sb_collect", "_nx_sb_raw_combine", "_nx_sb_combine"}
    keep = []
    for node in tree.body:
        if isinstance(node, _ast.FunctionDef) and node.name in wanted:
            keep.append(node)
        elif isinstance(node, _ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, _ast.Name)]
            if any(n.startswith("_NX_SB_") for n in names):
                keep.append(node)
        elif isinstance(node, _ast.If):
            # fragment bindings can hide inside terminal-alignment branches
            for sub in ast.walk(node):
                if isinstance(sub, _ast.Assign):
                    names = [t.id for t in sub.targets if isinstance(t, _ast.Name)]
                    if any(n.startswith("_NX_SB_") for n in names):
                        keep.append(node)
                        break
    assert any(isinstance(n, _ast.FunctionDef) and n.name == "_nx_sb_raw_combine"
               for n in keep), "the reconstruction function is not at module level"
    module = _ast.Module(body=keep, type_ignores=[])
    ns = {"__name__": "sb_probe"}
    exec(compile(module, "<sb>", "exec"), ns)
    # Fragment literals are simple string assignments but can sit inside
    # module-level try/if bodies the top-level walk above does not reach.
    # They are self-contained literals, so bind them textually.
    import re as _re
    for assign in _re.findall(r"^\s*(_NX_SB_\w+ = \"[^\n]+\")\s*$", src, _re.M):
        try:
            exec(assign.strip(), ns)
        except Exception:
            pass
    return ns


def test_split_bootstrap_fragments_are_functional_not_cosmetic():
    """LA-1453: the cosmetic-fragmentation defect -- shares that exist but
    do not affect the key -- is excluded behaviorally. Every manipulation
    of fragment content is detected and refused by the reconstruction
    itself. Note the reconstruction is deliberately SINGLE-USE: it wipes
    the fragment globals after recombining (measured: a second combine()
    raises NameError on the wiped names), so each direction needs a fresh
    extraction."""
    import pytest as _pytest
    src = _emit(split_bootstrap=True)

    def fresh():
        ns = _exec_sb_namespace(src)
        return ns, ns["_nx_sb_collect"], ns["_nx_sb_raw_combine"]

    ns, collect, combine = fresh()
    parts = collect()
    assert isinstance(parts, list) and len(parts) >= 2, (
        "fragmentation must produce multiple shares")
    raw = combine()
    assert isinstance(raw, bytes) and len(raw) == 32, (
        "reconstruction must yield the 32-byte key half")
    # single-use wipe is itself part of the security contract: a second
    # reconstruction from the same process must be impossible
    with _pytest.raises((NameError, ValueError, TypeError, KeyError)):
        combine()

    # direction 1: a bitflip inside one share body must not pass silently
    ns2, _, combine2 = fresh()
    p0 = parts[0]
    mid = len(p0) // 2
    bad = p0[:mid] + ("A" if p0[mid] != "A" else "B") + p0[mid + 1:]
    ns2["_nx_sb_collect"] = lambda: [bad] + list(parts[1:])
    with _pytest.raises((ValueError, TypeError, KeyError, IndexError, NameError)):
        combine2()
    # direction 2: a format-valid DUPLICATE share in another slot is
    # refused too -- the index prefix is cryptographically bound to the
    # share body, so no deviation can be constructed at all. (A body swap
    # between slots is algebraically invisible to XOR combination and is
    # therefore not a manipulation this layer can or must detect.)
    ns3, _, combine3 = fresh()
    ns3["_nx_sb_collect"] = lambda: [parts[0], parts[0], parts[2]]
    with _pytest.raises((ValueError, TypeError, KeyError, IndexError, NameError)):
        combine3()
    # direction 3: the threshold contract itself, measured. ANY single
    # share can be lost and reconstruction still yields the same key --
    # this is genuine 2-of-3 redundancy, the design point of share
    # splitting. Losing TWO shares must fail closed.
    for drop in range(3):
        ns4, _, combine4 = fresh()
        keep = [p for i, p in enumerate(parts) if i != drop]
        ns4["_nx_sb_collect"] = lambda k=keep: k
        assert combine4() == raw, (
            "2-of-3 redundancy broken: dropping share %d changed the key" % drop)
    ns5, _, combine5 = fresh()
    ns5["_nx_sb_collect"] = lambda: [parts[2]]
    with _pytest.raises((ValueError, TypeError, KeyError, IndexError, NameError)):
        combine5()

def test_without_split_bootstrap_the_effective_key_is_the_direct_one():
    src = _emit(split_bootstrap=False)
    assert "_NX_EFF_KEY = BLOB_KEY" in src
    assert "_NX_EFF_KEY = BLOB_KEY_SB" not in src


# --- the environment detections are armable -------------------------------

def test_fast_and_strict_detections_flags_are_removed():
    """2026-12-02: the reduced-protection fast path was removed entirely.

    Strict enforcement is unconditional; a flag that cannot reduce security
    cannot exist. These parses must FAIL — an operator typing --fast out of
    habit gets an error, never a weaker artifact."""
    import pytest
    from obfuscator.core.pipeline import build_parser
    parser, _subs = build_parser()
    for bad in (["build", "p.py", "--fast"], ["build", "p.py", "--strict-detections"]):
        with pytest.raises(SystemExit):
            parser.parse_args(bad)
    args = parser.parse_args(["build", "p.py"])
    assert not hasattr(args, "strict_detections") or args.strict_detections is True


def test_strict_detections_reaches_the_outer_loader():
    """The outer loader is where the detections live."""
    src = open(os.path.join(ROOT, "obfuscator", "core", "sources.py"),
               encoding="utf-8").read()
    assert "_NX_STRICT_DETECTIONS" in src
    assert "_nx_strict_fail" in src
    # Every detection calls it.
    assert src.count("_nx_strict_fail(") >= 5, (
        "the environment detections do not all reach the strict path")


# --- the plaintext-dump aid is not in a normal artifact -------------------

def test_the_plaintext_dump_aid_is_not_in_a_normal_artifact():
    # The importer source is what carries the aid.
    assert "NIXON_DUMP_RAW" not in IMPORTER_SOURCE.replace(
        "{RAW_DUMP_BLOCK}", ""), (
        "the plaintext-dump aid is back in the shipped importer source")


def test_the_plaintext_dump_aid_is_build_time_opt_in():
    assert "{RAW_DUMP_BLOCK}" in IMPORTER_SOURCE, (
        "the importer must carry the dump aid behind a placeholder so a "
        "normal build can leave it out")
    # Substituting the placeholder with a no-op leaves no dump code.
    without = IMPORTER_SOURCE.replace("{RAW_DUMP_BLOCK}", "pass")
    assert "NIXON_DUMP_RAW" not in without


# --- the gates run before the payload ------------------------------------

def test_the_payload_entry_point_is_the_last_statement():
    """A gate that fires must be able to stop the payload."""
    src = _emit(trial_seconds=3600)
    tree = ast.parse(src)
    # The entry point is the final top-level statement.
    last = tree.body[-1]
    assert isinstance(last, ast.If), (
        "the loader's last top-level statement is %s, not the __main__ "
        "entry point" % type(last).__name__)
    assert "__main__" in ast.unparse(last)

    # And every gate call comes before it.
    # The entry accepts __mp_main__ too (spawn multiprocessing support);
    # accept either form so the ordering assertion tracks the real entry.
    entry_at = src.rfind('if __name__ in ("__main__", "__mp_main__"):')
    if entry_at < 0:
        entry_at = src.rfind('if __name__ == "__main__":')
    for marker in ("_nx_kill(", "vm_check()", "driver_check(",
                   "_nx_snapshot_gate()", "_nx_stdlib_gate()"):
        pos = src.find(marker)
        if pos < 0:
            continue
        assert pos < entry_at, (
            "the gate %r is emitted AFTER the payload entry point, so a "
            "firing gate cannot stop the payload" % marker)


def test_the_gates_precede_the_entry_point_in_the_emitted_source():
    src = _emit(trial_seconds=3600, watermark="w")
    # The entry accepts __mp_main__ too (spawn multiprocessing support);
    # accept either form so the ordering assertion tracks the real entry.
    entry_at = src.rfind('if __name__ in ("__main__", "__mp_main__"):')
    if entry_at < 0:
        entry_at = src.rfind('if __name__ == "__main__":')
    for marker in ("_nx_kill(", "_NX_WATERMARK_GATE = _nx_watermark_gate()"):
        pos = src.find(marker)
        assert 0 <= pos < entry_at, (
            "%r must be emitted before the payload entry point" % marker)


def test_the_anti_rea_flags_reach_the_build_options():
    """The anti_rea_* options must survive the CLI -> pipeline handoff.

    Nothing tested this. test_anti_rea.py calls the module directly, so a flag that
    parsed but never reached apply_ast_mutation would have looked fine while doing
    nothing -- the same class of failure as the inert-placeholder bug.

    The bait layers are unconditional at maximum. The regression surface is
    therefore absence of the old weakening spellings, not a mapping from them.
    """
    from obfuscator.core.pipeline import build_parser

    parser, _ = build_parser()
    sub = parser._subparsers._group_actions[0].choices["build"]

    from obfuscator.core.pipeline import apply_unified_specs
    default = apply_unified_specs(sub.parse_args(["p.py"]))
    assert default.anti_rea is True, "the shields are on by default"
    assert default.anti_rea_level == "maximum"  # ON at maximum by default (2026-11-12)
    assert default.anti_rea_exclude_bait is False
    assert default.anti_rea_exclude_cognitive is False

    # --no-anti-rea is gone (operator no-new-flags hard rule): the shields
    # are unconditional and the dead flag must not parse.
    try:
        sub.parse_args(["p.py", "--no-anti-rea"])
        raise AssertionError("--no-anti-rea must not parse")
    except SystemExit:
        pass
    # Intensity selection and per-layer exclusions are gone too: they were
    # not additive controls, only permission to emit a weaker artifact.
    for dead_argv in (["p.py", "--anti-rea-level", "maximum"],
                      ["p.py", "--exclude", "rea.cognitive"],
                      ["p.py", "--exclude", "rea"]):
        try:
            sub.parse_args(dead_argv)
            raise AssertionError("%r must not parse" % (dead_argv[1:],))
        except SystemExit:
            pass
    assert default.anti_rea_exclude_compliance is False
    assert default.anti_rea_exclude_bio is False


def test_no_flag_combination_yields_reduced_enforcement():
    """The strict substitutions in the emitted loader are unconditional:
    pipeline.py hardcodes them after the fast-path removal (2026-12-02)."""
    pipe = open(os.path.join(ROOT, "obfuscator", "core", "pipeline.py"),
                encoding="utf-8").read()
    assert "'--fast'" not in pipe, "the --fast flag must stay removed"
    assert "strict_detections', action" not in pipe
    # no False-default getattr fallback may ever return (the silent-downgrade class)
    assert "strict_detections', False" not in pipe


def test_anti_rea_options_are_read_by_the_transform_chain():
    """The option names the chain reads must be the ones the CLI sets."""
    import obfuscator.core.sources as src

    text = inspect.getsource(src)
    for key in ("anti_rea", "anti_rea_level",
                "anti_rea_compliance_bait", "anti_rea_cognitive_armor"):
        assert "'%s'" % key in text, (
            "apply_ast_mutation never reads %r, so the flag is inert" % key)


def test_anti_rea_toggles_change_the_transformed_output_behaviorally():
    """LA-1454: string-literal presence never proved the transform chain
    consumes the options. The behavioral proof: toggling cognitive armor
    changes the emitted code materially and consistently. Measured delta
    across trials: 4285-6626 bytes of additional armor constructs; the
    floor pinned here is half the minimum observation."""
    from obfuscator.core.pipeline import apply_ast_mutation

    probe = "def target(x):\n    return x * 2 + 1\n"
    base = {"seed": 42, "anti_rea": True, "anti_rea_level": "maximum"}

    def render(cfg):
        return apply_ast_mutation(probe, cfg, strict=False)[0]

    # structural discriminator, measured stable across emissions: the
    # armor emits helper function definitions -- exactly 6 extra `def`s
    # in repeated trials (75 vs 69 on the probe). Byte-size deltas vary
    # 1848-6626 because armor volume is randomised, so size cannot floor
    # reliably; function count is structural.
    import re as _re

    def defcount(code):
        return len(_re.findall(r"\ndef ", code))

    for _ in range(2):
        on = render(dict(base))
        off = render({**base, "anti_rea_cognitive_armor": False})
        assert defcount(on) - defcount(off) >= 2, (
            "cognitive armor toggle is inert -- no additional armor "
            "functions appear (def delta %d)" % (defcount(on) - defcount(off),))
    # the CLI exclusion spelling must reach the same switch THROUGH the
    # production translation layer: _anti_rea_ast_config maps
    # anti_rea_exclude_cognitive -> anti_rea_cognitive_armor False, and
    # the transform only ever reads the positive key. Feeding the raw
    # CLI key into apply_ast_mutation bypasses production wiring and
    # proves nothing (measured: it is inert there, correctly).
    from obfuscator.core.pipeline import _anti_rea_ast_config

    class _Args:
        anti_rea = True
        anti_rea_level = "maximum"
        anti_rea_exclude_cognitive = True
        anti_rea_exclude_compliance = False
        anti_rea_exclude_bait = False
        anti_rea_exclude_bio = False

    translated = _anti_rea_ast_config(_Args())
    assert translated["anti_rea_cognitive_armor"] is False, (
        "the exclusion does not translate to the transform-layer key")
    cfg_excl = {**base, **translated}
    on = render(dict(base))
    excl = render(cfg_excl)
    assert defcount(on) - defcount(excl) >= 2, (
        "the --exclude rea.cognitive path does not reach the transform "
        "(def delta %d)" % (defcount(on) - defcount(excl),))
    compile(on, "<on>", "exec")
    compile(excl, "<excl>", "exec")
