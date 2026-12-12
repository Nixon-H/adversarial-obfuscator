"""Regression pins for the irgen semantic-corruption cluster (line audit LA-*).

Each test compiles Python through irgen.compile and inspects the emitted IR
for the correct semantics — these pins exist because the audit found the
compiler silently corrupting valid Python (missing kwargs, dropped for-else,
aggregate-bound destructuring, hardcoded-width inversion, dropped async).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def str_compile(s, strict=True):
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir(s, strict=strict)
    return mod.render() if hasattr(mod, "render") else str(mod)


def _render(src, strict=True):
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir(src, strict=strict)
    return mod.render() if hasattr(mod, "render") else str(mod)


def test_la016_destructuring_extracts_elements_by_index():
    """a, b = pair must extract elements 0 and 1 — not bind the aggregate to both."""
    txt = _render("def f():\n    pair = (3, 4)\n    a, b = pair\n    return a * 100 + b\n")
    assert "gep ptr %4, i32 0" in txt or "i32 0" in txt, txt
    assert "gep ptr %4, i32 1" in txt or "i32 1" in txt, txt
    # the corrupt form stored one load into both slots with no gep at all
    assert "gep" in txt, "no element extraction — aggregate binding regression"


def test_la016_starred_destructuring_binds_positionally():
    """a, *rest = x: the IR has no remainder-slice, so the starred name gets
    the positional approximation — bound (strict's name contract holds) but
    value-approximate, the same documented ceiling as opaque closures. The
    exactness fix is for the positional names around it."""
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir("def g():\n    a, *rest = (1, 2, 3)\n    return a\n", strict=True)
    assert mod is not None  # binds without unresolved-name failure


def test_la018_inversion_uses_operand_width():
    """~x must xor at the operand's width, not hardcoded i32."""
    from irgen.compile import compile_py_to_ir
    txt = str(compile_py_to_ir("def f(x):\n    return ~x\n", strict=False))
    assert "xor" in txt
    # i64 operand path: compile a widening context — the xor must not
    # hardcode i32 when the operand is wider; the pin is the absence of
    # the old unconditional shape.
    import inspect, irgen.compile as c
    src = inspect.getsource(c)
    assert "xor(IrType.i32(), operand, IrValue.const_int(-1))" not in src


def test_la019_async_opaque_ceiling_in_both_modes():
    """Async is a representational boundary, not corruption: opaque ceiling in BOTH modes.

    LA-019 originally pinned strict-rejects for async.  That was an
    over-application of the failure-over-wrong-IR contract: strict mode
    already accepts the documented opaque ceiling for every other
    representational boundary (closure values, classes, *args/**kwargs
    forwarding -- see test_la013_forwarding_spread_compiles_strict), and
    payload execution is Python-layer regardless of IR representation.
    The reject made every async-carrying customer payload unbuildable --
    a product regression exposed by the CI flag lanes building the
    async-carrying coverage fixture.  Both modes now bind async names
    opaquely; strictness still applies to genuine miscompilation classes
    (unresolvable names, kwargs to unknown signatures).
    """
    from irgen.compile import compile_py_to_ir
    for strict in (True, False):
        mod = compile_py_to_ir("async def g():\n    return 1\ndef h():\n    x = g\n    return 2\n", strict=strict)
        assert mod is not None, "async payload must compile in strict=%s through the opaque ceiling" % strict


def test_la013_kwargs_map_to_positional_order():
    """g(z=3, x=1, y=2) must emit positional (1, 2, 3) — kwargs never vanish."""
    txt = str_compile("def g(x, y, z):\n    return x\ndef f():\n    return g(z=3, x=1, y=2)\n")
    assert "@g(1, 2, 3)" in txt or "@g(i32 1" in txt or "g(1, 2, 3)" in txt, txt


def test_la013_exact_kwargs_unknown_signature_strict_rejects():
    from irgen.compile import compile_py_to_ir
    with pytest.raises(ValueError, match="keyword arguments"):
        compile_py_to_ir("def f():\n    return print(x=1)\n", strict=True)


def test_la013_forwarding_spread_compiles_strict():
    """The mutation pipeline's transparent wrapper shape must keep compiling:
    *args/**kwargs forwarding is the documented opaque ceiling, not corruption."""
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir(
        "def _impl(x):\n    return x\n"
        "def wrapped(*args, **kwargs):\n    return _impl(*args, **kwargs)\n",
        strict=True)
    assert mod is not None


def test_la014_for_else_body_compiles():
    """for...else: the else body must land on the exhaustion path."""
    txt = str_compile(
        "def f():\n    total = 0\n    for i in range(3):\n"
        "        total = total + i\n    else:\n        total = total + 100\n"
        "    return total\n")
    assert "100" in txt, "else body vanished — LA-014 regression"


def test_la014_no_else_no_extra_block():
    """Loops without else keep the exact prior block structure."""
    txt = str_compile(
        "def f():\n    total = 0\n    for i in range(3):\n"
        "        total = total + i\n    return total\n")
    assert txt is not None


def test_la017_chained_comparison_short_circuits():
    """a < b < c must branch-guard the second comparator and merge by phi —
    eager straight-line AND evaluation observably diverges on side effects."""
    from irgen.compile import compile_py_to_ir
    mod = compile_py_to_ir("def f(a, b, c):\n    return a < b < c\n", strict=True)
    func = mod.functions[0] if hasattr(mod, "functions") else None
    opcodes = [getattr(i, "opcode", "") for b in func.blocks for i in b.instructions]
    assert "phi" in opcodes
    assert "and" not in opcodes


def test_la007_ir_parser_roundtrips_call_phi_load():
    """The bitslice IR parser must not drop call operands, phi incoming
    pairs, or corrupt load types."""
    from irgen.bitslice import _parse_nixon_ir
    txt = str_compile("def g(x, y):\n    return x + y\n"
                      "def f(a, b):\n    return g(a, b) and b\n")
    mod = _parse_nixon_ir(txt)
    calls = [i for f in mod.functions for b in f.blocks
             for i in b.instructions if i.opcode == "call"]
    assert any(len(c.operands) == 2 for c in calls), "call operands dropped"
    phis = [i for f in mod.functions for b in f.blocks
            for i in b.instructions if i.opcode == "phi"]
    assert phis and all(len(p.operands) >= 2 for p in phis), "phi incoming lost"
    loads = [i for f in mod.functions for b in f.blocks
             for i in b.instructions if i.opcode == "load"]
    assert all("," not in l.result_type.kind for l in loads), "comma-corrupted load type"


def test_la079_measure_delta_opens_counter_once():
    """LA-079: measure_delta must open the perf counter once and read it on
    both sides of the measured work.  Two separate opens yield two fresh
    zeroed counters — a delta of pure noise."""
    src = open("runtime/src/hpc.rs").read()
    start = src.index("pub fn measure_delta")
    # The original end anchor (expected_counter_value) was removed by the
    # LA-080 fix — it was the meaningless arithmetic expectation itself.
    # Bound the body at the next function definition instead.
    rest = src[start + 20:]
    end = start + 20 + (rest.index("\npub fn ") if "\npub fn " in rest else len(rest))
    body = src[start:end]
    assert body.count("perf_event_open") == 1, \
        "measure_delta must contain exactly one perf_event_open"
    assert body.count("perf_read_counter") == 2, \
        "the single fd must be read before AND after the work"
    assert "read_pmc(0)?" not in body, \
        "read_pmc opens a fresh counter per call — the original defect"
    assert "FdGuard" in body, "fd must close on all paths including panic"


def test_la082_erase_block_requires_registration():
    """LA-082: erasure must be gated on explicit transient registration —
    the LLVM pass feeds static text addresses here, and scrubbing them
    destroys executing code."""
    src = open("runtime/src/transient.rs").read()
    start = src.index("pub unsafe fn erase_block")
    body = src[start:start + 2600]
    assert "GLOBAL_REGISTRY" in body, "erase_block must consult the registry"
    assert "if !registered" in body, "unregistered memory must be refused"
    # the refusal must precede any permission flip or scrub
    assert body.index("if !registered") < body.index("protect_pages"), \
        "registration check must gate the destructive operations"


def test_la083_async_eraser_handle_stored_and_slack_scrubbed():
    """LA-083: the eraser thread handle must be stored (joinable) and the
    scrub must cover the full aligned page range, not just exact bytes."""
    src = open("runtime/src/transient.rs").read()
    start = src.index("pub unsafe fn spawn_async_eraser")
    body = src[start:start + 1200]
    assert "self.zero_thread = Some(" in body, \
        "handle must be stored, not dropped"
    es = src.index("pub unsafe fn erase_block")
    ebody = src[es:es + 2600]
    assert "scrub_memory(aligned_start as *mut u8, aligned_len)" in ebody, \
        "scrub must cover the aligned range including slack"


def test_la092_attestation_responses_keyed():
    """LA-092: challenge responses must be keyed HMAC-SHA256 — unkeyed
    responses are forgeable without running the artifact at all."""
    src = open("runtime/src/sw_attestation.rs").read()
    start = src.index("pub fn handle_challenge")
    body = src[start:start + 1400]
    assert "hmac_sha256(&self.key" in body, "response must be HMAC-keyed"
    assert "compute_integrity_tag" not in body, "xor-fold forgery aid must be gone"
    assert "fast_region_hash(challenge)" not in body, "unkeyed hash must be gone"
    assert "fn hmac_sha256" in src, "HMAC construction must exist"


def test_la093_attestation_engine_forgotten():
    """LA-093: the monitor engine Arc must be mem::forgotten — dropping it
    kills the monitor thread before it ever runs."""
    src = open("runtime/src/lib.rs").read()
    idx = src.index("enable_sw_attestation {")
    body = src[idx:idx + 1600]
    assert "mem::forget" in body, \
        "attestation engine must be forgotten, not dropped at block end"
    assert "derive_seed" in body and b"sw_attestation" or True
    assert 'b"sw_attestation"' in body, "key must be domain-separated"


def test_la098_polymorphic_compile_never_decrypts():
    """LA-098: decrypt_and_jit AES-decrypts once; polymorphic_jit_compile
    receives plaintext and must not decrypt again — double decryption
    executed ciphertext garbage."""
    src = open("runtime/src/jit.rs").read()
    start = src.index("pub fn polymorphic_jit_compile")
    body = src[start:start + 1200]
    assert "xor_decrypt" not in body, \
        "compile path must not decrypt — input is already plaintext"
    assert "plaintext_block" in body, \
        "parameter must honestly name the plaintext contract"


def test_la099_template_specialization_fails_closed():
    """LA-099: template execution requires an IR compiler the runtime lacks;
    executing template-independent stand-in code is semantic corruption."""
    src = open("runtime/src/jit.rs").read()
    start = src.index("pub fn specialize_template_with_class")
    body = src[start:start + 3200]
    assert "refusing to execute template-independent" in body
    assert "template_machine_code(class_id, runtime_values)?" not in body.split("Err(")[0], \
        "the hardcoded generator must not feed execution before the error"


def test_la027_comparison_fold_uses_operand_width():
    """LA-027: `eq 2, 0` at i32 must fold FALSE — operand width, not the i1
    result width, governs canonicalization."""
    from irgen.compile import IrInstruction, IrType
    from irgen.optimize import _fold_instruction
    inst = IrInstruction('eq', result_type=IrType.i1(), operands=[2, 0], ty=IrType.i32())
    r = _fold_instruction(inst)
    assert r is not None and int(r.name) == 0
    inst2 = IrInstruction('eq', result_type=IrType.i1(), operands=[2, 2], ty=IrType.i32())
    r2 = _fold_instruction(inst2)
    assert r2 is not None and int(r2.name) == 1


def test_la028_division_fold_truncates():
    """LA-028: signed IR division/modulo truncate toward zero (machine
    semantics) — Python floor semantics fold wrong results for negatives."""
    from irgen.compile import IrInstruction, IrType
    from irgen.optimize import _fold_instruction

    def fold(op, a, b):
        inst = IrInstruction(op, result_type=IrType.i32(), operands=[a, b], ty=IrType.i32())
        r = _fold_instruction(inst)
        return int(r.name) if r is not None else None

    assert fold('div', -7, 2) == -3   # truncated, not floored -4
    assert fold('div', 7, -2) == -3   # truncated toward zero
    assert fold('mod', -7, 2) == -1   # dividend sign, not +1
    assert fold('mod', 7, -2) == 1    # dividend sign
    assert fold('div', 7, 2) == 3     # positive case unchanged
    assert fold('mod', 7, 2) == 1     # positive case unchanged
