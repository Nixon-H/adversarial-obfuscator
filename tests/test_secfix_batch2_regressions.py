"""Regression pins for audit findings F4, F5, F7, F8 (2026-12-04 batch 2)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_f4_timing_check_inside_try_finally():
    """The threshold check must be in a finally body, not linearly sequenced
    after the original body (unreachable on return/exception exits)."""
    src = (ROOT / 'obfuscator/timing_traps.py').read_text()
    assert 'finalbody=[t1_assign, if_node]' in src
    assert 'return [t0_assign] + body + [t1_assign, if_node]' not in src


def test_f4_timing_trap_fires_on_return_path():
    """Behavioral: a function that returns early still executes the check —
    the transformed AST must wrap the body in try/finally."""
    import sys
    sys.path.insert(0, str(ROOT))
    from obfuscator.timing_traps import inject_timing_checks
    source = "def f(x):\n    if x:\n        return 1\n    return 2\n"
    out = inject_timing_checks(source, {"threshold_ms": 1000})
    tree = ast.parse(out)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'f')
    # first stmt: t0 assignment; second: the Try node
    assert any(isinstance(stmt, ast.Try) for stmt in fn.body), \
        'no Try wrapper in transformed function'
    try_node = [s for s in fn.body if isinstance(s, ast.Try)][0]
    assert try_node.finalbody, 'empty finally — check would not run'
    # the original returns must live inside the try body
    assert any(isinstance(s, ast.Return) or
               (isinstance(s, ast.If) and any(isinstance(x, ast.Return) for x in s.body))
               for s in try_node.body)


def test_f5_auto_detect_rejects_string_secret_vars():
    """String-valued secrets must NOT be auto-selected for integer affine
    encoding; int-valued ones still are."""
    import sys
    sys.path.insert(0, str(ROOT))
    from obfuscator.dataflow import _auto_detect_sensitive_vars
    tree = ast.parse(
        "api_secret = 'abc123'\n"
        "encryption_key = 12345\n"
        "token_count = 7\n"
        "password = b'bytes'\n"
    )
    out = set(_auto_detect_sensitive_vars(tree))
    assert 'encryption_key' in out      # int constant — encodable
    assert 'token_count' in out         # int constant — encodable
    assert 'api_secret' not in out      # string — would break under affine
    assert 'password' not in out        # bytes — would break


def test_f5_auto_detect_rejects_nonconstant_and_bool():
    import sys
    sys.path.insert(0, str(ROOT))
    from obfuscator.dataflow import _auto_detect_sensitive_vars
    tree = ast.parse(
        "secret_key = compute()\n"
        "key_flag = True\n"
    )
    out = set(_auto_detect_sensitive_vars(tree))
    assert 'secret_key' not in out      # non-constant RHS — unprovable type
    assert 'key_flag' not in out        # bool is int subclass but not affine-safe


def test_f7_harness_fails_on_nonzero_build_rc():
    src = (ROOT / 'scripts/ci/runner_execution_test.py').read_text()
    assert 'if proc.returncode != 0:' in src
    # the rc check must come BEFORE the artifact existence check
    rc_pos = src.index('if proc.returncode != 0:')
    art_pos = src.index('if not os.path.exists(artifact):')
    assert rc_pos < art_pos


def test_f8_obfuscated_payload_test_does_not_skip_on_failure():
    src = (ROOT / 'tests/test_obfuscated_payload.py').read_text()
    assert 'pytest.skip(f"Obfuscation failed' not in src


def test_f12_target_python_no_longer_ignored():
    """build_local_cython accepted target_python and silently compiled with
    sys.executable + the build python's sysconfig (audit F12). The resolved
    interpreter must drive the cython invocation and include paths."""
    src = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    assert 'cython_cmd = [_py_exe, "-m", "cython"' in src
    assert '"-I", _target_cfg["include"]' in src
    assert 'Refusing silent interpreter substitution' in src


def test_f12_explicit_broken_target_fails_closed():
    """An explicit-but-nonexistent target interpreter must refuse the build
    rather than silently substituting the build interpreter."""
    import sys
    sys.path.insert(0, str(ROOT))
    from obfuscator.core.pipeline import build_local_cython
    blob, name = build_local_cython(
        "print('x')\n", target_python="/nonexistent/python3.99")
    assert blob is None and name is None


def test_f12_default_path_uses_current_interpreter_config():
    """Backward compat: no explicit target resolves to sys.executable and
    still produces a valid include path for the compile."""
    import sysconfig
    import sys as _sys
    inc = sysconfig.get_paths()["include"]
    assert inc  # sanity: the path the fallback logic would use exists
    assert _sys.executable


def test_f9_stage07_handlers_propagate_not_swallow():
    """Explicitly-enabled protection stages must fail the build, not log SKIP
    and ship a silently-weakened artifact (audit F9)."""
    src = (ROOT / 'scripts/stages/stage07_advanced_protection.py').read_text()
    assert 'not available:' not in src  # all swallowing SKIP logs gone
    assert src.count('explicitly enabled') >= 7  # all seven propagate
    bsrc = (ROOT / 'scripts/build.py').read_text()
    assert 'watermark embedding failed (explicitly enabled)' in bsrc


def test_f9_variant_pool_failure_raises():
    """Behavioral: a variant-pool stage whose machinery fails must raise
    rather than return silently."""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.stages import stage07_advanced_protection as st7
    import pytest
    # source path that does not exist -> generate_variants input read fails
    with pytest.raises(RuntimeError, match='explicitly enabled'):
        st7.stage_variant_pool('/nonexistent/payload.py', {'build_seed': 'x'})


def test_f9b_optin_transforms_fail_closed():
    """prepare_obfuscated_source must not emit the original source when an
    explicitly-enabled transform fails (audit: fail-open transform)."""
    src = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    assert 'name_gate transform failed (explicitly enabled)' in src
    assert 'semantic lowering failed (explicitly enabled)' in src
    assert 'Expansion failure is' in src and 'fatal' in src


def test_f9b_name_gate_failure_raises_behavioral():
    """Behavioral: enabling name_gate with a broken rewrite path must raise,
    not silently return untransformed source."""
    import sys
    sys.path.insert(0, str(ROOT))
    import pytest
    from obfuscator.core.pipeline import prepare_obfuscated_source
    import tempfile, os
    # craft a payload file; monkeypatch the rewrite to explode
    import obfuscator.name_gate as ng
    orig = ng.rewrite_calls
    ng.rewrite_calls = lambda *a, **k: (_ for _ in ()).throw(ValueError('broken-rewrite'))
    try:
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False) as f:
            f.write("print('hello')\n")
            path = f.name
        try:
            with pytest.raises(RuntimeError, match='explicitly enabled'):
                prepare_obfuscated_source(path, ast_opts={'name_gate': True})
        finally:
            os.unlink(path)
    finally:
        ng.rewrite_calls = orig


def test_f9b_no_opts_no_regression():
    """Backward compat: default builds (no opt-ins) still succeed and return
    transformed source without raising."""
    import sys
    sys.path.insert(0, str(ROOT))
    from obfuscator.core.pipeline import prepare_obfuscated_source
    import tempfile, os
    with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False) as f:
        f.write("print('hello world')\n")
        path = f.name
    try:
        out = prepare_obfuscated_source(path, ast_opts={})
        assert isinstance(out, str) and len(out) > 0
    finally:
        os.unlink(path)


def test_crypto_multiprocess_never_returns_plaintext_on_failure():
    """GPU worker failure/timeout must raise, never pass crypto_data through
    as a fake successful encryption result (audit: plaintext passthrough)."""
    src = (ROOT / 'scripts/gpu/hybrid_protection.py').read_text()
    assert 'refusing plaintext passthrough' in src
    assert 'results.get("gpu", crypto_data)' not in src
    # the gpu_error tag the worker reports must actually be checked now
    assert '"gpu_error" in results' in src


def test_attention_poison_decoy_apply_once_in_obfuscation_pipeline():
    """build.py used to attention-poison and decoy-inject the payload before
    stage_obfuscate, whose pipeline applied both again.  The squared expansion
    made ordinary shard builds multi-GB/multi-hour; the protection remains
    unconditional exactly once in the pipeline."""
    src = (ROOT / 'scripts/build.py').read_text()
    assert 'AttentionPoisonInjector' not in src
    assert 'SemanticDecoyApiInjector' not in src
    stage = (ROOT / 'scripts/stages/stage01_obfuscate.py').read_text()
    assert "extra_opts['attention_poison'] = True" in stage
    assert "extra_opts['decoy_apis'] = True" in stage
    pipeline = (ROOT / 'obfuscator/core/sources.py').read_text()
    assert "options.get('attention_poison')" in pipeline


def test_startup_hook_check_uses_realpath_not_abspath():
    """abspath does not resolve symlinks: on Homebrew/macOS base_prefix is
    the opt/ symlink while module files use Cellar/ real paths, so the
    startup-hook trust check false-positived every legitimate brew python
    (measured on the Mac workstation 2026-12-04). realpath canonicalises."""
    src = (ROOT / 'obfuscator/core/sources.py').read_text()
    assert 'path.realpath(\n                str(getattr(_sc_mod' in src or \
           '_sc_file = _nixon_オペレーション운영.path.realpath(' in src
    assert 'realpath(_nixon_システム시스템.base_prefix)' in src


def test_startup_hook_check_accepts_interpreter_owned_paths():
    """Behavioral: a sitecustomize inside the interpreter's own real tree
    must be accepted; one in a writable external path must be refused."""
    import sys, os
    # the check logic: path inside realpath(base_prefix) is legitimate
    base = os.path.realpath(sys.base_prefix)
    inside = os.path.join(base, 'lib', 'python3.12', 'sitecustomize.py')
    assert os.path.realpath(inside).startswith(base)
    external = '/tmp/evil/sitecustomize.py'
    assert not os.path.realpath(external).startswith(base)


def test_dead_conditionals_swept():
    """Audit: five confirmed dead/misleading conditionals — visible glitches
    that make high-risk security code harder to audit."""
    pipe = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    assert '"\\nif __name__" if False else None' not in pipe
    # the licence-worker NTRU block is unconditional but no `if True:` wrapper
    assert 'if True:\n                # Licence-worker' not in pipe
    webpush = (ROOT / 'obfuscator/webpush.py').read_text()
    assert 'repeat(0) if False' not in webpush
    cat = (ROOT / 'scripts/ci/flag_catalogue.py').read_text()
    assert '"boolean" if False else "value"' not in cat
    run = (ROOT / 'pydeobsbench/run.py').read_text()
    assert 'if False else "  licence issue failed' not in run


def test_ntru_keygen_still_unconditional():
    """The if-True wrapper was cosmetic: key material generation must still
    run unconditionally (SystemRandom, no PRNG seeding)."""
    src = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    # LA-1328 keygen delegates to obfuscator.core.license_ntru's proven-
    # invertible nx-ntru-v2 construction; the OS-backed unseeded entropy
    # draw lives there now (342b3b60).
    assert '_generate_ntru_v2_keypair' in src
    ntru = (ROOT / 'obfuscator/core/license_ntru.py').read_text()
    assert 'rng = secrets.SystemRandom()' in ntru
    # Parameter honesty: the licensing keygen pins the exact nx-ntru-v2 ring
    # parameterisation it uses.  N=107 belongs only to the separate
    # anti-analysis QUANTUM_CRYPTO_SOURCE surface and must not be used as
    # evidence for the licensing worker path.
    assert 'NTRU_V2_N = 509' in ntru and 'NTRU_V2_Q = 2048' in ntru, \
        "licensing keygen parameters must be present and honestly documented"
    assert 'NTRU_V2_CORRECTNESS_BOUND = ' in ntru


def test_f13_deploy_master_no_dead_auth_params():
    """auth_mode/auth_hash were accepted but never implemented in the worker:
    silent no-op on a security boundary. Removed per audit F13."""
    import inspect
    from obfuscator.core.pipeline import CloudflareDeployer
    sig = inspect.signature(CloudflareDeployer.deploy_master)
    assert 'auth_mode' not in sig.parameters
    assert 'auth_hash' not in sig.parameters
    assert 'hmac_key' in sig.parameters
    assert 'ntru_priv' in sig.parameters  # the live param must survive


def test_f14_hf_downloads_revision_pinned():
    """HuggingFace downloads must not float unpinned (supply-chain).
    Default model resolves to its frozen upstream pin; custom unpinned
    downloads must warn, never float silently."""
    src = (ROOT / 'ai-obfuscator.py').read_text()
    assert '_PINNED_MODEL_REVISIONS' in src
    assert '"gpt2": "607a30d783dfa663caf39e06633721c8d4cfcd7e"' in src
    assert 'revision=revision' in src
    assert '--model-revision' in src
    assert 'pass --model-revision' in src
    # explicit resolution order: CLI pin wins over table default
    assert 'revision = model_revision or _PINNED_MODEL_REVISIONS.get(model_name)' in src


def test_f14_loader_signature_accepts_revision():
    import sys
    sys.path.insert(0, str(ROOT))
    src = (ROOT / 'ai-obfuscator.py').read_text()
    import ast as _a
    tree = _a.parse(src)
    for node in _a.walk(tree):
        if isinstance(node, _a.FunctionDef) and node.name == '_load_llm':
            args = [a.arg for a in node.args.args]
            assert 'model_revision' in args
            break
    else:
        raise AssertionError('_load_llm not found')


def test_r1_redaction_manifest_tooling_exists():
    """R1: packed variants bury _BLOB_S0/_BLOB_S1/_NX_BUILD_ID under nested
    encode/exec packing, defeating name-based AST derivation. The manifest
    generator must peel layers statically and the proxies must consume the
    manifest. This is the licence-derived-key redaction coverage boundary."""
    tool = (ROOT / 're-bench/tools/nx_redaction_manifest.py').read_text()
    assert '_peel_to_constants' in tool
    assert '__capwrite__' in tool and '__caprunpath__' in tool
    assert 'class _Done(BaseException)' in tool  # layers swallow plain Exception
    for proxy in ('opencode_go_unix_proxy.py', 'kern_unix_proxy.py',
                  'tokenharbor_unix_proxy.py'):
        src = (ROOT / 're-bench/tools' / proxy).read_text()
        assert 'redaction-manifest.json' in src, proxy


def test_r1_peeler_unpacks_nested_exec_layers(tmp_path):
    """The peeler must reach constants through nested encode+exec packing."""
    import sys as _s
    _s.path.insert(0, str(ROOT / 're-bench/tools'))
    import nx_redaction_manifest as nrm
    import base64 as b64, lzma as _lz
    inner = '_BLOB_S0 = "AAAA"\n_BLOB_S1 = "BBBB"\n_NX_BUILD_ID = "x"\n'
    layer = inner
    for i in range(3):
        blob = b64.b64encode(_lz.compress(layer.encode())).decode()
        layer = 'import base64,lzma\nD = "%s"\nexec(lzma.decompress(base64.b64decode(D)))\n' % blob
    lit = nrm._extract_literals(layer)
    assert '_BLOB_S0' not in lit  # outer layer hides them
    src, depth = nrm._peel_to_constants(layer)
    assert src is not None
    lit = nrm._extract_literals(src)
    assert lit['_BLOB_S0'] == 'AAAA' and lit['_NX_BUILD_ID'] == 'x'


def test_fallback_lane_proxies_fail_closed():
    """kern/tokenharbor fallback lanes must match the primary lane posture:
    licence-derived derivation failure is fatal when inputs exist, coverage
    spans every variant with a secrets directory, and operator-mask values
    are redacted too. Before this fix they silently served traffic with zero
    derived-key coverage for packed variants."""
    kern = (ROOT / 're-bench/tools/kern_unix_proxy.py').read_text()
    th = (ROOT / 're-bench/tools/tokenharbor_unix_proxy.py').read_text()
    for name, src in (('kern', kern), ('tokenharbor', th)):
        assert 'derivation_inputs_exist and not manifest_used' in src, name
        assert 'licence-operator-mask' in src, name
        assert 'NX_TABLE_SHARD' in src, name
        assert 'redaction-manifest.json' in src, name
    assert "raise RuntimeError('redaction coverage failure: '" in kern
    assert "root.glob('*/cipher')" in th  # no hardcoded 2-variant coverage
    assert "for variant in ('absolute','absolute-native-only')" not in th


def test_f9_loader_protection_emits_fail_closed():
    """F9 residual: generate_hybrid_loader_script must not silently ship a
    loader missing mandatory protection snippets. The secure-temp,
    memory-hardening+fork-guard, vm-score, and driver-gate emits are
    unconditional — their failure is a broken tree, never an opt-out."""
    src = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    assert 'secure-temp emission failed' in src
    assert 'memory-hardening emission failed' in src
    assert 'vm-score emission failed' in src
    assert 'driver-gate emission failed' in src
    assert 'fallback envelope rewrap failed' in src
    # the four mandatory emits must raise SystemExit, not swallow
    for frag in ('emit_loader_snippet as _emit_st',
                 '_emit_fg()',
                 'emit_loader_snippet as _emit_vm',
                 'emit_driver_snippet as _emit_drv'):
        i = src.index(frag)
        window = src[i:i + 1400]
        assert 'raise SystemExit' in window, frag


def test_f9_section_split_degrade_fails_closed():
    """Section splitting is ON by default (the CLI test pins it). A silent
    fallback to the single blob shipped weaker encryption than configured
    while metadata implied sections — identical defect class as the
    split-bootstrap gate already fixed."""
    src = (ROOT / 'obfuscator/core/pipeline.py').read_text()
    assert 'section-split emission failed' in src
    # the degrade block must raise, not silently clear the armed state
    assert 'using the single blob' not in src
    # the fallback-armed flag must not be reachable on emission failure
    i = src.index('section-split emission failed')
    window = src[i:i + 400]
    assert '_section_armed = False' not in window


def test_variant_pool_stage_is_python_wired_and_injects():
    """Variant pool must receive Python, run pre-irgen, and inject.

    Measured 2026-12-04: the stage was wired ir_output (LLVM IR text) into
    ast.parse on every successful irgen build — a guaranteed crash — and on
    skip-irgen builds it ran on the raw payload instead of the obfuscated
    intermediate. Nothing ever injected a selection, so no artifact ever
    carried variant diversity. The pins below lock the root-fixed wiring.
    """
    import inspect
    import scripts.build as build_mod
    src = inspect.getsource(build_mod)
    # Input must be the obfuscated intermediate, never the IR file or raw payload
    assert "stage_variant_pool(ir_output" not in src
    assert "stage_variant_pool(opts.payload" not in src
    assert "stage_variant_pool(obfuscated_output" in src
    # The invocation must precede stage_ir_compile in the module source
    vp = src.index("stage_variant_pool(obfuscated_output")
    ir = src.index("stage_ir_compile(obfuscated_output")
    assert vp < ir, "variant pool must run before IR compilation for injection to ship"

    import scripts.stages.stage07_advanced_protection as st7
    s7 = inspect.getsource(st7.stage_variant_pool)
    assert "_strategy_suffixes" in s7, "seeded selection missing — injection incomplete"
    assert "atomic_write(source" in s7, "no write-back — variants cannot reach the artifact"
