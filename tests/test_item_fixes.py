"""Tests for Item 13, 16, 31, 40, 45, 46, 60, 64, 67, 68, 70, 72, 74 fixes."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ast


# ── Item 13: Variant pool ────────────────────────────────────────────
# runtime/src/variant_pool.rs is archived (it had no call path from
# init_runtime — see archive/rust-runtime/README.md), so the two
# structural checks on that file moved with it to
# archive/rust-runtime/tests/test_item_fixes_variant_pool.py.

# ── Item 16: JIT templates ────────────────────────────────────────────
def test_dynamic_code_generator_rust_jit():
    from obfuscator.core.transforms import DynamicCodeGenerator
    gen = DynamicCodeGenerator(use_rust_jit=True)
    assert gen.use_rust_jit is True
    # Check that _make_rust_jit_wrapper produces expected output
    wrapper = gen._make_rust_jit_wrapper(
        ast.parse("def foo(x): return x + 1").body[0],
        "def foo(x): return x + 1",
        42,
        "_nx_tmpl_0"
    )
    assert "base64.b64decode" in wrapper
    assert "subprocess" in wrapper
    assert "RUNTIME_JIT_BIN" in wrapper


# Item 31 (AES-CTR/XOR build streams) was removed with the streams
# themselves 2026-11-29: audit-verified zero production consumers.
# The live artifact-core AEAD is covered in test_crypto_fallback.py.


# ── Item 40: Relay attestation ────────────────────────────────────────
def test_relay_cargo_toml_has_attestation():
    with open("relay/Cargo.toml") as f:
        content = f.read()
    assert "attestation" in content
    assert "default = [\"attestation\"]" in content


def test_relay_attestation_module():
    """Verify attestation module exists in relay."""
    assert os.path.exists("relay/src/attestation.rs")
    # Verify lib.rs has attestation module declaration
    with open("relay/src/lib.rs") as f:
        content = f.read()
    assert 'pub mod attestation' in content


# ── Item 45: Provenance replacement ───────────────────────────────────
def test_provenance_replace_mode():
    from scripts.stages.stage07_advanced_protection import stage_provenance_removal
    assert hasattr(stage_provenance_removal, "__call__")


def test_provenance_replacement():
    from obfuscator.provenance import replace_error_messages
    code = '''
def test():
    msg = "Error: something failed"
    return msg
'''
    tree = ast.parse(code)
    tree = replace_error_messages(tree)
    unparsed = ast.unparse(tree)
    assert "E0001" in unparsed or "E000" in unparsed


# ── Item 46: Adaptive classifier loop ─────────────────────────────────
def test_adaptive_classifier_loop_exists():
    from scripts.stages.stage07_advanced_protection import stage_adaptive_classifier_loop
    assert hasattr(stage_adaptive_classifier_loop, "__call__")


# ── Item 60: SMT validation ───────────────────────────────────────────


def test_smt_validation_reports_missing_z3_as_a_capability_failure():
    """Dependency-independent boundary: absence is explicit, never silent."""
    probe = r'''
import sys
class BlockZ3:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "z3" or fullname.startswith("z3."):
            raise ImportError("blocked for capability-boundary test")
        return None
sys.meta_path.insert(0, BlockZ3())
from scripts.z3_optional import z3
assert not z3
try:
    z3.Solver()
except RuntimeError as exc:
    assert "z3-solver is required" in str(exc)
else:
    raise AssertionError("missing z3 did not fail explicitly")
print("missing-z3-explicit")
'''
    run = subprocess.run([sys.executable, "-c", probe], cwd=os.getcwd(),
                         capture_output=True, text=True, timeout=15)
    assert run.returncode == 0, run.stderr
    assert "missing-z3-explicit" in run.stdout


def test_smt_validator_real_z3():
    # z3-backed proof evidence is isolated from the dependency-independent
    # capability-boundary test above.
    import pytest
    pytest.importorskip("z3")
    from scripts.validation.smt_validator import SMTValidator
    from irgen.compile import compile_py_to_ir
    source = "def f(x, y): return x + y"
    ir_module = compile_py_to_ir(source)
    validator = SMTValidator(timeout_ms=30000)
    result = validator.validate_source_vs_ir(source, ir_module)
    # A trivially identity-preserving lowering must PROVE equivalent --
    # `or result.error` let a failed proof pass as long as it failed noisily.
    assert result.equivalent, (
        "identity lowering not proven equivalent: %r" % (result.error,))


# ── Item 64: Challenge-response ───────────────────────────────────────
def test_challenge_response_module():
    from scripts.runtime.challenge_response import ChallengeResponse
    cr = ChallengeResponse(timeout=5.0)
    challenge = cr.create_challenge("peer1")
    assert challenge is not None
    assert len(challenge.challenge_data) > 0


def test_challenge_response_roundtrip():
    from scripts.runtime.challenge_response import ChallengeResponse
    cr = ChallengeResponse(timeout=5.0)
    challenge = cr.create_challenge("peer1")
    response = cr.respond_to_challenge("peer1", challenge)
    assert response is not None
    # A valid in-time challenge must succeed -- the old `if response.success`
    # guard let a failing responder skip the verification assertion entirely.
    assert response.success
    assert cr.verify_response(challenge, response)


def test_challenge_response_independent_peers_not_circular():
    """LA-1438: one instance creating, answering and verifying its own
    challenge is circular self-verification -- a shared implementation
    error passes trivially. Two independent instances sharing only the
    secret must interoperate: challenger creates, responder answers,
    challenger verifies."""
    import os
    from scripts.runtime.challenge_response import ChallengeResponse
    secret = os.urandom(32)
    challenger = ChallengeResponse(timeout=5.0, shared_secret=secret)
    responder = ChallengeResponse(timeout=5.0, shared_secret=secret)
    challenge = challenger.create_challenge("responder")
    assert challenge is not None
    response = responder.respond_to_challenge("responder", challenge)
    assert response is not None and response.success
    assert challenger.verify_response(challenge, response), (
        "independent same-secret peers cannot interoperate -- the protocol "
        "is circular self-verification")


def test_challenge_response_wrong_secret_refused():
    """The negative direction LA-1438 requires: a responder keyed with a
    DIFFERENT secret must fail verification -- an always-accept verifier
    passes the positive test trivially."""
    import os
    from scripts.runtime.challenge_response import ChallengeResponse
    challenger = ChallengeResponse(timeout=5.0, shared_secret=os.urandom(32))
    attacker = ChallengeResponse(timeout=5.0, shared_secret=os.urandom(32))
    challenge = challenger.create_challenge("responder")
    response = attacker.respond_to_challenge("responder", challenge)
    if response is not None:
        assert not challenger.verify_response(challenge, response), (
            "a wrong-key response verified -- the verifier accepts anything")


def test_challenge_response_pairwise():
    from scripts.runtime.challenge_response import ChallengeResponse
    cr = ChallengeResponse(timeout=5.0)
    results = cr.run_pairwise(["alice", "bob", "charlie"])
    assert len(results) == 3


# ── Item 67: Symbolic exec scoring ────────────────────────────────────
def test_symbolic_resistance_enhanced():
    from scripts.metrics.resilience import compute_symbolic_resistance
    import ast as ast_mod
    orig = ast_mod.parse("def f(x): return x + 1")
    prot = ast_mod.parse("""
def f(x):
    if x > 0 and x < 100:
        return x + 1
    return x - 1
""")
    result = compute_symbolic_resistance(orig, prot)
    assert "original_recursion_depth" in result
    assert "protected_recursion_depth" in result
    assert "original_loop_bound_estimate" in result
    assert "protected_loop_bound_estimate" in result
    assert "original_feasible_paths" in result
    assert "protected_feasible_paths" in result
    assert result["resistance_score"] >= 0.0


# ── Item 68: ROP runtime execution ────────────────────────────────────
def test_rop_runtime_source_generation():
    from scripts.rop.rop_compiler import GadgetFinder, RopCompiler, PayloadDisperser
    finder = GadgetFinder()
    finder.find_gadgets()
    compiler = RopCompiler(finder=finder)
    code = "def f(a, b): return a + b"
    tree = ast.parse(code)
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef):
            chain = compiler.compile(fn)
            disperser = PayloadDisperser()
            key = b"k" + b"e" * 31
            # disperse() cannot re-space a chain (position-sensitive
            # entries) and now refuses honestly; production's default
            # strengthening path is the jmp-thunk indirection table.
            # Plain runtime source generation takes the chain itself.
            source = disperser.generate_runtime_source(chain, key)
            assert 'rop_exec.h' in source
            assert 'rop_load_and_exec' in source
            # the production default: indirection-table dispersion emits
            # its own runtime source with a materialised thunk table
            indirected = disperser.remap_through_indirection_table(chain)
            ind_source = disperser.generate_indirected_runtime_source(indirected, key)
            assert 'rop_exec.h' in ind_source
            assert indirected.slot_map, "no control-flow entries indirected"
            break


# ── Item 70: Attention poisoning wiring ───────────────────────────────
def test_attention_poison_options_forwarded():
    from obfuscator.core.pipeline import build_pipeline
    source = "def foo(x): return x + 1"
    # Without extra_options, attention_poison should default to False
    result1 = build_pipeline(source)
    # With extra_options enabling it
    result2 = build_pipeline(source, extra_options={
        'attention_poison': True,
        'attention_poison_fan_out': 5,
    })
    assert result1 is not None
    assert result2 is not None


# ── Item 72: Decoy APIs wiring ────────────────────────────────────────
def test_decoy_api_options_forwarded():
    from obfuscator.core.pipeline import build_pipeline
    source = "def foo(x): return x + 1"
    result = build_pipeline(source, extra_options={
        'decoy_apis': True,
        'decoy_api_count': 3,
    })
    assert result is not None


# ── Item 74: Adaptive rewriting wiring ────────────────────────────────
def test_adaptive_rewriting_no_mock():
    from scripts.benchmark.feedback import BenchmarkFeedbackAnalyzer
    from obfuscator.adaptive_rewriter import AdaptiveRewriter

    real_results = {
        "naming_recovery": {"score": 0.3},
        "semantic_leakage": {"score": 0.6},
        "decompilation_resistance": {"score": 0.2},
        "complexity_impact": {"score": 0.4},
        "entropy": {"score": 0.7},
        "static_confusion": {"score": 0.3},
        "overall": 0.42,
    }
    analyzer = BenchmarkFeedbackAnalyzer()
    profile = analyzer.analyze(real_results)
    assert len(profile.failed_metrics) > 0
    assert "strengthen_symbol_renaming" in profile.recommended_actions

    rewriter = AdaptiveRewriter()
    source = "def foo(x): return x + 1"
    rewritten = rewriter.rewrite(profile, source)
    assert rewritten is not None
    assert len(rewritten) > 0


# ── JIT transform: decorated functions must stay untouched ───────────
def test_jit_transform_skips_decorated_functions():
    """Decorator side effects run at DEF time in the source.

    The JIT wrapper replays a function's body at CALL time, so wrapping a
    decorated function defers (or drops, if never called) its registration
    side effects — a behaviour change, which no transform may make. The
    nonlocal/global guard is the same family; this is the decorator half.
    """
    import random
    from obfuscator.core.transforms import DynamicCodeGenerator

    src = (
        "registry = []\n"
        "def register(fn):\n"
        "    registry.append(fn)\n"
        "    return fn\n"
        "\n"
        "@register\n"
        "def handler(x):\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    return b\n"
        "\n"
        "def plain(x):\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    return b\n"
    )
    random.seed(1)          # first draw 0.134 < 0.2: the wrap branch triggers
    assert random.random() < 0.2
    random.seed(1)          # same stream for the visit below
    gen = DynamicCodeGenerator()
    out = gen.visit(ast.parse(src))
    ast.fix_missing_locations(out)

    defs = {n.name: n for n in out.body if isinstance(n, ast.FunctionDef)}
    # The decorated function survives with its decorator intact and no JIT
    # wrapper displaced the registration.
    assert "handler" in defs and defs["handler"].decorator_list, (
        "decorated function was JIT-wrapped: its registration would be "
        "deferred to call time or lost")
    # The undecorated neighbour of the same shape IS still wrapped (the guard
    # is not a blanket shutdown of the transform).
    plain_wrapped = "def plain(*args, **kwargs)" in ast.unparse(out)
    assert plain_wrapped, "guard over-fired: the plain function lost JIT too"
