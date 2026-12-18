"""Gated-shape build-entropy coverage pins (EXE-REPRO-1 regression).

The seeded byte-reproducibility contract
(tests/test_section_split_cli.py::test_seeded_builds_are_byte_reproducible)
covers the plain maximal build.  The enforcement-gate embedding surfaces
were never pinned, and post-closure measurement found three unseeded-entropy
leak sites in them:

* ``watermark_gate.build_watermark_context`` minted its key with bare
  ``secrets.token_bytes`` whenever the caller did not pass one -- and the
  production pipeline never passes one.
* ``totp_gate.emit_totp_snippet`` masked the embedded seed with a fresh
  unseeded XOR pad per emission, and ``resolve_build_seed`` minted
  enrolment secrets outside the authority.
* ``trial_bind.build_trial_context`` minted its HMAC key with bare secrets
  and generated the Ed25519 deadline key with OS entropy even though the
  public key ships in the artefact.

Each pin below simulates two independent build processes at the same pinned
seed (subprocesses, so the authority's per-process counters restart exactly
as they do across real builds) and requires byte-identical emission.  The
pins are verified non-vacuous: against the pre-fix implementations every one
of them fails, because bare ``secrets`` draws diverge across processes.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

_SEEDED_ENV = dict(os.environ, NX_BUILD_SEED="424242", PYTHONHASHSEED="0")


def _emit_in_subprocess(program):
    """Run ``program`` in a fresh python with the pinned build seed; stdout."""
    return subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True, cwd=REPO, env=_SEEDED_ENV, timeout=60,
        check=True, text=True,
    ).stdout


def _hash_line(stdout_text):
    """Extract the trailing sha256 hex digest line from stage output polluted
    with timestamped log lines."""
    for line in reversed(stdout_text.strip().splitlines()):
        cand = line.strip().split()[-1] if line.strip() else ""
        if len(cand) == 64 and all(c in "0123456789abcdef" for c in cand):
            return cand
    raise AssertionError("no sha256 digest line found in: " + stdout_text[-200:])


def test_watermark_context_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.watermark_gate import build_watermark_context\n"
        "ctx = build_watermark_context('premier-ci')\n"
        "print(ctx['build_key'].hex(), ctx['tag'], ctx['marker'])\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "watermark gate embedding diverges across same-seed build processes; "
        "the build key is not flowing through the entropy authority")


def test_totp_gate_emission_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.totp_gate import emit_totp_snippet\n"
        "print(emit_totp_snippet('JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "TOTP gate emission diverges across same-seed build processes; the "
        "seed XOR mask is not flowing through the entropy authority")


def test_totp_enrolment_mint_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "import os\n"
        "os.environ.pop('NX_TOTP_BUILD_SEED', None)\n"
        "from obfuscator.totp_gate import resolve_build_seed\n"
        "print(resolve_build_seed(None))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "TOTP enrolment minting diverges across same-seed build processes; "
        "an unconfigured gate seed must derive from the build seed, not mint "
        "fresh, or same-seed builds embed different gate secrets")


def test_trial_context_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.trial_bind import build_trial_context\n"
        "ctx = build_trial_context(3600, now=1700000000.0)\n"
        "print(ctx['build_key'].hex(), ctx['token'])\n"
        "print(ctx.get('deadline_pubkey', b'').hex() if isinstance("
        "ctx.get('deadline_pubkey'), (bytes, bytearray)) else sorted(ctx))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "trial-gate embedding diverges across same-seed build processes; "
        "the HMAC key or Ed25519 deadline key is not flowing through the "
        "entropy authority")


def test_unseeded_emission_still_varies():
    """The authority must delegate to secrets when no seed is configured --
    unseeded production builds keep per-build variation (anti-reproducibility
    is a feature there)."""
    env = dict(os.environ)
    env.pop("NX_BUILD_SEED", None)
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.watermark_gate import build_watermark_context\n"
        "print(build_watermark_context('premier-ci')['build_key'].hex())\n"
    )
    outs = set()
    for _ in range(2):
        outs.add(subprocess.run(
            [sys.executable, "-c", prog],
            capture_output=True, cwd=REPO, env=env, timeout=60,
            check=True, text=True,
        ).stdout)
    assert len(outs) == 2, (
        "unseeded watermark builds no longer vary; the authority must "
        "delegate to secrets when no build seed is configured")


def test_hwid_lock_pack_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.hwid_lock import lock_payload\n"
        "pack = lock_payload(b'payload-bytes-for-lock-test', 'HWID-TEST-01')\n"
        "print(pack['salt'], pack['nonce'], pack['mac'])\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "hwid-lock pack diverges across same-seed build processes; salt/"
        "nonce are not flowing through the entropy authority")


def test_entropy_tlv_pad_is_seed_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.core.sources import inject_entropy_tlv\n"
        "out = inject_entropy_tlv(bytes(range(256)) * 4, b'MARKER')\n"
        "import hashlib\n"
        "print(hashlib.sha256(bytes(out)).hexdigest())\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "entropy-TLV padding diverges across same-seed build processes; "
        "the interleaved pads are not flowing through the entropy authority")


def test_function_intent_is_seed_deterministic_across_processes():
    prog = (
        "import sys, ast; sys.path.insert(0, '.')\n"
        "from obfuscator.function_intent import FunctionIntentObfuscator\n"
        "from obfuscator.build_entropy import build_seed_int\n"
        "src = chr(10).join(['def alpha(x):', '    return x + 1', '',"
        " 'def beta(y):', '    return alpha(y) * 2', ''])\n"
        "tree = FunctionIntentObfuscator(\n"
        "    seed=build_seed_int('pipeline.tx-function-intent', 64)\n"
        ").obfuscate_intent(ast.parse(src))\n"
        "print(ast.unparse(ast.fix_missing_locations(tree)))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "function-intent transform diverges across same-seed build "
        "processes; identifier entropy is not flowing through the seeded RNG")


def test_stage09_adversarial_is_env_seed_deterministic_across_processes():
    """The scripts/build.py stage path historically gated seeding on the
    --seed flag only; an NX_BUILD_SEED-only build embedded fresh entropy.
    Pin the authority fallback end-to-end through the stage."""
    prog = (
        "import sys, types, tempfile, os, hashlib; sys.path.insert(0, '.')\n"
        "from scripts.stages.stage09_adversarial import stage_adversarial_injection\n"
        "opts = types.SimpleNamespace(seed=None, adversarial_injection=True, adversarial_level=3)\n"
        "d = tempfile.mkdtemp()\n"
        "src_path = os.path.join(d, 'in.py'); out_path = os.path.join(d, 'out.py')\n"
        "open(src_path, 'w').write('print(1)' + chr(10))\n"
        "stage_adversarial_injection(src_path, out_path, opts)\n"
        "print(hashlib.sha256(open(out_path, 'rb').read()).hexdigest())\n"
    )
    first = _hash_line(_emit_in_subprocess(prog))
    second = _hash_line(_emit_in_subprocess(prog))
    assert first == second, (
        "stage09 adversarial injection diverges across same-seed "
        "(NX_BUILD_SEED-only) build processes")


def test_stage10_provenance_is_env_seed_deterministic_across_processes():
    prog = (
        "import sys, types, tempfile, os, hashlib; sys.path.insert(0, '.')\n"
        "from scripts.stages.stage10_provenance import stage_provenance_poison\n"
        "opts = types.SimpleNamespace(seed=None, provenance_poison=True)\n"
        "d = tempfile.mkdtemp()\n"
        "src_path = os.path.join(d, 'in.py'); out_path = os.path.join(d, 'out.py')\n"
        "open(src_path, 'w').write('print(1)' + chr(10))\n"
        "stage_provenance_poison(src_path, out_path, opts)\n"
        "print(hashlib.sha256(open(out_path, 'rb').read()).hexdigest())\n"
    )
    first = _hash_line(_emit_in_subprocess(prog))
    second = _hash_line(_emit_in_subprocess(prog))
    assert first == second, (
        "stage10 provenance poisoning diverges across same-seed "
        "(NX_BUILD_SEED-only) build processes")


def test_generate_payload_h_dictionary_is_seed_deterministic_across_processes():
    """End-to-end execution pin: the native payload key-material/dictionary
    RNG must execute on all supported interpreters (the randbelow regression
    only executed on some) and reproduce across same-seed processes."""
    prog = (
        "import sys, json; sys.path.insert(0, '.')\n"
        "from scripts.generate_payload_h import generate_dictionary, _init_rng\n"
        "d = generate_dictionary()\n"
        "rng = _init_rng()\n"
        "print(json.dumps([d, rng.getrandbits(8), [rng.getrandbits(8) for _ in range(16)]]))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "generate_payload_h dictionary/key-material diverges across "
        "same-seed build processes")
    assert len(first) > 1000, "dictionary output suspiciously small -- execution pin vacuous"


def test_provenance_seed_is_deterministic_across_processes():
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.provenance import _provenance_seed\n"
        "print(_provenance_seed())\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "provenance seed diverges across same-seed build processes")


def test_provenance_seed_unseeded_still_varies():
    """The CRITICAL regression pin: pre-fix _provenance_seed returned the
    literal 0 for every unseeded build -- zero diversity exactly where the
    transform exists to provide it.  Unseeded resolution must vary."""
    prog = (
        "import sys; sys.path.insert(0, '.')\n"
        "from obfuscator.provenance import _provenance_seed\n"
        "print(_provenance_seed())\n"
    )
    import os as _os
    env = {k: v for k, v in _os.environ.items() if k != "NX_BUILD_SEED"}
    env["PYTHONHASHSEED"] = "0"
    import subprocess as _sp, sys as _sys
    first = _sp.run([_sys.executable, "-c", prog], capture_output=True,
                    cwd=REPO, env=env, timeout=60, check=True, text=True).stdout
    second = _sp.run([_sys.executable, "-c", prog], capture_output=True,
                     cwd=REPO, env=env, timeout=60, check=True, text=True).stdout
    assert first.strip() not in ("", "0"), "provenance seed degenerate: " + first
    assert first != second, (
        "unseeded provenance seed is frozen across builds -- the zero-diversity "
        "regression is back")


def test_stage_seed_is_env_seed_deterministic_across_processes():
    prog = (
        "import sys, types; sys.path.insert(0, '.')\n"
        "from scripts.build import _stage_seed\n"
        "opts = types.SimpleNamespace(seed=None)\n"
        "print(_stage_seed(opts, 'llvm-codegen'), _stage_seed(opts, 'function-intent'))\n"
    )
    first = _emit_in_subprocess(prog)
    second = _emit_in_subprocess(prog)
    assert first == second, (
        "_stage_seed diverges across same-seed (NX_BUILD_SEED-only) builds")
    parts = first.strip().split()
    assert len(parts) == 2 and parts[0] != parts[1], (
        "per-stage purposes must not share a stream: " + first)


def test_counter_snapshot_restore_replays_byte_exact():
    """Retry-transparency primitive pin (2026-12-18 reproducibility defect).

    The fallback-compile retry loop snapshots the authority counters before
    the loop and restores them at the start of every attempt.  A partial
    failure that consumed draws before raising must not shift later
    same-purpose derivations: after restore, the replayed sequence must be
    byte-identical to the no-failure sequence.
    """
    from obfuscator.build_entropy import (
        build_bytes,
        configure_seed,
        restore_counters,
        snapshot_counters,
    )

    configure_seed(424242)
    try:
        pre = build_bytes("pin.retry-transparency.pre", 16)
        snap = snapshot_counters()
        # Simulate attempt 1: consumes draws, then "fails" partway.
        attempt1_partial = build_bytes("pin.retry-transparency.inblock", 16)
        build_bytes("pin.retry-transparency.more", 16)
        # Retry: restore, then replay exactly what a clean single pass does.
        restore_counters(snap)
        attempt2_full = build_bytes("pin.retry-transparency.inblock", 16)
        # The replayed draw must equal the partial attempt's first draw...
        assert attempt2_full == attempt1_partial
        # ...and the pre-snapshot draw must be reproducible as a control:
        configure_seed(424242)
        assert build_bytes("pin.retry-transparency.pre", 16) == pre
    finally:
        configure_seed(None)
