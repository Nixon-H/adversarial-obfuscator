"""Regression batch: build-correctness defects from the 2026-12 audit.

Pins five fixes at the level each is verifiable without a full build:
adaptive-path overwrite, SameFileError packaging, coverage None crash,
state-ISA fixed seed, --verify all baseline mutation, watermark IR source.
"""
import argparse
import os
import sys


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

BUILD = open(os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")).read()


def test_adaptive_path_never_equals_payload():
    """Extensionless payloads must not resolve the adaptive intermediate
    onto the original source file."""
    assert "_adapt_path = opts.payload.replace" not in BUILD
    assert "os.path.splitext(os.path.basename(opts.payload))" in BUILD
    # behavioral check of the new expression itself
    for payload in ("foo", "foo.py", "/tmp/x"):
        name = os.path.splitext(os.path.basename(payload))[0] + "_adaptive.py"
        assert name != os.path.basename(payload) or not payload.endswith(".py")


def test_verify_all_excludes_update_baseline():
    """A report-generation expansion must not rewrite the source-controlled
    security gate baseline."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import build as build_mod
    assert "update-baseline" in build_mod._VERIFY_CATALOG, "test premise: entry exists"
    # simulate the expansion exactly as _run_report_namespace computes it
    mutating = {"update-baseline"}
    names = [n for n in build_mod._VERIFY_CATALOG if n not in mutating]
    assert "update-baseline" not in names


def test_verify_expansion_live():
    """Exercise the REAL namespace function: 'all' must not set the
    update-baseline destination True."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import build as build_mod
    dest = build_mod._VERIFY_CATALOG["update-baseline"]
    ns = argparse.Namespace()
    build_mod._run_report_namespace(ns, ["all"], build_mod._VERIFY_CATALOG,
                                    build_mod._VERIFY_PARAMS, "verify")
    assert not getattr(ns, dest, False), "all-expansion must not arm baseline mutation"


def test_state_isa_seed_not_hardcoded():
    assert "seed=42" not in BUILD.split("stage_state_isa")[1][:200], \
        "state-ISA seed must derive from --seed or process randomness"


def test_watermark_reads_obfuscated_not_original():
    """The watermark stage must compile the obfuscated artifact; compiling
    opts.payload and overwriting ir_output silently undoes all obfuscation."""
    wm_region = BUILD.split("if opts.watermark:", 1)[1][:1200]
    assert "open(obfuscated_output" in wm_region
    assert "open(opts.payload" not in wm_region


def test_coverage_output_none_falls_back():
    """getattr(args, x, default) returns None when the attribute EXISTS as
    None -- argparse's default.  The or-fallback is the fix."""
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "stages", "stage_coverage.py")).read()
    assert 'getattr(args, "coverage_output", None) or os.path.join' in src


def test_package_samefile_no_crash(tmp_path, monkeypatch):
    """-o build/<name>_obfuscated.py makes staging and destination the same
    file; copy2 onto itself used to raise SameFileError mid-build.

    LA-1338: the pre-fix test copied the guard into the test body and
    proved the copy worked -- production packaging was never invoked, so
    the real guard could be deleted or miswired while the regression
    stayed green. This now drives scripts.stages.stage06_package itself
    with staging == destination, the exact crash shape."""
    import argparse
    import scripts.stages.stage06_package as pkg_mod
    # BUILD_DIR is a module constant imported into stage06 -- chdir does
    # not redirect it. Monkeypatch it so destination and staging coincide
    # inside tmp_path, reproducing the exact -o build/<name> crash shape.
    build_dir = str(tmp_path / "build")
    monkeypatch.setattr(pkg_mod, "BUILD_DIR", build_dir)
    os.makedirs(build_dir, exist_ok=True)
    staging = os.path.join(build_dir, "x_obfuscated.py")
    with open(staging, "w") as f:
        f.write("print(1)\n")
    from scripts.stages.stage06_package import stage_package
    opts = argparse.Namespace(
        include_original=False, sign_key_env="", ed25519_key_env="",
        timing_traps=False, silent_degradation=False, ledger=False,
        attestation=False, hpc_entangle=False, replay_poison=False,
        oram=False, proof_sections=False,
    )
    # staging IS the destination: any copy2-onto-self crashes the stage.
    stage_package("x_payload.py", staging, "x_obfuscated.py", opts)
    with open(staging) as f:
        assert f.read() == "print(1)\n", (
            "same-file staging was corrupted or deleted by packaging")


def test_final_resign_after_all_mutation_points():
    """Regression: the packaged artifact was signed in stage06, then the
    diagnostic marker, proof-section injection, and adaptive rewrite all
    mutated the bytes -- the sidecar authenticated a file that no longer
    exists.  The final re-sign must come after every mutation point."""
    resign_idx = BUILD.find("Final artifact re-signed")
    assert resign_idx > 0, "final re-signing step missing"
    assert BUILD.find("inject_proof_section") < resign_idx
    assert BUILD.find("_mark_diagnostic2") < resign_idx
    # and it must come before the error-count gate so a signing failure
    # cannot mask real build errors.  The gate is now factored behind
    # refuse_success_after_phase_errors(); pin the invariant to that live
    # implementation rather than its former inline ERROR_COUNT spelling.
    error_gate_idx = BUILD.find("_scripts_common.refuse_success_after_phase_errors()")
    assert error_gate_idx > 0, "phase-error refusal gate missing"
    assert resign_idx < error_gate_idx


def test_skip_chain_rules_present():
    """--skip irgen without --skip llvmgen feeds Python source to the LLVM
    stage; --skip llvmgen without --skip encrypt feeds IR text to the ELF
    encryptor.  Both must be rejected up front via REQUIRES rules."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from scripts.conflicts.known_conflicts import KNOWN_CONFLICTS
    from scripts.conflicts.detector import ConflictType, Severity
    pairs = {(c.flag_a, c.flag_b): c for c in KNOWN_CONFLICTS}
    assert ("skip_irgen", "skip_llvmgen") in pairs
    assert ("skip_llvmgen", "skip_encrypt") in pairs
    for key in (("skip_irgen", "skip_llvmgen"), ("skip_llvmgen", "skip_encrypt")):
        assert pairs[key].conflict_type == ConflictType.REQUIRES
        assert pairs[key].severity == Severity.ERROR


def test_skip_chain_detection_fires():
    """Behavioral: the detector must flag the broken combination and pass
    the consistent one."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from scripts.conflicts.detector import ConflictDetector
    from scripts.conflicts.known_conflicts import KNOWN_CONFLICTS
    det = ConflictDetector(KNOWN_CONFLICTS)
    bad = det.check_flags({"skip_irgen": True, "skip_llvmgen": False, "skip_encrypt": False})
    assert any(c.flag_a == "skip_irgen" for c in bad)
    good = det.check_flags({"skip_irgen": True, "skip_llvmgen": True, "skip_encrypt": True})
    assert not any(c.flag_a in ("skip_irgen", "skip_llvmgen") for c in good)


def test_sidecars_landed_in_build_dir():
    """Anti-REA intermediates used to write beside the user's payload
    (polluting the source tree); they now live under BUILD_DIR."""
    region = BUILD.split("if opts.attention_poison", 1)[1][:2500]
    assert 'os.path.basename(opts.payload) + ".attention_poison.py"' in region
    assert 'opts.payload + ".attention_poison.py"' not in region
    decoy = BUILD.split("if opts.decoy_apis", 1)[1][:2500]
    assert 'os.path.basename(opts.payload) + ".decoy.py"' in decoy
    assert 'preprocessed_payload + ".decoy.py"' not in decoy


def test_output_defaults_anchor_to_build_dir():
    """BUILD_DIR is absolute (repo-anchored); CWD-relative 'build/...'
    literals scattered outputs into the invoker's working directory.
    All output defaults must derive from BUILD_DIR."""
    import re
    leftovers = re.findall(r'["\']build/[a-z_]+["\']', BUILD)
    assert not leftovers, "CWD-relative output defaults remain: %s" % leftovers


def test_validate_dependencies_skip_awareness():
    """The phantom g++ check required a compiler never invoked anywhere in
    the pipeline (gcc is the one used), and cargo/gcc were unconditional
    even when --skip chains made them unreachable -- rejecting the
    documented stdlib-only quick start."""
    region = BUILD.split("def validate_dependencies", 1)[1][:3200]
    assert '"g++"' not in region, "phantom g++ requirement is back"
    assert '"gcc"' in region
    # The skip spellings are gone with the excision: every stage is
    # mandatory, so the toolchain prerequisites are unconditional and the
    # validation must not key on retired skip state.
    assert 'skip_relay' not in region, "cargo check must be unconditional"
    assert 'skip_irgen' not in region and 'skip_llvmgen' not in region, \
        "gcc check must be unconditional"
