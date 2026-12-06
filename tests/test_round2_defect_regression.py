"""Regression pins for the round-2 math/crypto hunt defects.

Each class pins one confirmed defect and its repair, using the hunt's
original repro conditions where possible.  If any of these fail, a
repaired defect has regressed -- do not weaken the test to make it pass.
"""

# =========================================================================
# 1. FHE memory model: local intermediates must not become phantom inputs
# =========================================================================

class TestFHEMemoryModel:
    def test_local_intermediate_roundtrip_equivalence(self):
        """f(a,b): c=a+b; return c-a must compile to exactly b, not
        fresh_input - a.  Hunt repro: 294/343 equivalence failures."""
        from irgen.compile import compile_py_to_ir
        from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
        from scripts.fhe_vm.executor import verify_equivalence
        src = 'def f(a, b):\n    c = a + b\n    return c - a\n'
        func = compile_py_to_ir(src).functions[0]
        circuit = SSAToFHECircuit().convert_function(func)
        r = verify_equivalence(func, circuit)
        assert r['equivalent'], f"miscompile regresssed: {r['failures']} failures"
        assert r['failures'] == 0

    def test_no_phantom_inputs(self):
        """A two-parameter function must compile with exactly two inputs.
        The defect created a third unbound input per reloaded local, so
        exhaustive verification ran 7^3=343 cases instead of 7^2=49."""
        from irgen.compile import compile_py_to_ir
        from scripts.fhe_vm.ir_adapter import SSAToFHECircuit
        from scripts.fhe_vm.executor import verify_equivalence
        src = 'def f(a, b):\n    c = a + b\n    return c - a\n'
        func = compile_py_to_ir(src).functions[0]
        circuit = SSAToFHECircuit().convert_function(func)
        r = verify_equivalence(func, circuit)
        assert r['total'] == 49, f"input count wrong: {r['total']} cases means phantom inputs"

    def test_untracked_memory_load_raises(self):
        """Loading memory never stored in the straight-line model must
        raise honestly, not compile into an unbound input."""
        import pytest
        from irgen.compile import IrFunction, IrType
        from scripts.fhe_vm.ir_adapter import SSAToFHECircuit, is_fhe_compatible

        fn = IrFunction('untracked', IrType.i32())
        block = fn.new_block('entry')
        fn.entry_block = block
        slot = block.alloca(IrType.i32())
        loaded = block.load(IrType.i32(), slot.result)
        block.set_terminator('ret', operands=[IrType.i32(), loaded.result])

        compatible, reason = is_fhe_compatible(fn)
        assert compatible, reason
        with pytest.raises(ValueError, match='untracked memory slot'):
            SSAToFHECircuit().convert_function(fn)


# =========================================================================
# 2. ZK transcript collision: injective field encoding
# =========================================================================

class TestZKTranscriptCollision:
    @staticmethod
    def _transcript_digest(*fields):
        import hashlib
        from scripts.zk_state.prover import _encode_field
        h = hashlib.sha256()
        for f in fields:
            _encode_field(h, f)
        return h.digest()

    def test_colliding_tuples_no_longer_collide(self):
        """Hunt repro tuples: (state=1, fn='23') vs (state=12, fn='3')
        concatenated identically without length prefixes."""
        a = self._transcript_digest(1, "23")
        b = self._transcript_digest(12, "3")
        assert a != b, "distinct tuples must encode distinctly"

    def test_tuple_boundaries_injective(self):
        """The security property: distinct field TUPLES hash distinctly.
        (Type-agnostic encoding of single values is by design.)"""
        # Tuples whose string forms differ structurally must never collide.
        # (Type variants like (1,"23") vs (1,23) encode identically BY
        # DESIGN -- the encoding is type-agnostic; the security property
        # is injective field boundaries, which is what the length prefix
        # provides.)
        tuples = [(1, "23"), (12, "3"), (123, ""), ("", 123), (1, 2, 3), (1, 23, 0), (12, 30)]
        seen = {}
        collision = False
        for t in tuples:
            enc = self._transcript_digest(*t)
            if enc in seen and seen[enc] != t:
                collision = True
            seen[enc] = t
        assert not collision


# =========================================================================
# 3. GPU lane coverage: threads must cover the whole input
# =========================================================================

class TestGPULaneCoverage:
    def test_64_byte_input_fully_processed(self):
        """Hunt repro: last 32 bytes of a 64-byte input copied back
        unchanged with the old fixed 4-lane default."""
        from scripts.gpu.gpu_execution import gpu_process_fragment
        data = bytes(range(64))
        out = gpu_process_fragment(data, 'mix')
        assert len(out) == len(data)
        assert out[32:] != data[32:], "second half unprocessed -- lane regression"

    def test_256_byte_input_fully_processed(self):
        from scripts.gpu.gpu_execution import gpu_process_fragment
        data = bytes(range(256))
        out = gpu_process_fragment(data, 'mix')
        assert len(out) == 256
        assert out != data


# =========================================================================
# 4. Shamir x-coordinate domain
# =========================================================================

class TestShamirDomain:
    def test_251_shares_rejected(self):
        """x = share_idx + 1 with 251 shares evaluates at x=0 -- the
        constant term, the secret byte itself."""
        import pytest
        from scripts.dispersal.payload_dispersal import ShamirSharing
        with pytest.raises(ValueError):
            ShamirSharing.split_secret(b'\x42' * 16, num_shares=251, threshold=2)

    def test_250_shares_roundtrip(self):
        from scripts.dispersal.payload_dispersal import ShamirSharing
        secret = b'\x42' * 16
        shares = ShamirSharing.split_secret(secret, num_shares=250, threshold=3)
        assert ShamirSharing.recover_secret(shares[:3], 3) == secret


# =========================================================================
# 5. HKDF is RFC 5869, not a truncated single HMAC
# =========================================================================

class TestHKDF:
    def test_rfc5869_test_case_2(self):
        from scripts.binding.crypto_binding import hkdf_expand
        prk = bytes.fromhex(
            '077709362c2e32df0ddc3f0dc47bba63'
            '90b6c73bb50f9c3122ec844ad7c2b3e5')
        info = bytes.fromhex('f0f1f2f3f4f5f6f7f8f9')
        expected = (
            '3cb25f25faacd57a90434f64d0362f2a'
            '2d2d0a90cf1a5a4c5db02d56ecc4c5bf'
            '34007208d5b887185865')
        assert hkdf_expand(prk, info, 42).hex() == expected

    def test_output_can_exceed_32_bytes(self):
        """The old single-HMAC could never produce more than 32 bytes."""
        from scripts.binding.crypto_binding import hkdf_expand
        assert len(hkdf_expand(b'k' * 32, b'i', 64)) == 64


# =========================================================================
# 6. History-bound accumulator evolves
# =========================================================================

class TestHistoryAccumulator:
    def test_accumulator_changes_after_binding(self):
        """Documented construction: SHA-256(acc || output || fragment_id).
        The old code never evolved it -- it stayed the init constant."""
        from scripts.binding.crypto_binding import CryptoFragmentBinder, Fragment
        b = CryptoFragmentBinder(chain_secret=b'K' * 32, history_bound_mode=True)
        before = b._accumulated_hash
        frags = [Fragment(str(i), b'payload%d' % i) for i in range(3)]
        b.bind_fragments(frags)
        assert b._accumulated_hash != before


# =========================================================================
# 7. Rolling key mode actually rolls
# =========================================================================

class TestRollingKeyMode:
    def test_rolling_differs_from_static(self):
        """The mode flag was a no-op: identical output either way because
        evolve_key() had no call site."""
        import scripts.binding.crypto_binding as cb

        def fixed_rng():
            state = [0]
            def rnd(n):
                out = bytes((state[0] + i) & 0xff for i in range(n))
                state[0] += n
                return out
            return rnd

        def run(mode):
            orig = cb.os.urandom
            cb.os.urandom = fixed_rng()
            try:
                binder = cb.CryptoFragmentBinder(chain_secret=b'K' * 32, rolling_key_mode=mode)
                fr = [cb.Fragment(str(i), b'payload%d' % i) for i in range(3)]
                return [x.payload_ciphertext for x in binder.bind_fragments(fr)]
            finally:
                cb.os.urandom = orig

        assert run(False) != run(True), "rolling mode still a no-op"


# =========================================================================
# 8. Docstring position preserved through core transforms
# =========================================================================

class TestDocstringPreservation:
    SRC = '''
def f(x):
    """secret ownership doc"""
    a = 1
    if x:
        a = 2
    return a
'''

    def test_docstring_survives_cfg_flatten(self):
        import ast
        from obfuscator.core.transforms import ControlFlowFlattener
        tree = ControlFlowFlattener().visit(ast.parse(self.SRC))
        ast.fix_missing_locations(tree)
        ns = {}
        exec(compile(tree, '<x>', 'exec'), ns)
        assert ns['f'].__doc__ == 'secret ownership doc'
        assert ns['f'](True) == 2 and ns['f'](False) == 1

    def test_stripper_still_strips_when_enabled(self):
        """The defect's security interaction: stripper only recognizes
        body[0], so relocation silently defeated metadata stripping."""
        import ast
        from obfuscator.core.transforms import ControlFlowFlattener, MetadataStripper
        tree = ControlFlowFlattener().visit(ast.parse(self.SRC))
        ast.fix_missing_locations(tree)
        stripped = MetadataStripper().visit(ast.parse(ast.unparse(tree)))
        assert 'secret ownership doc' not in ast.unparse(stripped)


# =========================================================================
# 9. Distributed watermark: duplicate shares rejected
# =========================================================================

class TestDistWatermarkDuplicates:
    def test_duplicate_shares_raise(self):
        """Duplicate x-coordinates are not independent equations: every
        Lagrange denominator was zero and reconstruction silently
        yielded a zero-filled watermark."""
        import pytest
        from scripts.distributed.dist_watermark import DistributedWatermark
        dw = DistributedWatermark(watermark_secret=b'w' * 32, mode='shamir', threshold=2)
        shares = dw.shard_watermark(b'ABCD', 3)
        assert dw.extract_from_shares(shares[:2]) == b'ABCD'
        with pytest.raises(ValueError):
            dw.extract_from_shares([shares[0], shares[0]])


# =========================================================================
# 10/11. Watermark redundancy channels roundtrip
# =========================================================================

class TestWatermarkChannels:
    def test_phi_channel_roundtrips_both_bits(self):
        """Operands are (IrValue, label) tuples -- the isinstance test was
        always False and extraction yielded constant bits."""
        from irgen.compile import IrValue, IrType, IrBlock, IrFunction
        from scripts.watermark.semantic_watermark import (
            embed_ssa_phi_watermark, extract_ssa_phi_watermark)
        for bit in (0, 1):
            fn = IrFunction('test', IrType('i64'))
            b = IrBlock('entry')
            v1 = IrValue('%a', IrType('i64'))
            v2 = IrValue('%b', IrType('i64'))
            phi = b.phi(IrType('i64'), [(v1, 'then'), (v2, 'else')])
            b.instructions.append(phi)
            fn.blocks.append(b)
            embed_ssa_phi_watermark(fn, [bit], seed=42)
            got = extract_ssa_phi_watermark(fn, 1)
            assert got[0] == bit, f"bit {bit} roundtrip failed"

    def test_fragmentation_nonprefix_patterns(self):
        """Positional extraction corrupted [0,1,0] into [1,0,0]."""
        from irgen.compile import IrModule, IrFunction, IrType
        from scripts.watermark.semantic_watermark import extract_fragmentation_watermark
        mod = IrModule()
        mod.functions.append(IrFunction('_wm_frag_foo_1', IrType('i64')))
        mod.functions.append(IrFunction('main', IrType('i64')))
        assert extract_fragmentation_watermark(mod, 3) == [0, 1, 0]


# =========================================================================
# 12. FHE phase reports miscompiles honestly
# =========================================================================

class TestFHEHonestReporting:
    def test_miscompiled_status_exists(self, monkeypatch, tmp_path):
        """The stage must emit distinct compiled/miscompiled statuses."""
        import importlib
        import json
        import types
        from irgen.compile import compile_py_to_ir
        import scripts.fhe_vm as fhe

        stage = importlib.import_module('scripts.stages.stage_fhe_vm')
        module = compile_py_to_ir(
            'def good(a, b):\n    return a + b\n'
            'def bad(a, b):\n    return a + b\n')

        def fake_verify(func, circuit):
            return {
                'equivalent': func.name != 'bad',
                'failures': 0 if func.name != 'bad' else 1,
            }

        monkeypatch.setattr(fhe, 'verify_equivalence', fake_verify)
        monkeypatch.setattr(stage, 'BUILD_DIR', str(tmp_path))
        args = types.SimpleNamespace(fhe_vm=True, fhe_vm_functions=None)
        manifest = stage.stage_fhe_vm(args, module)

        assert manifest['functions']['good']['status'] == 'compiled'
        assert manifest['functions']['bad']['status'] == 'miscompiled'
        assert manifest['summary']['compiled'] == 1
        assert manifest['summary']['miscompiled'] == 1
        written = json.loads((tmp_path / 'fhe_vm_manifest.json').read_text())
        assert written['functions']['bad']['status'] == 'miscompiled'


# =========================================================================
# 13. SSA mutation: real ordering diversity, dependencies respected
# =========================================================================

class TestSSAOrderingDiversity:
    def test_independent_instructions_reorder(self):
        """The defect: all_identical_order True across variants."""
        from irgen.ssa_mutation import generate_ssa_variants
        insts = [
            {'opcode': 'add', 'result': '%a', 'operands': ['%x', '%y']},
            {'opcode': 'add', 'result': '%b', 'operands': ['%p', '%q']},
            {'opcode': 'mul', 'result': '%c', 'operands': ['%r', '%s']},
            {'opcode': 'sub', 'result': '%d', 'operands': ['%t', '%u']},
            {'opcode': 'ret', 'operands': []},
        ]
        variants = generate_ssa_variants('testfn', insts, 4)
        orders = {tuple(i.get('result') for i in v['instructions'] if i.get('opcode') != 'ret')
                  for v in variants}
        assert len(orders) > 1, "all orderings identical -- diversity regression"

    def test_consumers_never_precede_producers(self):
        from irgen.ssa_mutation import generate_ssa_variants
        insts = [
            {'opcode': 'add', 'result': '%a', 'operands': ['%x', '%y']},
            {'opcode': 'add', 'result': '%b', 'operands': ['%p', '%q']},
            {'opcode': 'mul', 'result': '%c', 'operands': ['%r', '%s']},
            {'opcode': 'add', 'result': '%out', 'operands': ['%a', '%b']},
            {'opcode': 'ret', 'operands': ['%out']},
        ]
        for v in generate_ssa_variants('depfn', insts, 4):
            seq = [i.get('result') for i in v['instructions']]
            out_pos = seq.index('%out')
            assert seq.index('%a') < out_pos
            assert seq.index('%b') < out_pos


# =========================================================================
# Mid-campaign wiring repairs: synthesis ordering, ephemeral ISA threading,
# attestation execution
# =========================================================================

class TestSynthesisRepairs:
    def test_phantom_flags_not_written_to_live_config(self, monkeypatch, tmp_path):
        """Apply a real plan: audit keys stay in the sidecar, never in args."""
        import importlib
        import json
        import types
        from scripts.synthesis import ProtectionPlan

        stage = importlib.import_module('scripts.stages.stage_synthesis')
        plan = ProtectionPlan(
            protections=['cfg_flatten'],
            flags={
                'synthesis-enable-cfg-flatten': True,
                'vm_protection': True,
            },
        )
        monkeypatch.setattr(
            stage.SynthesisEngine, 'solve_optimization',
            lambda self, *args, **kwargs: plan)
        monkeypatch.setattr(stage, 'BUILD_DIR', str(tmp_path))
        args = types.SimpleNamespace(
            synthesis=True,
            synthesis_target_security=70.0,
            synthesis_max_overhead=50.0,
            synthesis_max_size=3.0,
            synthesis_output=None,
            apply_synthesis=True,
            no_cfg_flatten=True,
            vm_protection=False,
        )

        stage.stage_synthesis(args)

        assert not hasattr(args, 'synthesis_enable_cfg_flatten')
        assert args.no_cfg_flatten is False
        assert args.vm_protection is True
        sidecar = json.loads((tmp_path / 'synthesis_plan_flags.json').read_text())
        assert sidecar['plan']['flags']['synthesis-enable-cfg-flatten'] is True

    def test_synthesis_runs_before_protection_stages(self):
        """The ordering defect: stage_synthesis was invoked ~2700 lines
        after the stages it configured.  Pin the structural ordering in
        build.py."""
        src = open('scripts/build.py').read()
        synth_pos = src.find('stage_synthesis(opts)')
        stage1_pos = src.find('# Stage 1: AST Obfuscation')
        assert synth_pos != -1 and stage1_pos != -1
        assert synth_pos < stage1_pos, \
            "synthesis must apply before the protection stages"


class TestEphemeralIsaThreading:
    def test_compile_accepts_opcode_map(self):
        """compile_to_bytecode must accept opcode_map; the defect wrote
        the map to a dead JSON file after compilation."""
        import inspect
        import importlib
        fn = None
        for modname in ('vm.bytecode_compiler', 'scripts.vm_compile', 'irgen.vm_compile'):
            try:
                mod = importlib.import_module(modname)
                fn = getattr(mod, 'compile_to_bytecode', None)
                if fn:
                    break
            except ImportError:
                continue
        if fn is None:
            # fall back: find the function wherever it is defined
            import subprocess
            out = subprocess.run(
                ['grep', '-rln', 'def compile_to_bytecode', 'scripts/', 'irgen/', 'vm/'],
                capture_output=True, text=True).stdout.strip().splitlines()
            assert out, "compile_to_bytecode definition not found"
            path = out[0].replace('/', '.').replace('.py', '')
            mod = importlib.import_module(path)
            fn = mod.compile_to_bytecode
        sig = inspect.signature(fn)
        assert 'opcode_map' in sig.parameters


class TestAttestationExecution:
    def test_attestation_validates_executed_count(self, tmp_path):
        """Run the real Rust attestation surface and require evidence."""
        import json
        from scripts.build import run_sw_attestation_tests

        result = run_sw_attestation_tests(build_dir=str(tmp_path))
        assert result['returncode'] == 0
        assert result['tests_executed'] >= 1
        assert result['success'] is True
        artifact = json.loads((tmp_path / 'attestation_result.json').read_text())
        assert artifact['tests_executed'] == result['tests_executed']
        assert artifact['backend'] == 'sw_attestation.rs'
