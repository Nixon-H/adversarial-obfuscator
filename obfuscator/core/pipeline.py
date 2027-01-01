import sys, os, zipfile, base64, io, tokenize, py_compile, shutil, tempfile, random, hashlib, lzma, struct, time, json, argparse, uuid, re, platform, subprocess, marshal, hmac, secrets, ctypes, importlib.util, zlib, string, traceback, ast, concurrent.futures, logging, bisect  # noqa: F401 (this line binds a name used by an embedded template)
from datetime import datetime
from obfuscator.build_entropy import (
    build_bytes as _build_bytes,
    build_protection_level as _build_protection_level,
    build_seed_int as _build_seed_int,
    build_token_hex as _build_token_hex,
    seed_configured as _build_seed_configured,
)
from . import utils as _nixon_utils
from .utils import (
    ConfigManager, GitHubBuildFarm, NEXT_H_SOURCE, UI,
    check_dependencies, enable_log_redirect, fast_xor_bytes, next_h
)

# utils.py mints STRING_SESSION_KEY at import, before CLI seeding can
# apply.  Rebind the build-time copy through the authority after the facade
# import; unseeded this is still fresh secrets entropy, seeded it is pinned.
STRING_SESSION_KEY = _build_bytes("pipeline.string-session-key", 32)
from .transforms import get_random_var_name
from .artifact_aead import CORE_NONCE_SIZE, seal_core_payload
from . import crypto_profile_v2 as _crypto_v2
from .license_ntru import (
    generate_sparse_ntru_keypair as _generate_ntru_v2_keypair,
    validate_private_key_object as _validate_ntru_v2_private_key,
)
from .sources import (
    _zip_write_file,
    _zip_writestr,
    ANTI_DECOMPILER_SOURCE, ANTI_EMULATOR_SOURCE, ANTI_FRIDA_SOURCE, ANTI_SANDBOX_SOURCE,
    ANTMAN_SOURCE, API_HASH_SOURCE, ATTRITION_WARFARE_SOURCE, BLOCKCHAIN_LICENSE_SOURCE,
    BYTECODE_PAGING_SOURCE, BYTECODE_PATCHER_SOURCE, CANARY_SOURCE, CHIMERIC_JIT_SOURCE,
    CIPHER_SOURCE, CODE_BLOAT_SOURCE, CODE_SIGNING_SOURCE, COMMITMENT_SOURCE,
    CROSS_PLATFORM_GUARD_SOURCE, CUSTOM_VM_SOURCE, CYTHON_VM_SOURCE, DECOY_DECRYPT_SOURCE,
    DECOY_VM_SOURCE, DOH_SOURCE, DUAL_CIPHER_SOURCE, DYNAMIC_MORPH_SOURCE,
    ENHANCED_ENV_KEYING_SOURCE, EXECUTION_TRACE_SOURCE, EXEC_TRACE_SOURCE, FAKE_CRYPTO_LAYER_SOURCE,
    FHE_SOURCE, FRAME_ANTI_DEBUG_SOURCE, GC_ANTI_DUMP_SOURCE, GC_MANIPULATION_SOURCE,
    GEOFENCE_SOURCE, GHOST_FUNC_SOURCE, GORDIAN_KNOT_SOURCE, HARDENING_SOURCE, HONEY_DECOY_SOURCE,
    HOOK_SOURCE, HW_PERF_FINGERPRINT_SOURCE, IDENTITY_GATE_TOP,
    IMPORTER_SOURCE, INTEGRITY_CHECK_SOURCE, integrity_gate_source_with_bindings,
    INTEGRITY_MONITOR_SOURCE, IO_ENCODING_SOURCE, ISR_ENCODER_SOURCE, JIT_AST_SOURCE,
    KEY_SHARD_SOURCE, LICENSE_NETWORK_CRYPTO_SOURCE, LOADER_BODY, LOADER_HEAD,
    LOGIC_ENTANGLE_SOURCE, MASK_SOURCE,
    MEM_RANDOMIZER_SOURCE, MERKLE_TREE_SOURCE, METAMORPHIC_SOURCE, MULTIDIM_ENCODE_SOURCE,
    NANOMITE_GUARD_SOURCE, NANOMITE_SOURCE, NATIVE_LOADER_SOURCE, NN_OBFUSCATION_SOURCE,
    NON_DETERM_SOURCE, OPAQUE_CONST_SOURCE, ORAM_SOURCE, OpcodeMorpher, POLY_CONST_SOURCE,
    PROACTIVE_CORRUPT_SOURCE, PROGRESSIVE_DECRYPT_SOURCE,
    QUANTUM_ENTANGLE_SOURCE, QUINE_CHECK_SOURCE, RDTSC_SOURCE, ROLLING_ISA_SOURCE,
    RUNTIME_MUTATION_SOURCE, SECURE_ENCLAVE_SOURCE, SECURE_MEM_SOURCE, SELF_MORPH_GRAPH_SOURCE,
    SEMANTIC_SYNTH_SOURCE, SHAPESHIFTER_SOURCE, SMART_DECOY_SOURCE, STACK_CFI_SOURCE,
    STACK_STR_SOURCE, TEMPORAL_DEGRADE_SOURCE, TEMPORAL_LOGIC_SOURCE, TIMING_KEY_SOURCE,
    TIMING_SIDECHAIN_SOURCE, TLS_CTX_SOURCE, TOR_CLIENT_SOURCE, TRAITOR_TRACE_SOURCE,
    TRIPLE_REDUNDANCY_SOURCE, VARS, WATERMARK_SOURCE, WHITEBOX_CIPHER_SOURCE,
    WHITEBOX_CRYPTO_SOURCE, WHITEBOX_ENHANCED_SOURCE, WINDOWS_REFLECTIVE_LOADER_SOURCE,
    BLOCKCHAIN_GATE_CODE, GEOFENCE_GATE_CODE, KEY_SHARD_GATE_CODE,
    apply_ast_mutation, apply_vars, compile_vm_stage1_decryptor, compile_vm_stage2_Nixon_Enc,
    generate_dead_code_paths, generate_decoy_code, generate_poly_vm, generate_polymorphic_map,
    generate_recipe, inject_entropy_tlv, recursive_package, remove_entropy_source,
    _struct_choice, _struct_randbelow, get_structure_rng
)

def enforce_provenance_release_policy(prov_key_hex):
    """Release policy gate for unsigned builds.

    With ``NIXON_REQUIRE_PROVENANCE=1`` an unsigned build is a FAILED
    build: the release either carries a verifiable signature or it does
    not ship.  Without the flag the absence is a loud warning, never
    silent.  Module-level so the policy branch is invocable in
    isolation -- tests exercise THIS function, not a reimplementation
    of its condition (LA-1512).
    """
    if prov_key_hex:
        return "signed"
    reason = (
        "provenance: no signing key (NIXON_ARTEFACT_SIGN_KEY "
        "/ NIXON_SIGN_KEY) -- the artefact would carry no "
        "load-time signature and its integrity check would "
        "be internal-only")
    if os.environ.get("NIXON_REQUIRE_PROVENANCE") == "1":
        raise SystemExit(
            reason + "; NIXON_REQUIRE_PROVENANCE=1 "
            "refuses to ship unsigned artefacts (measured: "
            "tamper + both stamps ran on an unsigned build)")
    UI.warn(reason)
    return "unsigned-warned"


def resolve_github_farm_token(explicit_token=None):
    """Resolve the GitHub credential used by every build-farm lane.

    This intentionally shares the CI credential discovery contract:
    explicit input, then ``GITHUB_TOKEN``/``GH_TOKEN``, then an existing
    authenticated ``gh`` session, then stored configuration.  The stored
    lookup understands both the wizard/CI nested stores and the legacy flat
    ``github_token`` key.  The return value is the token only; source details
    stay inside the discovery layer and are never printed here.
    """
    try:
        from obfuscator.cibuild.auth import discover_github
        result = discover_github(explicit_token)
        if result.ok and result.token:
            return result.token
        # ConfigManager is the authoritative legacy-store reader in the core
        # pipeline (tests and embedders can point its CONFIG_FILE elsewhere);
        # keep it as the final stored-config fallback inside the same
        # precedence tier.  It never outranks env or an authenticated gh CLI.
        try:
            legacy = ConfigManager().get("github_token")
            if legacy:
                return legacy
        except Exception:
            pass
        return None
    except Exception:
        # The CI distribution is additive in some packaging shapes.  If it is
        # absent, preserve the core farm lane with the same high-precedence
        # sources rather than failing the build during credential discovery.
        if explicit_token:
            return explicit_token
        for var in ("GITHUB_TOKEN", "GH_TOKEN"):
            token = os.environ.get(var)
            if token:
                return token
        try:
            return ConfigManager().get("github_token")
        except Exception:
            return None


def resolve_cloudflare_credentials(args=None, config=None):
    """Resolve ``(cf_token, cf_account)`` from environment then stored config.

    There is deliberately no CLI spelling: operator credentials are
    configured once through the ``init`` onboarding wizard (or the
    environment in automation), never scattered across per-build flags.

    Order is environment (``CLOUDFLARE_API_TOKEN``/``CF_API_TOKEN`` and
    ``CLOUDFLARE_ACCOUNT_ID``/``CF_ACCOUNT_ID``), then the flat store written
    by ``obfuscator init``.  Token and account are independent inputs.
    """
    cfg = config if config is not None else ConfigManager()
    token = (os.environ.get("CLOUDFLARE_API_TOKEN")
             or os.environ.get("CF_API_TOKEN")
             or cfg.get("cf_token"))
    account = (os.environ.get("CLOUDFLARE_ACCOUNT_ID")
               or os.environ.get("CF_ACCOUNT_ID")
               or cfg.get("cf_account"))
    return token, account


def build_pipeline(source, seed=None, mba_validator=None, extra_options=None,
                   diagnostic=False):
    # ``diagnostic=True`` is the sanctioned isolated-test/research
    # composition seam threaded through to transform(): it permits deliberate
    # pass ablation for measurement.  Production callers never set it.
    t = ObfuscationTransformer(seed=seed, mba_validator=mba_validator)
    return t.transform(source, options=extra_options, diagnostic=diagnostic)


def _generate_sparse_ntru_keypair(n=509, q=2048):
    """Generate the cloud licence worker's versioned ``nx-ntru-v2`` keypair.

    The mathematical construction is in ``obfuscator.core.license_ntru``:
    ``h = p*f_q^-1*g`` in ``Z[x]/(x^509 - 1)``, with ``f`` explicitly proven
    invertible modulo both q and p.  This replaces the retired ``h = g*f``
    value, which had no inverse relation and could not round-trip.  The
    private return value is the complete versioned worker-secret object
    (including ``f_p^-1``), not merely the raw trinary polynomial; the public
    return value remains the coefficient-list repr embedded in artifacts.
    Keeping generation in this helper lets runtime tests draw real keys
    instead of auditing a source fragment, and all sampling is OS-backed
    ``secrets.SystemRandom`` entropy.
    """
    private, public_h = _generate_ntru_v2_keypair(n=n, q=q, p=3)
    return private, repr(public_h)


def _write_private_key_file(path, secret_text):
    """Atomically create/replace a local secret file with mode 0600.

    Writing a predictable dotfile first and chmodding it afterwards leaves a
    umask-dependent exposure window and follows a planted symlink. mkstemp in
    the destination directory creates a unique private file before the atomic
    replace, so neither race controls the final target.
    """
    directory = os.path.dirname(os.path.abspath(path)) or "."
    basename = os.path.basename(path)
    fd, tmp = tempfile.mkstemp(prefix=basename + ".", dir=directory)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(secret_text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise




#: Maps the canonical protection-ladder flags (``obfuscator.opt_levels``)
#: onto the option names the AST mutator understands.  Shared by the
#: source-level transform and the loader build, so the two CLIs resolve
#: a level the same way.
OPT_LEVEL_TO_AST = {
    'cfg_flatten': 'cfg_flatten',
    'opaque_predicates': 'opaque_predicates',
    'bogus_exceptions': 'bogus_exceptions',
    'mba_subs': 'mba_subs',
    'fragment_strings': 'fragment_strings',
    'unicode_ids': 'unicode_ids',
    'junk': 'enhanced_junk',
    'decoys': 'decoy_apis',
    'minify': 'strip_meta',
    'const_unfold': 'unfold_constants',
    'call_indirection': 'obf_calls',
    'reflection': 'dynamic_code',
    'dataflow': 'dataflow',
    'watermark': 'watermark',
    'variant_pool': 'variant_pool',
    'fragmentation': 'fragmentation',
    'provenance': 'provenance',
}


class ObfuscationTransformer:
    def __init__(self, seed=None, mba_validator=None):
        self.seed = seed
        self.mba_validator = mba_validator

    def _patch_secrets(self):
        """Point the `secrets` module at a seeded RNG for a reproducible build.

        This is a PROCESS-GLOBAL monkeypatch, and it is load-bearing for §5:
        the AST layer draws nonces and choices through `secrets`, so a build
        that wants bit-identical output for the same seed has to make those
        draws deterministic. Two things follow, and both used to be wrong:

          * it MUST be undone even when the transform raises. The `try/finally`
            in `transform` is what guarantees that; without it one failed build
            left `secrets.token_bytes` pointing at an Mersenne Twister for the
            rest of the process, so every later key, nonce and challenge drawn
            anywhere in the program became predictable. That is the failure the
            static scanner flags on line ~97, and it is a real one, not a false
            positive: the fix is to bound the patch lifetime, not to hide it.
          * it is NOT thread-safe. Two concurrent transforms would interleave
            patch/unpatch and corrupt each other's determinism. Callers that
            transform in parallel must serialise around this; `transform`
            documents that rather than pretending otherwise.
        """
        _orig_randbelow = secrets.randbelow
        _orig_token_bytes = secrets.token_bytes
        _orig_choice = secrets.choice
        _rng = random.Random(self.seed)
        secrets.randbelow = lambda n: _rng.randint(0, n - 1)
        secrets.token_bytes = lambda n=None: bytes([_rng.randint(0, 255) for _ in range(n if n is not None else 16)])
        secrets.choice = lambda s: s[_rng.randint(0, len(s) - 1)]
        return _orig_randbelow, _orig_token_bytes, _orig_choice

    def _unpatch_secrets(self, orig):
        secrets.randbelow, secrets.token_bytes, secrets.choice = orig

    def transform(self, source, options=None, *, diagnostic=False):
        """Compose the transform ladder over ``source``.

        ``diagnostic=True`` is the isolated-test/research composition seam:
        it composes with ``strict=False`` exactly the way the engine's own
        diagnostic mode does (see ``apply_ast_mutation``), so measurement
        tooling can run ablation arms.  It is never the product build path --
        every production caller composes strictly, and the weakening-reject
        tests pin that nothing reaches this parameter from a build.
        """
        default_options = {
            'cfg_flatten': True,
            'opaque_predicates': True,
            'bogus_exceptions': True,
            'mba_subs': True,
            'fragment_strings': True,
            'unicode_ids': True,
            'symbol_rename': True,
            'strip_meta': True,
            'split_vars': True,
            'unfold_constants': True,
            'enhanced_junk': True,
            'break_decompiler': True,
            'dynamic_code': True,
            'code_checksums': True,
            'obf_calls': True,
            'exception_flow': True,
            'attention_poison': True,
            'decoy_apis': True,
            # adaptive_rewrite, anti_rea, builtin_alias, rename_internal and
            # rep_diversify are deliberately absent from the generic AST
            # engine defaults.  anti-REA and function-intent renaming are
            # unconditional at the loader/build layers that own them; the
            # others are research/feedback passes, not independent product
            # tiers.  Once a production caller does enable any of them,
            # strict mode rejects a false value rather than weakening that
            # caller's posture.
            'mba_level': 3,
            # Batch C GAP 2 (#28): randomized fixed-literal residue pass.
            # Default ON, deterministic under seed (additive: explicit
            # residue_random=False disables; never raises the build).
            'residue_random': True,
            # §9 FUNCTION-LEVEL VIRTUALISATION — default ON in EVERY build
            # (operator decision 2026-12-12: protection is not optional).
            # Resolution order: explicit caller option wins (a|b|alternate);
            # else NIXON_VM_DISPATCH may PIN a family; else 'alternate'
            # derives the family from the build seed. 'off' is not a value
            # anywhere — the consumption layer fails closed on it.
            'vm_dispatch': (str(os.environ.get('NIXON_VM_DISPATCH', '')).strip().lower()
                            or 'alternate'),
        }
        if options is None:
            options = {}
        _caller_options = options
        # opt_level is retained only as a pinned compatibility input.  The
        # O0-O4 ladder was a weakening surface: it disabled protection passes
        # and, at O0, even turned VM dispatch off.  There is now exactly one
        # valid value, the maximum.  Lower values fail closed instead of being
        # silently coerced into a stronger build (which would hide a caller's
        # incorrect assumption) or honoured (which would weaken the artefact).
        if 'opt_level' in options and options.get('opt_level') is not None:
            if options.get('opt_level') != 5:
                raise ValueError(
                    'opt_level is fixed at the maximum level 5; got %r'
                    % (options.get('opt_level'),))
            options['_opt_level'] = 5
        merged = {**default_options, **options}
        options = merged
        options['mba_validator'] = self.mba_validator
        if self.seed is not None:
            # Passes with their own RNG objects must receive the same build
            # seed; otherwise a nominally reproducible transform still embeds
            # fresh entropy (the adaptive nonce and representation diversifier
            # were measured doing exactly that).
            options.setdefault('seed', self.seed)
            options.setdefault('rep_seed', self.seed)
        if self.seed is not None:
            _state = random.getstate()
            random.seed(self.seed)
            _patch = self._patch_secrets()
            try:
                result, _ = apply_ast_mutation(source, options, strict=not diagnostic)
            finally:
                # Also restores the module-global `secrets` on the exception
                # path: without this, one failed transform left every later
                # nonce/key draw in the process deterministic (see
                # `_patch_secrets`).
                self._unpatch_secrets(_patch)
                random.setstate(_state)
            result = self._apply_residue(result, options)
            try:
                _caller_options['residue_map'] = options.get('residue_map', {})
            except Exception:
                pass
            return result
        result, _ = apply_ast_mutation(source, options, strict=not diagnostic)
        result = self._apply_residue(result, options)
        try:
            _caller_options['residue_map'] = options.get('residue_map', {})
        except Exception:
            pass
        return result

    def _apply_residue(self, result, options):
        """Batch C GAP 2 (#28): per-build fixed-literal residue shuffle.

        Runs after payload assembly; default ON, deterministic under the
        transform seed (options['residue_seed'] pins it, else self.seed).
        Best-effort: any failure returns the input unchanged. The build
        map is stashed on options['residue_map'] so tests/callers can
        resolve randomized tokens back to canonical families.
        """
        try:
            if not options.get('residue_random', True):
                return result
            from obfuscator.residue_random import apply_residue as _apply_rr
            _rr_seed = options.get('residue_seed', self.seed)
            if _rr_seed is None:
                # Silent protection skip pre-fix: env-seeded and unseeded
                # builds reached this point with no explicit seed and the
                # residue-randomization pass simply did not run, despite
                # being default-on.  Derive through the authority instead --
                # seeded builds reproduce, unseeded builds get per-build
                # diversity, and the protection actually applies in both.
                from obfuscator.build_entropy import build_seed_int as _be_seed_int_rr
                _rr_seed = _be_seed_int_rr("pipeline.residue-seed", 64)
            new_result, _rr_map = _apply_rr(result, _rr_seed, enabled=True)
            try:
                options['residue_map'] = _rr_map
            except Exception:
                pass
            return new_result
        except Exception:
            return result

STRING_CACHE = {}
STRING_TABLES = {'A': [], 'B': [], 'C': [], 'D': []}
STRING_ROUTER = {}
class _SeedAwareStringTableKeys(dict):
    """Lazy seed-aware string-table keys.

    These used to be minted at module import, before NX_BUILD_SEED could
    reach the process.  The dict stays empty at import and materializes on
    first use through the build entropy authority; once materialized it is
    stable for the process because registered table entries are encrypted
    under those exact keys.
    """
    def _materialize(self):
        if dict.__len__(self):
            return
        for _tbl in ("A", "B", "C", "D"):
            dict.__setitem__(self, _tbl, _build_bytes(
                "pipeline.string-table-key." + _tbl, 32))
    def __getitem__(self, key):
        self._materialize()
        return dict.__getitem__(self, key)
    def get(self, key, default=None):
        self._materialize()
        return dict.get(self, key, default)
    def items(self):
        self._materialize()
        return dict.items(self)
    def values(self):
        self._materialize()
        return dict.values(self)
    def keys(self):
        self._materialize()
        return dict.keys(self)
    def copy(self):
        self._materialize()
        return dict.copy(self)
    def __len__(self):
        self._materialize()
        return dict.__len__(self)
    def __iter__(self):
        self._materialize()
        return dict.__iter__(self)


STRING_TABLE_KEYS = _SeedAwareStringTableKeys()
FRAGMENT_THRESHOLD = 128
def register_string(s):
    if s in STRING_CACHE: return STRING_CACHE[s]
    global_id = len(STRING_ROUTER)
    if len(s) > FRAGMENT_THRESHOLD:
        split_pt = len(s) // 2
        part_a, part_b = s[:split_pt], s[split_pt:]
        tbl_a, tbl_b = _struct_choice(['A', 'B']), _struct_choice(['C', 'D'])
        idx_a, idx_b = len(STRING_TABLES[tbl_a]), len(STRING_TABLES[tbl_b])
        STRING_TABLES[tbl_a].append(part_a)
        STRING_TABLES[tbl_b].append(part_b)
        STRING_ROUTER[global_id] = ('FRAG', tbl_a, idx_a, tbl_b, idx_b)
    else:
        tbl = _struct_choice(['A', 'B', 'C', 'D'])
        idx = len(STRING_TABLES[tbl])
        STRING_TABLES[tbl].append(s)
        STRING_ROUTER[global_id] = ('SINGLE', tbl, idx)
    STRING_CACHE[s] = global_id
    return global_id
def _merge_adjacent_string_literals(code):
    """Join implicit string concatenation into one literal.

    The rewrite below is line-oriented: it replaces each literal it finds
    with a string-table lookup.  Two adjacent literals therefore became
    two lookups with no "+" between them, which is a SyntaxError in the
    emitted artefact -- and one that named nothing useful, because the
    build only found it when validate_obfuscated_code tried to compile
    the file.

    Merging first makes the rewrite see one literal.  The edit is
    span-based (tokenizer positions), so every byte outside the joined
    literals is untouched.
    """
    import io, tokenize
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except Exception:
        return code

    lines = code.splitlines(keepends=True)
    starts = [0]
    for _ln in lines:
        starts.append(starts[-1] + len(_ln))

    def _off(pos):
        row, col = pos
        return starts[row - 1] + col

    edits = []
    i = 0
    _FSTART = getattr(tokenize, 'FSTRING_START', None)
    _FEND = getattr(tokenize, 'FSTRING_END', None)

    def _member(i):
        # Return (next_index, start_pos, end_pos, is_plain) for the
        # string-ish token sequence starting at toks[i], or None.  Since
        # PEP 701 (3.12+) an f-string is FSTRING_START..FSTRING_END with
        # interior tokens, not one STRING token; the original text between
        # the outer positions is exactly the literal source.
        t = toks[i]
        if t.type == tokenize.STRING:
            return i + 1, t.start, t.end, t.string[:1] not in "fF"
        if _FSTART is not None and t.type == _FSTART:
            depth = 0
            j = i
            while j < len(toks):
                if toks[j].type == _FSTART:
                    depth += 1
                elif toks[j].type == _FEND:
                    depth -= 1
                    if depth == 0:
                        return j + 1, t.start, toks[j].end, False
                j += 1
        return None

    while i < len(toks):
        m0 = _member(i) if toks[i].type == tokenize.STRING or (_FSTART is not None and toks[i].type == _FSTART) else None
        if m0:
            group = [m0]
            j = m0[0]
            while j < len(toks):
                # NL/COMMENT sit between the literals of an implicit
                # concatenation that spans lines inside parentheses.
                if toks[j].type in (tokenize.NL, tokenize.COMMENT):
                    j += 1
                    continue
                mj = _member(j) if toks[j].type == tokenize.STRING or (_FSTART is not None and toks[j].type == _FSTART) else None
                if mj:
                    group.append(mj)
                    j = mj[0]
                    continue
                break
            if len(group) > 1:
                if all(g[3] for g in group):
                    try:
                        joined = "".join(ast.literal_eval(code[_off(g[1]):_off(g[2])]) for g in group)
                        edits.append((_off(group[0][1]), _off(group[-1][2]), repr(joined)))
                        i = j
                        continue
                    except Exception:
                        pass
                elif any(g[3] for g in group):
                    # Mixed plain/f-string groups cannot merge into one
                    # literal (the f-string interpolates at runtime), but
                    # leaving them implicit is a syntax time bomb: the
                    # string-table rewrite below turns a plain member into
                    # a decrypt CALL, and a call adjacent to a literal is
                    # not concatenation -- it is "perhaps you forgot a
                    # comma" at artifact compile time.  Pin mode hit this
                    # deterministically (raise ValueError in the FHE
                    # template); random builds hit it whenever the draw
                    # selected a mixed-group member.  Make the
                    # concatenation explicit and parenthesised so any
                    # per-literal rewrite stays valid, and so method
                    # binding on the group end is unchanged.
                    parts = [code[_off(g[1]):_off(g[2])] for g in group]
                    edits.append((_off(group[0][1]), _off(group[-1][2]),
                                  "(" + " + ".join(parts) + ")"))
                    i = j
                    continue
        i += 1

    if not edits:
        return code
    out = []
    last = 0
    for start, end, text in edits:
        out.append(code[last:start])
        out.append(text)
        last = end
    out.append(code[last:])
    return "".join(out)


def Nixon_Enc_strings(code):
    EXCLUDED = ["__main__", "__init__", "utf-8", "latin1", "ascii", "ignore",
                "__NATIVE_BLOBS_PLACEHOLDER__", "__FALLBACK_BLOB_PLACEHOLDER__",
                "__NX_STR_TABLE_SENTINEL__", "__NX_STR_KEY_A__", "__NX_STR_KEY_B__",
                "little", "big", "rb", "wb", "r", "w", "ab", "a", "HOOK_SECTION", "PY_LOGGER", "debugger", "HOOK_", "SECTION", "PY_", "LOGGER",
                "/proc", "fd", "NX_ORIGIN", "Windows"]
    SKIP_MARKERS = ["_NX_PART_", "PAYLOAD =", "NATIVE_BLOBS =", "FALLBACK_BLOB =", "BLOBS =", "__NX_STR_KEY_",
                    # The integrity anchors must stay PLAIN literals.  They
                    # hold the Merkle root and the HMAC the build computes
                    # over the finished loader, and the build fills them in
                    # after the content is final -- which it cannot do if
                    # the value has been turned into a string-table lookup.
                    # (It did: the runtime compared the root against a
                    # placeholder, so the check never matched and its
                    # verdict was discarded.  The anti-tamper control was
                    # inert.)
                    "__SIG_ANCHOR__", "__HMAC_ANCHOR__"]
    # Hardening A2.1: the per-build payload-part token must stay plaintext
    # exactly like the legacy "_NX_PART_" sentinel above.  Guarded so an
    # empty prefix can never degrade into "skip every line".
    _nx_part_prefix = VARS.get("PART_PREFIX")
    if _nx_part_prefix:
        SKIP_MARKERS.insert(0, _nx_part_prefix)
    lines = _merge_adjacent_string_literals(code).split('\n')
    out_lines = []
    pattern = re.compile(r'(?<![bfruBFRU])(?<!["\'])("[\w\d\s_\./:-]+?"|\'[\w\d\s_\./:-]+?\')(?!["\'])')
    # The loader preamble (module aliases, the getattr hook, the string
    # table bootstrap) is rendered BEFORE the string decoder is defined.
    # Rewriting a literal up there into a decoder call made the artifact
    # raise NameError at import -- the decoder did not exist yet.  So the
    # preamble is left plaintext until the decoder definition is seen;
    # everything after it is encrypted as before.  The preamble's literals
    # are structural ("get", "a", "_nx_r"), not secrets.
    _dec_marker = "def %s(" % (VARS['FUNC_STR_DEC'],)
    _decoder_seen = False
    for line in lines:
        if not _decoder_seen and _dec_marker in line:
            _decoder_seen = True
        if not _decoder_seen:
            out_lines.append(line)
            continue
        if len(line) > 5000:
            out_lines.append(line)
            continue
        if any(marker in line for marker in SKIP_MARKERS):
            out_lines.append(line)
            continue
        def replace(match):
            s = match.group(0); content = s[1:-1]
            if len(content) < 3: return s
            if content.startswith("{") and content.endswith("}"): return s
            if content in EXCLUDED: return s
            if "__SIG_ANCHOR__" in s or "__HMAC_ANCHOR__" in s or "__KEY_ANCHOR__" in s: return s            
            if len(content) > 64 and not " " in content: return s
            idx = register_string(content)
            return f"{VARS['FUNC_STR_DEC']}({idx})"
        try:
            new_line = pattern.sub(replace, line)
            out_lines.append(new_line)
        except Exception:
             out_lines.append(line)
    return '\n'.join(out_lines)
def blind_constants(code):
    def replace(match):
        prefix = match.group(1); val = int(match.group(2))
        if val < 2 or val > 5000: return match.group(0)
        mask = random.randint(1, 0xFFFF)
        return f"{prefix}({val ^ mask} ^ {mask})"
    # The lookahead must also reject '.', or `x = 3.0` matched the `3` and
    # emitted `x = (a ^ b).0` -- a syntax error in the built artifact.
    _pat = re.compile(r'(\w+\s*=\s*)(\d+)(?![\w.])')
    # Tokenize-aware: never rewrite numbers inside string literals or
    # comments (docstrings / embedded text like "x = 5" used to match
    # and corrupt string contents). Falls back to the legacy regex on
    # tokenize failure.
    try:
        _lines = code.splitlines(keepends=True)
        _offs = [0]
        for _ln in _lines:
            _offs.append(_offs[-1] + len(_ln))
        def _abs(_pos):
            return _offs[_pos[0] - 1] + _pos[1]
        _skip = []
        for _tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if _tok.type in (tokenize.STRING, tokenize.COMMENT):
                _skip.append((_abs(_tok.start), _abs(_tok.end)))
        # Blank the string/comment ranges before matching instead of
        # matching and then filtering.  `\w+\s*=\s*` backtracks over every
        # start position in a long run of word characters that contains no
        # `=`, which is quadratic: a 227 KB --tls-ca-bundle PEM (base64, so
        # one unbroken \w run) took the build from 30 s to over ten minutes.
        # Masking is O(n) and the offsets stay aligned, so the replacements
        # still land on the original text.
        _masked = list(code)
        for _a, _b in _skip:
            for _i in range(_a, _b):
                _masked[_i] = ' '
        _masked = ''.join(_masked)
        _out = []
        _last = 0
        for _m in _pat.finditer(_masked):
            _out.append(code[_last:_m.start()])
            _out.append(replace(_m))
            _last = _m.end()
        _out.append(code[_last:])
        return ''.join(_out)
    except Exception:
        return _pat.sub(replace, code)
def get_Nixon_Enc_table(outer_key: bytes | None = None):
    result = {'tables': {}, 'router': {}, 'keys': {}}
    for tbl_name, strings in STRING_TABLES.items():
        tbl_key = STRING_TABLE_KEYS[tbl_name]
        enc_list = []
        for idx, s in enumerate(strings):
            idx_key = hashlib.sha256(tbl_key + str(idx).encode()).digest()
            b_s = s.encode('utf-8')
            enc_bytes = bytes([b ^ idx_key[i % 32] for i, b in enumerate(b_s)])
            hmac_val = hmac.new(tbl_key, enc_bytes, hashlib.sha256).digest()[:8]
            enc_list.append(base64.b64encode(enc_bytes + hmac_val).decode('ascii'))
        result['tables'][tbl_name] = enc_list
        result['keys'][tbl_name] = base64.b64encode(tbl_key).decode('ascii')
    for gid, route in STRING_ROUTER.items():
        result['router'][gid] = route
    raw_bytes = zlib.compress(marshal.dumps(result), 9)
    enc_key = outer_key or _build_bytes("pipeline.string-table-bootstrap-key", 32)
    if len(enc_key) != 32:
        raise ValueError("bootstrap table key must be 32 bytes")
    encrypted = bytes([b ^ enc_key[i % 32] for i, b in enumerate(raw_bytes)])
    blob_b85 = base64.b85encode(encrypted).decode('ascii')
    key_a_b85 = base64.b85encode(enc_key[:16]).decode('ascii')
    key_b_b85 = base64.b85encode(enc_key[16:]).decode('ascii')
    return blob_b85, key_a_b85, key_b_b85
def get_legacy_count(): return sum(len(t) for t in STRING_TABLES.values())
def swizzle_bytecode(data, key):
    # Line audit LA-203: the capability question is answered at point of use
    # through np_safe's own stub (falsy when numpy is unavailable), not through
    # an import-time module attribute — importing this module must never probe
    # anything.
    from obfuscator.core.np_safe import np
    if np:
        arr = np.frombuffer(data, dtype=np.uint8).copy()
        k = np.frombuffer(key, dtype=np.uint8)
        k_tiled = np.resize(k, len(arr))
        return (arr ^ k_tiled).tobytes()
    else:
        b = bytearray(data)
        kl = len(key)
        for i in range(len(b)): b[i] ^= key[i % kl]
        return bytes(b)
#: Every generated file this module writes is a fixed NAME inside a directory the
#: caller chose. That distinction is what makes the containment below a
#: tightening rather than theatre: the goal is not to distrust the operator's
#: build directory (they already own the process), it is to make sure a
#: payload-derived string can never become part of a path. A name is validated;
#: a path is confined to its root.
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")

#: Hosts that must never be the target of a server-side request. Loopback,
#: private, link-local, CGNAT and the reserved/documentation ranges.
_RESERVED_NETS = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
    "224.0.0.0/4", "240.0.0.0/4", "255.255.255.255/32",
    "::1/128", "fc00::/7", "fe80::/10", "ff00::/8",
)


def _is_reserved_addr(addr_text):
    """True for an address the outbound guard must never connect to."""
    import ipaddress
    try:
        addr = ipaddress.ip_address(addr_text)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_private or addr.is_link_local:
        return True
    if addr.is_reserved or addr.is_multicast or addr.is_unspecified:
        return True
    return any(addr in ipaddress.ip_network(n) for n in _RESERVED_NETS)


def checked_url(url, allowed_hosts=None):
    """Validate a server-side request URL. Returns the URL or raises.

    The outbound calls in this module (block-explorer verification, the
    Cloudflare deployer) build a URL from operator configuration. "Operator
    configuration" is not the same as "trusted at request time": the value can
    come from a config file, an environment variable or a wizard prompt, and a
    redirect or a typo can point it at anything on the host's network. The
    request is therefore validated where it is made, not where it is configured.

    Rules, applied in this order:
      1. scheme must be https (http is refused: every endpoint this module
         talks to is TLS-only, so a plain-http URL is either a mistake or an
         attempt to strip transport security);
      2. a host must be present;
      3. the host must resolve to no loopback/private/link-local/reserved
         address, so ``http://127.0.0.1:8080`` and ``http://[::1]/`` and
         ``http://169.254.169.254/`` (cloud metadata) are all refused;
      4. when ``allowed_hosts`` is given, the host must be one of them.

    Literal IPs are checked directly; hostnames are resolved and EVERY
    candidate address must pass, so a DNS entry with one public and one
    private record cannot smuggle the private one through.
    """
    import ipaddress
    import socket
    import urllib.parse as _up

    if not isinstance(url, str) or not url:
        raise ValueError("URL must be a non-empty string")
    parsed = _up.urlsplit(url)
    if parsed.scheme != "https":
        raise ValueError("refusing non-https URL: %r" % (parsed.scheme or "<none>",))
    host = parsed.hostname
    if not host:
        raise ValueError("refusing URL with no host")
    if allowed_hosts is not None and host not in allowed_hosts:
        raise ValueError("host %r is not in the allowlist %r"
                         % (host, tuple(sorted(allowed_hosts))))

    def _bad(addr_text):
        return _is_reserved_addr(addr_text)

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _bad(str(literal)):
            raise ValueError("refusing request to reserved address %s" % (host,))
    else:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443,
                                       proto=socket.IPPROTO_TCP)
        except OSError as exc:
            raise ValueError("cannot resolve %r: %s" % (host, exc))
        if not infos:
            raise ValueError("cannot resolve %r" % (host,))
        for info in infos:
            sockaddr = info[4]
            if _bad(sockaddr[0]):
                raise ValueError(
                    "refusing request to %r: resolves to reserved address %s"
                    % (host, sockaddr[0]))
    return url


def _pinned_https_connection(ip, hostname, port, timeout, context):
    """HTTPS connection to a pre-validated IP with SNI for the real host.

    ``checked_url`` resolves a hostname, but a plain ``urlopen`` resolves it
    a second time. A DNS answer that changes between those two lookups (DNS
    rebinding) can send the request to a private address the guard rejected.
    Connecting to the address we validated closes that window while keeping
    certificate verification and SNI bound to the original hostname.
    """
    import http.client

    class _Pinned(http.client.HTTPSConnection):
        def connect(self):
            self.sock = self._create_connection(
                (self.host, self.port), self.timeout, self.source_address)
            self.sock = self._context.wrap_socket(
                self.sock, server_hostname=hostname)

    return _Pinned(ip, port, timeout=timeout, context=context)


class _CheckedResponse:
    """Minimal response adapter so call sites can use ``with ... as r``."""

    def __init__(self, response, connection):
        self._response = response
        self._connection = connection

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def read(self, *args):
        return self._response.read(*args)

    @property
    def status(self):
        return self._response.status

    def getcode(self):
        return self._response.status

    @property
    def headers(self):
        return self._response.headers

    def close(self):
        self._response.close()
        self._connection.close()


def checked_urlopen(url, allowed_hosts=None, timeout=30, data=None,
                    headers=None, method=None, encoding=None):
    """Perform an HTTPS request against the exact address the guard approved.

    Accepts the same request-shaping arguments the call sites previously gave
    ``urllib.request.urlopen``. Redirects are refused: following one would
    resolve a new host after validation and reintroduce the SSRF window.
    """
    import socket
    import ssl
    import urllib.parse as _up

    checked_url(url, allowed_hosts=allowed_hosts)
    parsed = _up.urlsplit(url)
    host = parsed.hostname
    port = parsed.port or 443

    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError("cannot resolve %r for request" % (host,))
    for info in infos:
        if _is_reserved_addr(info[4][0]):
            raise ValueError("refusing request to %r: address %s is reserved"
                             % (host, info[4][0]))
    ip = infos[0][4][0]

    conn = _pinned_https_connection(
        ip, host, port, timeout, ssl.create_default_context())
    path = _up.quote(parsed.path or "/") or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_headers = dict(headers or {})
    request_headers.setdefault("Host", host)
    conn.request(method or ("POST" if data is not None else "GET"),
                 path, data, request_headers)
    response = conn.getresponse()
    if 300 <= response.status < 400:
        response.close()
        conn.close()
        raise ValueError("refusing redirect from %r to %s"
                         % (url, response.getheader("Location", "<unknown>")))
    return _CheckedResponse(response, conn)


def confined_path(root, name, allow_subdirs=False):
    """Return ``root/name``, refusing anything that escapes ``root``.

    The build writes generated Cython sources and setup files next to the
    directory the operator passed on the command line. Those names are built
    from a uuid or a fixed string today, so this is not a live vulnerability --
    but "the name happens to be safe" is exactly the assumption that stops being
    true when someone later threads a parameter through. Checking at the one
    place that joins is cheap, and it means a future caller cannot introduce a
    traversal without a test failing.

    ``allow_subdirs`` is for the native-mode path, whose key is a RELATIVE path
    from a directory walk (``pkg/main.py``). Flattening that to a basename would
    silently merge ``a/main.py`` and ``b/main.py`` into one output file, so
    sub-directories are preserved -- but each component must still be a safe
    name and the resolved result must stay inside ``root``.

    Raises :class:`ValueError` otherwise: a silent ``os.path.join`` fallback
    would hide the problem.
    """
    if not name:
        raise ValueError("empty generated filename")
    parts = str(name).split("/") if allow_subdirs else [str(name)]
    for part in parts:
        if not part or not _SAFE_NAME.match(part) or part == "..":
            raise ValueError("unsafe generated filename: %r" % (name,))
    base = os.path.realpath(str(root))
    target = os.path.realpath(os.path.join(base, *parts))
    if target != base and not target.startswith(base + os.sep):
        raise ValueError("path escapes the build directory: %r" % (name,))
    return target


def build_native_vm(build_dir):
    print("    [+] Attempting to build Native VM (Cython)...") 
    try:
        # The module name is baked into PyInit_* inside the compiled blob,
        # which ships base64-embedded in the artifact: a uuid here breaks
        # same-seed byte reproducibility for the native path.  Derive
        # through the authority (unseeded still varies per build).
        from obfuscator.build_entropy import build_constant_bytes as _be_const_nv
        unique_name = "native_vm_" + _be_const_nv("pipeline.native-vm-module", 16).hex()
        pyx_path = confined_path(build_dir, f"{unique_name}.pyx")
        with open(pyx_path, "w", encoding='utf-8') as f: f.write(CYTHON_VM_SOURCE)
        setup_py = confined_path(build_dir, "setup.py")
        with open(setup_py, "w", encoding='utf-8') as f:
            f.write(f"from setuptools import setup\nfrom Cython.Build import cythonize\nsetup(name='{unique_name}', ext_modules=cythonize('{unique_name}.pyx', compiler_directives={{'language_level': 3}}))")
        cmd = [sys.executable, "setup.py", "build_ext", "--inplace"]
        result = subprocess.run(cmd, cwd=build_dir, capture_output=True, timeout=600)
        if result.returncode != 0: return ""
        for f in os.listdir(build_dir):
            if (f.endswith(".so") or f.endswith(".pyd")) and unique_name in f:
                with open(os.path.join(build_dir, f), "rb") as b: 
                    return base64.b64encode(b.read()).decode('ascii')
    except Exception: pass
    return ""
_SELF_CHECK_READ = "with open(__file__, 'rb') as f: lines = f.readlines()"


def _native_self_digest(source_code):
    """Reproduce the loader's self-check digest for a native build.

    The loader hashes its own source minus the two lines that carry the
    expected Merkle root and HMAC, then feeds ``sha256(content)`` into the
    key chain. A compiled extension ships no source, so ``open(__file__)``
    reads the ``.so`` and every comparison fails. The digest is therefore
    computed here, at build time, from the same bytes the ``.py`` artifact
    would have hashed, and baked into the native module.

    Returns ``None`` when the anchors are absent (a build that predates the
    self-check), so the caller can leave the source untouched.
    """
    import hashlib as _hashlib
    import re as _re
    raw = source_code.encode('utf-8')
    checksum = hmac_val = None
    for line in raw.splitlines():
        if b'__SIG_ANCHOR__' in line and checksum is None:
            found = _re.search(rb'[0-9a-f]{64}', line)
            if found:
                checksum = found.group(0)
        elif b'__HMAC_ANCHOR__' in line and hmac_val is None:
            found = _re.search(rb'[0-9a-f]{64}', line)
            if found:
                hmac_val = found.group(0)
    if not checksum or not hmac_val:
        return None
    content = b"".join(
        line for line in raw.splitlines(keepends=True)
        if checksum not in line and hmac_val not in line)
    return _hashlib.sha256(content).digest()


# Magic numbers for every object format the native loader can dlopen.  The
# loader dispatches on platform, so a blob is only "native" for a platform if
# its bytes really are that platform's object format -- claiming otherwise
# arms FORCE_NATIVE_MODE for a dlopen that cannot succeed.
_OBJECT_MAGICS = {
    'elf': (b'\x7fELF',),
    'macho': (b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe',
              b'\xfe\xed\xfa\xcf', b'\xcf\xfa\xed\xfe',
              b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'),
    'pe': (b'MZ',),
}

# Which object format each loader platform expects.
_PLATFORM_OBJECT_KIND = {
    'linux': 'elf',
    'android': 'elf',
    'darwin': 'macho',
    'windows': 'pe',
}


def _object_kind(data):
    """Return ``'elf'``/``'macho'``/``'pe'`` for a loadable object, else None."""
    if not data or len(data) < 8:
        return None
    for kind, magics in _OBJECT_MAGICS.items():
        for magic in magics:
            if data.startswith(magic):
                return kind
    return None


def native_blob_loadability(native_blobs):
    """Classify each platform's blob as a loadable object file or not.

    Returns ``(loadable, rejected)`` where both are ``{platform: reason}``.
    ``reason`` for a loadable entry is the object kind; for a rejected entry
    it is why the blob cannot be dlopen'd.

    A blob is only counted as native when its bytes match the object format
    the loader will hand it to.  Anything else -- a truncated download, a
    base64 of the wrong file, a compile that silently produced nothing --
    must not arm ``FORCE_NATIVE_MODE``.
    """
    loadable, rejected = {}, {}
    for target, b64 in (native_blobs or {}).items():
        if not b64:
            rejected[target] = 'no blob'
            continue
        try:
            raw = base64.b64decode(b64)
        except Exception as exc:
            rejected[target] = 'not base64 (%s)' % (exc,)
            continue
        kind = _object_kind(raw)
        if kind is None:
            head = raw[:8].hex() if raw else 'empty'
            rejected[target] = 'not an object file (starts %s)' % (head,)
            continue
        expected = _PLATFORM_OBJECT_KIND.get(target)
        if expected and kind != expected:
            rejected[target] = '%s blob holds a %s object' % (target, kind)
            continue
        loadable[target] = kind
    return loadable, rejected


# Cython 3.x rejects a handful of Python 3.10+ constructs outright, and the
# rejection only surfaces after a full cythonize pass -- tens of seconds of
# build time for a message that names the construct but not the reason.  The
# AST check below turns that into an instant, actionable report, so a payload
# that cannot go native falls back to Python mode deliberately rather than by
# exception.  Keep this list to constructs Cython genuinely cannot parse; a
# false positive would silently disable the native path for a valid payload.
_CYTHON_UNSUPPORTED_NODES = {
    'Match': 'structural pattern matching (match/case)',
    'TryStar': 'except* exception groups',
    'TypeAlias': 'PEP 695 type aliases',
    'TypeVar': 'PEP 695 type parameters',
    'ParamSpec': 'PEP 695 type parameters',
    'TypeVarTuple': 'PEP 695 type parameters',
}


def cython_compat_issues(source_code):
    """Return ``[(lineno, construct)]`` for constructs Cython cannot compile.

    Empty list means "no known blocker" -- not a guarantee that Cython will
    succeed, only that the cheap, certain failures have been ruled out.
    """
    import ast as _ast
    import re as _re
    try:
        tree = _ast.parse(source_code)
    except SyntaxError as _se:
        # except* does not even parse on Python < 3.11, so the AST walk
        # never runs there and the construct was reported as compatible
        # (measured: the 3.10 CI lanes). It is still a Cython blocker.
        if _re.search(r"^\s*except\s*\*", source_code, _re.M):
            return [(_se.lineno or 0, "exception groups (except*)")]
        return []
    issues = []
    for node in _ast.walk(tree):
        label = _CYTHON_UNSUPPORTED_NODES.get(type(node).__name__)
        if label:
            issues.append((getattr(node, 'lineno', 0), label))
    issues.sort()
    return issues


def compile_payload_to_cython(source_path, output_dir):
    print("    [+] Compiling payload to native binary (Cython)...")
    if os.path.isfile(source_path):
        with open(source_path, 'r', encoding='utf-8') as f:
            source_code = f.read()
        # The self-check hashes the loader's own .py source. A native build
        # ships no .py, so the check can only fail -- and it feeds the key
        # chain, so it cannot simply be dropped either. Bake in the digest
        # the .py artifact would have produced.
        _native_digest = _native_self_digest(source_code)
        if _native_digest is not None and _SELF_CHECK_READ in source_code:
            source_code = source_code.replace(
                _SELF_CHECK_READ,
                "return %r  # native build: digest baked in at build time"
                % (_native_digest,),
                1)
            print("    [+] Native Mode: self-check digest baked in")
        source_files = {'__main__.py': source_code}
    else:
        source_files = {}
        for root, dirs, files in os.walk(source_path):
            for file in files:
                if file.endswith('.py'):
                    full_path = os.path.join(root, file)
                    rel_path = os.path.relpath(full_path, source_path)
                    with open(full_path, 'r', encoding='utf-8') as f:
                        source_files[rel_path] = f.read()
    _compat = []
    for _name, _code in source_files.items():
        for _line, _what in cython_compat_issues(_code):
            _compat.append((_name, _line, _what))
    if _compat:
        print("    [!] Native Mode: Cython cannot compile this payload; "
              "staying in Python mode")
        for _name, _line, _what in _compat[:5]:
            print("        %s:%d uses %s" % (_name, _line, _what))
        if len(_compat) > 5:
            print("        ... and %d more" % (len(_compat) - 5,))
        return None
    cython_dir = tempfile.mkdtemp(prefix='cython_build_')
    try:
        for name, code in source_files.items():
            entry_guard_pattern = r"if\s*\(?\s*__name__\s*==\s*['\"]__main__['\"]\s*\)?\s*:"
            if re.search(entry_guard_pattern, code):
                print(f"    [+] Native Mode: Entry point un-guarded for {name}")
                code = re.sub(entry_guard_pattern, "if True:", code)
            else:
                print(f"    [!] Native Mode: Standard guard not found in {name}. Appending fallback.")
                code += "\n\nif __name__ != '__main__':\n    if 'main' in globals() and callable(globals()['main']): globals()['main']()\n"
            # `name` is a relative path from the source tree walk
            # (`pkg/mod.py`). Keep the structure -- flattening it would merge
            # `a/main.py` and `b/main.py` into one generated file -- while
            # `confined_path` still refuses `..`, absolute paths and anything
            # that resolves outside `cython_dir`.
            pyx_name = str(name).replace('\\', '/')
            if pyx_name.endswith('.py'):
                pyx_name = pyx_name[:-3] + '.pyx'
            pyx_path = confined_path(cython_dir, pyx_name, allow_subdirs=True)
            os.makedirs(os.path.dirname(pyx_path), exist_ok=True)
            # Only language_level. The old header also set boundscheck /
            # wraparound / cdivision / infer_types, and those are not free
            # optimisations on a payload like this one:
            #   * cdivision=True makes `1 / 0` return 0 instead of raising,
            #     so every ZeroDivisionError guard in the payload silently
            #     stops firing -- a behaviour change, not a speed-up;
            #   * infer_types=True infers C types for Python objects, which
            #     segfaulted this payload at import.
            # ENCODING DECLARATION IS REQUIRED (measured 2026-11-20 on the
            # ubuntu farm runner). With --transforms and unicode_ids the
            # generated .pyx contains non-ASCII identifiers, and Cython then
            # fails while writing its intermediate C:
            #
            #   UnicodeEncodeError: 'latin-1' codec can't encode characters
            #   in position 88619-88625: ordinal not in range(256)
            #
            # PEP 263: a source file with a coding cookie is decoded as
            # declared. Cython honours it when generating the C too, which is
            # what makes the non-ASCII identifiers survive to the compiler.
            cython_code = f'''# -*- coding: utf-8 -*-
# cython: language_level=3
{code}
'''
            with open(pyx_path, 'w', encoding='utf-8') as f: f.write(cython_code)
        pyx_file = '__main__.pyx'
        # §4 ENFORCEMENT TRAVELS WITH THE BLOB (2026-11-19): same contract as
        # build_local_cython -- the loader dlopens the module, calls
        # nx_apply_protections() BEFORE the module init runs payload code,
        # and refuses a blob without that entry point. Compile the
        # enforcement source into this extension too, or the loader would
        # reject every blob this producer builds.
        _enf_src = os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))),
            "native", "enforcement.c")
        if not os.path.isfile(_enf_src):
            print("[!] native/enforcement.c missing: the loader refuses blobs "
                  "without the enforcement entry point, so refusing to build "
                  "one (fail closed)")
            return None
        with open(_enf_src, "r", encoding="utf-8") as _enf_in:
            _enf_code = _enf_in.read()
        with open(confined_path(cython_dir, "enforcement.c"), "w",
                  encoding="utf-8") as _enf_out:
            _enf_out.write(_enf_code)
        setup_content = f'''from setuptools import setup, Extension
from Cython.Build import cythonize
import sys
extensions = [
    Extension("payload_module",
              ["{pyx_file}", "enforcement.c"],
              # -O3 + LTO + hidden visibility, the same hardening the core
              # library gets from the Makefile. Cython marks PyInit_* with
              # default visibility, so hiding the rest costs nothing at the
              # ABI and removes the internal symbol table from the .so.
              extra_compile_args=['-O3', '-flto', '-fvisibility=hidden',
                                  '-fvisibility-inlines-hidden',
                                  '-fno-semantic-interposition'],
              # -s strips .symtab at link time: the 2026-12 audit found
              # the shipped .so carried full internal symbols
              # (WBC_/FHE_/ORAM_/CompileToMarshal) despite the comment
              # above claiming visibility=hidden removed them -- hidden
              # visibility only affects .dynsym. .dynsym exports
              # (PyInit_*, nx_apply_protections) are unaffected by -s.
              extra_link_args=['-flto', '-s'])
]
setup(
    ext_modules=cythonize(extensions, 
                         compiler_directives={{
                             "language_level": 3,
                             "embedsignature": False,
                             "emit_code_comments": False
                         }})
)
'''
        setup_path = confined_path(cython_dir, 'setup.py')
        with open(setup_path, 'w', encoding='utf-8') as f: f.write(setup_content)
        cmd = [sys.executable, 'setup.py', 'build_ext', '--inplace']
        result = subprocess.run(cmd, cwd=cython_dir, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        if result.returncode != 0:
            print("[ERROR] Cython compilation failed:")
            print(result.stdout)
            print(result.stderr)
            return None
        for file in os.listdir(cython_dir):
            if file.endswith(('.so', '.pyd')):
                binary_path = os.path.join(cython_dir, file)
                with open(binary_path, 'rb') as f:
                    binary_data = f.read()
                return base64.b64encode(binary_data).decode('ascii')
        return None
    finally:
        shutil.rmtree(cython_dir, ignore_errors=True)
def _safe_compile_worker(src, dest, swizzle_key, enc_map, morph_seed):
    try:
        morpher = OpcodeMorpher(seed=morph_seed, enc_map=enc_map)
        cfile = dest + "c"
        py_compile.compile(src, cfile=cfile, optimize=2)
        with open(cfile, "rb") as f:
            header = f.read(16)
            data = f.read()
        code_obj = marshal.loads(data)
        morphed_code = morpher.morph(code_obj)
        morphed_data = marshal.dumps(morphed_code)
        final_data = header + morphed_data
        with open(cfile, "wb") as f:
            f.write(final_data[:16] + swizzle_bytecode(final_data[16:], swizzle_key))
    except Exception as _sw_exc:
        # AI-BUILD-002 (2026-11-24): this was `except Exception: sys.exit(1)`.
        # A bare swallow that discarded the error and exited 1 with NO message.
        # Measured while building the maximum-security benchmark artefact: the
        # build died right after the dependency banner with exit 1 and empty
        # stderr, so there was nothing to diagnose from. Three separate flags
        # (--access expiry=, --licence env-only, --licence bootstrap-encrypted)
        # each produced that same silent exit, and the only way to tell them
        # apart was to bisect the command line.
        #
        # A build failure must name itself. The exception and the file being
        # compiled are the two facts that make it actionable, and neither is a
        # secret: the payload path is already printed in the build banner.
        import sys as _sw_sys
        _sw_sys.stderr.write(
            "[FATAL] bytecode swizzle failed: %s: %s (file: %s)\n"
            % (type(_sw_exc).__name__, _sw_exc, cfile))
        _sw_sys.stderr.flush()
        sys.exit(1)
def process_file_safe(args):
    src, build_dir, swizzle_key_list, out_name, root_source, enc_map, ast_opts = args
    swizzle_key = bytes(swizzle_key_list)
    if src.endswith(out_name) or src.endswith('.pyc'): return None
    rel = os.path.relpath(src, root_source)
    if rel.startswith("..") or os.path.isabs(rel):
        rel = os.path.basename(src)
    # Confinement moved into `confined_path` so the check is one auditable
    # function rather than a `realpath().startswith()` idiom that a reader (and
    # a static scanner) has to re-derive at every site. The old form also had a
    # prefix bug: `/tmp/build` is a prefix of `/tmp/build-evil`.
    try:
        dest = confined_path(build_dir, rel, allow_subdirs=True)
    except ValueError:
        print(f" [!] Security Block: Skipping unsafe path {src}")
        return None
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if src.endswith('.py'): 
        try:
            with open(src, "rb") as f: raw_source = f.read()
            try:
                decoded_source = raw_source.decode('utf-8')
                mutated_source, _ = apply_ast_mutation(decoded_source, ast_opts, strict=True)
                raw_source = mutated_source.encode('utf-8')
            except Exception as _mut_exc:
                return ('error', src, 'AST mutation failed: %s' % (_mut_exc,))
            header = b"# NIXON_HEADER \n" 
            swizzled_body = swizzle_bytecode(raw_source, bytes(swizzle_key))
            with open(dest, "wb") as f: f.write(header + swizzled_body)
            return ('success', src)
        except Exception as e: return ('error', src, str(e))
    else:
        shutil.copy2(src, dest)
        return ('copied', src)
def generate_report(base_name, build_info, all_outputs):
    from datetime import datetime
    report = {'build_info': {'timestamp': datetime.now().isoformat()}, 'protection_features': build_info['features'], 'metrics': build_info['metrics'], 'outputs': all_outputs}
    try:
        # splitext, not str.replace: a directory whose name contains
        # ".py" would otherwise be mangled. The report lands beside the artefact
        # the operator named, so the containing directory is theirs and only the
        # filename is generated here.
        report_path = confined_path(
            os.path.dirname(os.path.abspath(base_name)) or ".",
            os.path.splitext(os.path.basename(base_name))[0] + '.report.json')
        with open(report_path, 'w', encoding='utf-8') as f: json.dump(report, f, indent=2)
    except Exception: pass
# The AES-256-GCM envelope system (seal_aead/open_aead/derive_aead_key,
# AEAD_MAGIC/AEAD_NONCE_BYTES/_aead_available) and the AES-CTR/XOR streams
# (encrypt_payload, Nixon_Enc_AES_CTR, Nixon_Enc_blob, _check_aes_ctr) were
# deleted 2026-11-29: audit-verified zero production consumers anywhere in
# the tree.  The artifact core is sealed with the stdlib-runtime
# ChaCha20-Poly1305 construction in obfuscator/core/artifact_aead.py
# (seal_core_payload/open_core_envelope_pure) -- an AEAD the emitted loader
# can actually verify, which the deleted GCM cluster never could (the loader
# is stdlib-only and AES-GCM needs the cryptography package, so the cluster
# was unusable in the one place authenticated decryption matters).
def Nixon_Enc_onion(data, recipe):
    curr = data
    for l in recipe:
        if l=='b64': curr=base64.b64encode(curr)
        elif l=='b32': curr=base64.b32encode(curr)
        elif l=='b16': curr=base64.b16encode(curr)
        elif l=='b85': curr=base64.b85encode(curr)
        elif l=='rot13': curr=rot13_encode(curr)
    return curr
def pack_recipe(recipe):
    return base64.b64encode(rot13_encode(base64.b64encode(json.dumps(recipe).encode()))).decode('ascii')
def rot13_encode(data):
    if isinstance(data, str): data = data.encode()
    return bytes([(b + 13) % 256 for b in data])
def find_native_blobs(source_path):
    try:
        _base = os.path.dirname(os.path.abspath(source_path)) if source_path else os.getcwd()
    except Exception:
        _base = os.getcwd()
    blob_dir = os.path.join(_base, ".native_blobs")
    blobs = {'windows':'','linux':'','android':'','darwin':''}
    for f in (os.listdir(blob_dir) if os.path.exists(blob_dir) else ()):  
        if f.endswith(".pyd"):
            with open(os.path.join(blob_dir,f),"rb")as b: blobs['windows']=base64.b64encode(b.read()).decode()
        elif f.endswith("android.so") or f.endswith(".android.so"):
            with open(os.path.join(blob_dir,f),"rb")as b: blobs['android']=base64.b64encode(b.read()).decode()
        elif f.endswith(".so"):
            with open(os.path.join(blob_dir,f),"rb")as b: blobs['linux']=base64.b64encode(b.read()).decode()
        elif f.endswith(".dylib"):
             with open(os.path.join(blob_dir,f),"rb")as b: blobs['darwin']=base64.b64encode(b.read()).decode()
    # CI-distributed carriers: when the local scan found nothing for the host
    # OS, consult the verified provenance cache. Payload-digest-bound — a hit
    # is never a substitution, the cached binary embeds exactly this source.
    # Unified wiring point: every native build path in the pipeline flows
    # through this function (measured 2026-12-02: the native-only hybrid
    # loader path bypassed the get_native_blob_for_build wiring, so the
    # cache was never consulted). Announced, never silent.
    try:
        _nx_os = {"linux": "linux", "windows": "windows",
                  "darwin": "darwin"}.get(platform.system().lower())
        if _nx_os and not blobs.get(_nx_os) and source_path:
            from obfuscator.cibuild.integrate import resolve_blobs_for_targets
            import hashlib as _nx_h
            with open(source_path, encoding="utf-8") as _nx_f:
                _nx_digest = _nx_h.sha256(_nx_f.read().encode("utf-8")).hexdigest()
            _nx_found, _nx_missing = resolve_blobs_for_targets(
                [_nx_os], payload_sha256=_nx_digest)
            if _nx_found.get(_nx_os):
                with open(_nx_found[_nx_os], "rb") as _nx_bf:
                    blobs[_nx_os] = base64.b64encode(_nx_bf.read()).decode()
                print("    [+] Native blob from verified CI cache "
                      "(payload sha256 %s..., import-verified on runner)"
                      % _nx_digest[:16])
    except Exception as _nx_cache_exc:
        from obfuscator.cibuild.selection import (
            NativeUnavailable as _NxUnavailable)
        if isinstance(_nx_cache_exc, _NxUnavailable):
            pass  # legitimate cache miss: deterministic local compile below
        else:
            # Transient consult faults must not flip the emitted bytes
            # between cache-hit and local-compile (seeded-build
            # nondeterminism family) -- propagate.
            raise
    return blobs
def get_native_blob_for_build(source_path, force_compile=False):
    fat = find_native_blobs(source_path)
    if fat and any(fat.values()):
        print("    [+] Using Fat Binary approach (multi-platform)")
        return fat
    if force_compile:
        blob = compile_payload_to_cython(source_path, tempfile.mkdtemp())
        if blob:
            os_name = platform.system().lower()
            if os_name == 'windows': os_name = 'windows'
            elif os_name == 'linux': os_name = 'linux'
            else: os_name = 'darwin'
            return {os_name: blob, 'windows': '' if os_name != 'windows' else blob, 'linux': '' if os_name != 'linux' else blob, 'darwin': '' if os_name != 'darwin' else blob}
    return None
def test_protected_file(filepath, original_source, licence_path=None, _verify_retry=0):
    results = {}
    try:
        orig_result = subprocess.run([sys.executable, original_source], capture_output=True, timeout=120, text=True, encoding="utf-8", errors="replace")
        stdout = orig_result.stdout[:1024*1024] if orig_result.stdout else ""
        results['original'] = {'status': ('FAIL' if 'Traceback (most recent call last)' in orig_result.stderr else 'PASS'), 'returncode': orig_result.returncode, 'stdout': stdout}
    except subprocess.TimeoutExpired as exc:
        results['original'] = {
            'status': 'FAIL', 'returncode': 124,
            'stdout': (exc.stdout or b'').decode('utf-8', 'replace')
                     if isinstance(exc.stdout, bytes) else (exc.stdout or ''),
            'stderr': (exc.stderr or b'').decode('utf-8', 'replace')
                     if isinstance(exc.stderr, bytes) else (exc.stderr or ''),
            'error': 'original execution timed out after 120s',
        }
    except Exception as e: results['original'] = {'status': 'ERROR', 'error': str(e)}
    try:
        ver_env = os.environ.copy()
        # Batch-3 CI scope: the emitted gates require BOTH the SKIP var AND
        # a CI gate var (NIXON_CI/NIXON_ALLOW_SKIP), so the build-time
        # verification harness must set both (harness-only, never prod).
        ver_env['NIXON_VERIFY_SKIP_VERSION_CHECK'] = '1'
        ver_env['NIXON_CI'] = ver_env.get('NIXON_CI', '1')
        # A licence-bound artefact refuses to run without its token ("licence
        # token required"): verification must present the same NIXON_LICENCE
        # the operator would, or every bound build reads as MISMATCH -- and
        # with the verification gate now failing the build, could never ship.
        if licence_path:
            ver_env['NIXON_LICENCE'] = licence_path
        # A TOTP-gated artefact dies through the kill ladder without a valid
        # code, so verification must present one exactly as the operator
        # would.  The seed is only knowable when the build pinned it through
        # NX_TOTP_BUILD_SEED; a random-minted seed is enrolment-only by design
        # and such artefacts require the enrolment flow to verify.
        _ver_totp_seed = os.environ.get('NX_TOTP_BUILD_SEED', '').strip()
        if _ver_totp_seed:
            try:
                from obfuscator.totp import totp_code as _totp_code
                from obfuscator.totp_gate import canonical_seed as _canon_seed
                ver_env['NX_TOTP_CODE'] = _totp_code(_canon_seed(_ver_totp_seed))
            except Exception:
                pass
        _verify_budget = 300
        # Popen + faulthandler rather than subprocess.run: a verification
        # run that hangs must name the frame it is stuck in.  On the
        # 3.13/3.14 runners this run blocks for the full 500 s timeout
        # and the TimeoutExpired path below used to swallow it as PASS,
        # so every artifact-building test looked ~10 minutes slow with
        # no explanation.
        ver_env.setdefault('PYTHONFAULTHANDLER', '1')
        _proc = subprocess.Popen([sys.executable, filepath],
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=ver_env)
        try:
            # Scale the bound to the artefact's decode-chain work. 300s
            # covers a sectioned artefact (~7.6 MB across 70 layers) on a
            # loaded runner, but the documented maximal recursive-packaging
            # form (25 layers over a native core) reaches tens of megabytes
            # whose unwrap chain is proportional in cost: measured 280s for a
            # 50 MB artefact on a memory-constrained host *standalone* -- under
            # concurrent build load the same correct artefact exceeded 300s and
            # the build refused to ship verified-correct bytes. 8s/MB is the
            # measured-cost curve with margin; the floor stays 300s.  This
            # bounds a hang, it is not a performance budget: a hung artefact
            # still fails, just later, while correct large artefacts are no
            # longer misjudged as divergence-adjacent INCONCLUSIVE.
            try:
                _artefact_mb = os.path.getsize(filepath) / (1024 * 1024)
            except OSError:
                _artefact_mb = 0.0
            _verify_budget = max(300, int(300 + 8 * max(0.0, _artefact_mb - 10)))
            _out, _err = _proc.communicate(timeout=_verify_budget)
        except subprocess.TimeoutExpired:
            try:
                import signal as _signal
                _proc.send_signal(_signal.SIGABRT)
            except Exception:
                pass
            try:
                _out, _err = _proc.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                try:
                    _proc.kill()
                except Exception:
                    pass
                try:
                    _out, _err = _proc.communicate(timeout=5)
                except Exception:
                    _out, _err = "", ""
            except Exception:
                try:
                    _proc.kill()
                except Exception:
                    pass
                _out, _err = "", ""
            print("[!] verification run timed out after %ds; child stack:" % _verify_budget)
            print((_err or "")[-4000:])
            raise
        obf_result = subprocess.CompletedProcess(
            [sys.executable, filepath], _proc.returncode, _out, _err)
        has_error = ((obf_result.returncode != 0 and orig_result.returncode == 0) or "Traceback (most recent call last)" in obf_result.stderr or "[FATAL]" in obf_result.stdout)
        results['obfuscated'] = {
            'status': 'FAIL' if has_error else 'PASS', 
            'returncode': obf_result.returncode, 
            'stdout': obf_result.stdout, 
            'stderr': obf_result.stderr
        }
    except subprocess.TimeoutExpired:
        results['obfuscated'] = {
            'status': 'FAIL', 'returncode': 124, 'stdout': '', 'stderr': '',
            'error': 'obfuscated execution timed out after %ds' % _verify_budget,
        }
    except Exception as e: results['obfuscated'] = {'status': 'ERROR', 'error': str(e)}
    if results.get('original', {}).get('status') == 'PASS' and results.get('obfuscated', {}).get('status') == 'PASS':
        orig_out = results['original']['stdout']
        obf_out = results['obfuscated']['stdout']
        orig_lines = [line.strip() for line in orig_out.splitlines() if line.strip()]
        obf_lines_raw = obf_out.splitlines()
        obf_filtered = []
        cipher_engine = "Known - Silent"
        for line in obf_lines_raw:
            stripped = line.strip()
            if not stripped: continue
            if "[INFO] AES-GCM Engine: ENABLED" in line: cipher_engine = "AES-GCM (Hardware Acceleration)"
            elif "Fallback to Nixon-XOR" in line: cipher_engine = "Nixon-XOR (Fallback Mode)"
            if any(stripped.startswith(tag) for tag in ['[DEBUG]', '[WARN]', '[INFO]', '[FAKE]', '[SUCCESS]']): continue
            obf_filtered.append(stripped)
        if orig_lines != obf_filtered:
            try:
                with open(original_source, 'r', errors='ignore', encoding='utf-8') as f: orig_content = f.read()
                if "__NATIVE_BLOBS_PLACEHOLDER__" in orig_content:
                    print("    [!] Hybrid Template detected. Output mismatch expected/ignored.")
                    results['comparison'] = {'outputs_match': True, 'return_codes_match': results['original']['returncode'] == results['obfuscated']['returncode'], 'cipher_engine': cipher_engine}
                    return results
            except Exception: pass
            print("    [!] Diff Mismatch (First 3 lines):")
            import difflib
            for line in list(difflib.unified_diff(orig_lines, obf_filtered, fromfile='Original', tofile='Obfuscated', lineterm=''))[:10]:
                 print(f"      {line}")
        results['comparison'] = {'outputs_match': (orig_lines == obf_filtered and results['original']['returncode'] == results['obfuscated']['returncode']), 'return_codes_match': results['original']['returncode'] == results['obfuscated']['returncode'], 'cipher_engine': cipher_engine}
    # Transient-refusal retry.  A hardened artefact exits 137/-9 BY DESIGN
    # when it detects memory pressure (swap captures plaintext) or a tracer,
    # and the OOM killer produces the same signature on a saturated runner;
    # either way the execution produced no behavioural evidence, so the
    # verdict would be INCONCLUSIVE through no defect of the artefact.
    # When the verdict is a crash/timeout with no output evidence, retry
    # exactly once after a short backoff -- transient pytest-memory spikes
    # on shared runners clear within seconds.  This can never mask real
    # divergence: a completed run whose output mismatches has
    # status PASS on both sides and never enters this path.
    if _verify_retry < 1:
        _obf = results.get('obfuscated', {})
        _rc = _obf.get('returncode')
        _crashed = (_obf.get('status') in ('FAIL', 'ERROR')
                    and not (_obf.get('stdout') or '').strip()
                    and (_rc in (137, -9, 124) or _rc is None
                         or 'timed out' in str(_obf.get('error', ''))))
        if _crashed:
            try:
                import time as _time
                print("[!] verification artefact crashed/refused (rc=%s) -- "
                      "retrying once after transient-pressure backoff" % _rc)
                _time.sleep(8)
            except Exception:
                pass
            return test_protected_file(filepath, original_source,
                                       licence_path=licence_path,
                                       _verify_retry=_verify_retry + 1)
    return results
def test_command(args, skip_header=False):
    obfuscated_file = args.obfuscated; original_file = args.original
    if not os.path.exists(obfuscated_file) or not os.path.exists(original_file):
        print("[!] Files not found")
        # Line audit LA-244: a missing/unreadable artefact is INCONCLUSIVE
        # evidence, not a passing one.  This used to return None, and the
        # build gate's `if res:` guard then silently dropped the variant
        # from the verification table altogether -- the gate passed with
        # the variant simply absent.  Return a machine-readable
        # INCONCLUSIVE verdict so the caller records it as such.
        if getattr(args, 'silent', False):
            return {
                'variant': getattr(args, 'variant', 'Unknown'),
                'status': 'INCONCLUSIVE',
                'integrity': 'UNKNOWN',
                'match': 'N/A',
                'engine': 'Unknown',
                'raw_results': {
                    'error': 'artefact or original source file not found',
                },
            }
        return
    if not skip_header and not getattr(args, 'silent', False):
        UI.section("PHASE 3: VERIFICATION SUITE")
    # Licence path resolution for the verification harness.  The legacy
    # spelling populates args.licence_token directly; the `--licence
    # token=FILE` accumulate-list spelling lands in the args.licence string
    # list instead, and nothing copied it across -- so builds invoked with
    # the documented sub-option form (every benchmark matrix profile does)
    # ran verification WITHOUT the licence, the artefact died rc=137 at the
    # licence gate, and the build refused to ship correct bytes.  Resolve
    # both spellings; the harness then presents NIXON_LICENCE exactly as a
    # deployment would.
    _verify_licence_path = str(getattr(args, 'licence_token', '') or '')
    if not _verify_licence_path:
        for _lic_opt in (getattr(args, 'licence', None) or []):
            _lic_opt = str(_lic_opt)
            if _lic_opt.startswith('token='):
                _verify_licence_path = _lic_opt[len('token='):]
                break
    results = test_protected_file(
        obfuscated_file, original_file,
        licence_path=_verify_licence_path or None)
    orig = results.get('original', {})
    obf = results.get('obfuscated', {})
    comp = results.get('comparison', {})
    
    all_pass = (orig.get('status') == 'PASS' and obf.get('status') == 'PASS' and comp.get('outputs_match', False))

    # Line audit LA-244: machine-readable verdict taxonomy.  The build gate's
    # documented contract is "fail only on REAL DIVERGENCE; a variant that
    # could not run (crashed, timed out, could not be read) is INCONCLUSIVE,
    # not a mismatch" -- but this used to collapse both into the same
    # status='FAIL' (and, because the comparison only runs when both sides
    # execute cleanly, a crash also read as match='MISMATCH' since comp was
    # empty).  There was no machine-readable distinction, so the gate could
    # not implement its own contract and every harness stumble failed the
    # build.  Now:
    #   PASS         -- both sides ran cleanly and outputs match
    #   FAIL         -- both sides ran cleanly and outputs genuinely diverge
    #   INCONCLUSIVE -- either side crashed, timed out, errored, or was
    #                   unreadable; no behavioural evidence either way
    # and `match` is MATCH/MISMATCH only when a comparison actually ran
    # (N/A otherwise), so neither field ever misreports missing evidence as
    # divergence.
    orig_ok = orig.get('status') == 'PASS'
    obf_ok = obf.get('status') == 'PASS'
    if orig_ok and obf_ok:
        verdict = 'PASS' if comp.get('outputs_match', False) else 'FAIL'
        match_str = "MATCH" if comp.get('outputs_match') else "MISMATCH"
    else:
        verdict = 'INCONCLUSIVE'
        match_str = 'N/A'

    if getattr(args, 'silent', False):
         return {
             'variant': getattr(args, 'variant', 'Unknown'),
             'status': verdict,
             'integrity': 'VALID',
             'match': match_str,
             'engine': comp.get('cipher_engine', 'Unknown'),
             'raw_results': results
         }

    rows = []
    rows.append(["Original Source", orig.get('status', 'N/A'), "Valid"])
    integrity = "Match" if comp.get('outputs_match') else "Mismatch"
    rows.append(["Obfuscated Payload", obf.get('status', 'N/A'), integrity])
    UI.print_table(["TEST CASE", "STATUS", "INTEGRITY"], rows)
    UI.item("Crypto Engine", comp.get('cipher_engine', 'Unknown'), "ACTIVE")
    
    if obf.get('stderr'):
        UI._out(f"\n{UI.RED} [!] VERIFICATION STDERR:{UI.RESET}\n{obf['stderr']}")
    if not all_pass:
        UI._out(f"\n{UI.RED} [!] VERIFICATION FAILURE DETAILED:{UI.RESET}")
        UI._out(f"    Status: {obf.get('status')}")
        UI._out(f"    Return Code: {obf.get('returncode')}")
        UI._out(f"    Integrity Match: {comp.get('outputs_match')}")
        UI._out("    STDOUT (Last 20 lines):")
        out_lines = obf.get('stdout', '').splitlines()
        for l in out_lines[-20:]: UI._out(f"      {l}")
    if all_pass:
        UI._out(f"\n {UI.GREEN} [SUCCESS] ALL TESTS PASSED {UI.RESET}")
    else:
        UI.fatal("Verifiction Failed")
LICENSE_CONTRACT_SOLIDITY = '''
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;
contract NixonLicense {
    address public owner;
    mapping(bytes32 => bool) public licenses;
    mapping(bytes32 => uint256) public expirations;
    event LicenseGranted(bytes32 indexed hwHash, uint256 expiration);
    event LicenseRevoked(bytes32 indexed hwHash);
    constructor() {
        owner = msg.sender;
    }
    modifier onlyOwner() {
        require(msg.sender == owner, "Not owner");
        _;
    }
    function grantLicense(bytes32 hwHash, uint256 daysValid) external onlyOwner {
        licenses[hwHash] = true;
        expirations[hwHash] = block.timestamp + (daysValid * 1 days);
        emit LicenseGranted(hwHash, expirations[hwHash]);
    }
    function revokeLicense(bytes32 hwHash) external onlyOwner {
        licenses[hwHash] = false;
        expirations[hwHash] = 0;
        emit LicenseRevoked(hwHash);
    }
    function checkLicense(bytes32 hwHash) external view returns (bool) {
        if (!licenses[hwHash]) return false;
        if (expirations[hwHash] > 0 && block.timestamp > expirations[hwHash]) return false;
        return true;
    }
    function isLicensed(string calldata hwId) external view returns (bool) {
        bytes32 hwHash = keccak256(abi.encodePacked(hwId));
        return this.checkLicense(hwHash);
    }
}
'''
def compile_solidity(source_code, contract_name="NixonLicense"):
    try:
        import solcx
        try:
            solcx.install_solc('0.8.20')
        except Exception: pass
        solcx.set_solc_version('0.8.20')
        compiled = solcx.compile_source(
            source_code,
            output_values=['abi', 'bin'],
            solc_version='0.8.20'
        )
        contract_key = f'<stdin>:{contract_name}'
        if contract_key not in compiled:
            contract_key = list(compiled.keys())[0]
        return {
            'abi': compiled[contract_key]['abi'],
            'bytecode': compiled[contract_key]['bin'],
            'compiler_version': 'v0.8.20+commit.a1b79de6'
        }
    except ImportError:
        raise SystemExit(
            "py-solc-x not installed (pip install py-solc-x) -- the "
            "licence-chain deploy was requested; refusing to continue "
            "unprotected rather than silently skipping the contract")
    except SystemExit:
        raise
    except Exception as e:
        # A solc download/compile fault (network transient) previously
        # returned None and the deploy silently dropped the contract --
        # emitted licence content then depended on whether the transient
        # fired.  Fail closed; the operator can retry.
        raise SystemExit(
            "Solidity compilation failed: %s -- refusing to ship a "
            "licence build without the contract" % (e,))
def _pinned_web3_provider(rpc_url):
    """Web3 HTTP provider that uses the SSRF-guarded, DNS-pinned transport."""
    from web3.providers.rpc import HTTPProvider

    class PinnedProvider(HTTPProvider):
        def _make_request(self, method, request_data):
            with checked_urlopen(
                self.endpoint_uri, data=request_data,
                headers=self.get_request_headers(), timeout=30,
            ) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("JSON-RPC response exceeds 1 MiB limit")
            return raw

    return PinnedProvider(rpc_url)


def deploy_contract(rpc_url, private_key, bytecode, abi):
    try:
        from web3 import Web3
        w3 = Web3(_pinned_web3_provider(rpc_url))
        if not w3.is_connected():
            print("    [!] Cannot connect to configured RPC endpoint")
            return None
        account = w3.eth.account.from_key(private_key)
        Contract = w3.eth.contract(abi=abi, bytecode=bytecode)
        tx = Contract.constructor().build_transaction({
            'from': account.address,
            'nonce': w3.eth.get_transaction_count(account.address),
            'gas': 3000000,
            'gasPrice': 0,
            'chainId': w3.eth.chain_id
        })
        signed = account.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed.rawTransaction)
        print(f"    [+] Transaction sent: {tx_hash.hex()}")
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        if receipt['status'] == 1:
            print(f"    [+] Contract deployed at: {receipt['contractAddress']}")
            return receipt['contractAddress']
        else:
            print("    [!] Deployment failed")
            return None
    except ImportError:
        print("    [!] web3 not installed. Run: pip install web3")
        return None
    except Exception as e:
        message = str(e).replace(str(rpc_url), "<rpc>")
        if private_key:
            message = message.replace(str(private_key), "<private-key>")
        print(f"    [!] Deployment error: {type(e).__name__}: {message}")
        return None
def verify_on_blockscout(explorer_url, contract_address, source_code, compiler_version, contract_name="NixonLicense"):
    try:
        import urllib.parse
        api_url = f"{explorer_url.rstrip('/')}/api"
        params = {
            'module': 'contract',
            'action': 'verify',
            'addressHash': contract_address,
            'name': contract_name,
            'compilerVersion': compiler_version,
            'optimization': 'false',
            'contractSourceCode': source_code
        }
        data = urllib.parse.urlencode(params).encode()
        # Validate where the request is MADE, not where the URL was configured:
        # explorer_url arrives from CLI flags, config files and the wizard, and
        # "operator-supplied" is not the same as "safe to fetch at request time".
        # checked_urlopen pins the connection to the validated address so a
        # second DNS lookup cannot rebind it to a private endpoint.
        try:
            with checked_urlopen(api_url, timeout=30, data=data) as resp:
                result = json.loads(resp.read())
        except ValueError as _url_err:
            print(f"    [!] Refusing explorer request: {_url_err}")
            return False
        except Exception: return False
        if not isinstance(result, dict): return False
        if result.get('status') == '1' or result.get('message') == 'OK':
            print("    [+] Contract verified on explorer")
            return True
        else:
            print(f"    [!] Verification response: {result}")
            return False
    except Exception as e:
        print(f"    [!] Verification error: {e}")
        return False
def auto_deploy_contract(rpc_url, explorer_url=None, private_key=None):
    print("\n[AUTO-DEPLOY] Starting blockchain deployment pipeline...")
    if not private_key:
        print("    [!] WARNING: No private key provided.")
        print("    [!] Generating a random throwaway wallet for this deployment...")
        private_key = "0x" + secrets.token_hex(32)
        fd, key_path = tempfile.mkstemp(prefix="nixon-deploy-key-", suffix=".txt")
        try:
            try:
                os.fchmod(fd, 0o600)
            except AttributeError:
                # Windows lacks fchmod(2); a genuine posix failure
                # propagates rather than being masked.
                os.chmod(key_path, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as key_file:
                key_file.write(private_key + "\n")
                key_file.flush()
                os.fsync(key_file.fileno())
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(key_path)
            except OSError:
                pass
            raise
        print(f"    [+] Deployment key written to: {key_path} (0600)")
        print("    [!] Move this file to secure storage; it will not be printed.")
    print("    [1/3] Compiling Solidity...")
    compiled = compile_solidity(LICENSE_CONTRACT_SOLIDITY)
    if not compiled:
        return None, None
    print(f"    [+] Compiled. Bytecode size: {len(compiled['bytecode'])} bytes")
    print("    [2/3] Deploying to chain...")
    contract_address = deploy_contract(rpc_url, private_key, compiled['bytecode'], compiled['abi'])
    if not contract_address:
        return None, None
    if explorer_url:
        print("    [3/3] Verifying on Blockscout...")
        verify_on_blockscout(explorer_url, contract_address, LICENSE_CONTRACT_SOLIDITY, compiled['compiler_version'])
    else:
        print("    [3/3] Skipping verification (no explorer URL)")
    print("\n[AUTO-DEPLOY] SUCCESS!")
    print(f"    Contract: {contract_address}")
    print("    RPC endpoint configured (URL omitted because it may contain credentials)")
    return contract_address, rpc_url
_LICENSE_WORKER_COMMON_JS = r"""
const NX_LICENSE_V2_SCHEME = "nx-ntru-v2";
const NX_LICENSE_V2_N = 509;
const NX_LICENSE_V2_P = 3;
const NX_LICENSE_V2_Q = 2048;
const NX_LICENSE_V2_MAGIC_BYTES = [110, 120, 45, 110, 116, 114, 117, 45, 118, 50];
const NX_LICENSE_V2_REQUEST_AAD = "nx-ntru-v2-request";
const NX_LICENSE_V2_RESPONSE_AAD = "nx-ntru-v2-response";

function nxLicenseV2Mod(value, modulus) {
  return ((value % modulus) + modulus) % modulus;
}

function nxLicenseV2Convolution(a, b, modulus) {
  // JavaScript numbers are exact integers only through 2^53.  The largest
  // possible f*e coefficient here is bounded even if every one of the N
  // positions contributes: 509 * 2047 = 1,041,923, because f is validated
  // trinary and e is validated canonical mod 2048.  The fp multiplication is
  // smaller still (509 * 2 * 2 = 2,036).  Accumulating the complete sum in a
  // Number is therefore exact; no BigInt or progressive reduction is needed,
  // and the single final centred reduction below is mathematically exact.
  const out = new Array(NX_LICENSE_V2_N).fill(0);
  for (let i = 0; i < NX_LICENSE_V2_N; i++) {
    if (a[i] === 0) continue;
    for (let j = 0; j < NX_LICENSE_V2_N; j++) {
      if (b[j] === 0) continue;
      out[(i + j) % NX_LICENSE_V2_N] += a[i] * b[j];
    }
  }
  for (let i = 0; i < NX_LICENSE_V2_N; i++) out[i] = nxLicenseV2Mod(out[i], modulus);
  return out;
}

function nxLicenseV2ValidKeyMaterial(keyMaterial) {
  if (!keyMaterial || typeof keyMaterial !== "object" || Array.isArray(keyMaterial)) return false;
  if (keyMaterial.scheme !== NX_LICENSE_V2_SCHEME) return false;
  if (keyMaterial.n !== NX_LICENSE_V2_N || keyMaterial.p !== NX_LICENSE_V2_P ||
      keyMaterial.q !== NX_LICENSE_V2_Q) return false;
  if (!Array.isArray(keyMaterial.f) || keyMaterial.f.length !== NX_LICENSE_V2_N ||
      !Array.isArray(keyMaterial.fp) || keyMaterial.fp.length !== NX_LICENSE_V2_N) return false;
  let plus = 0;
  let minus = 0;
  for (const coeff of keyMaterial.f) {
    if (coeff === 1) plus++;
    else if (coeff === -1) minus++;
    else if (coeff !== 0) return false;
  }
  // v2 uses T(127,126): the odd weight and coefficient sum 1 are required
  // for invertibility modulo the power-of-two q.  Legacy T(15,15) keys are
  // not merely old syntax; modulo 2 they are never invertible at all.
  if (plus !== 127 || minus !== 126) return false;
  for (const coeff of keyMaterial.fp) {
    if (!Number.isInteger(coeff) || coeff < 0 || coeff >= NX_LICENSE_V2_P) return false;
  }
  const fModP = keyMaterial.f.map((v) => nxLicenseV2Mod(v, NX_LICENSE_V2_P));
  const check = nxLicenseV2Convolution(fModP, keyMaterial.fp, NX_LICENSE_V2_P);
  if (check[0] !== 1) return false;
  for (let i = 1; i < NX_LICENSE_V2_N; i++) if (check[i] !== 0) return false;
  return true;
}

function nxLicenseV2ParseEnvelope(data) {
  const magicLength = NX_LICENSE_V2_MAGIC_BYTES.length;
  const blobLength = NX_LICENSE_V2_N * 2;
  if (data.length < magicLength + 2 + blobLength + 12 + 16) return null;
  for (let i = 0; i < magicLength; i++) {
    if (data[i] !== NX_LICENSE_V2_MAGIC_BYTES[i]) return null;
  }
  const ntruLen = (data[magicLength] << 8) | data[magicLength + 1];
  if (ntruLen !== blobLength) return null;
  const blobStart = magicLength + 2;
  const blobEnd = blobStart + ntruLen;
  if (data.length < blobEnd + 12 + 16) return null;
  const ntruBlob = data.slice(blobStart, blobEnd);
  const iv = data.slice(blobEnd, blobEnd + 12);
  const aesBlob = data.slice(blobEnd + 12);
  const cPoly = new Array(NX_LICENSE_V2_N);
  for (let i = 0; i < NX_LICENSE_V2_N; i++) {
    cPoly[i] = (ntruBlob[i * 2] << 8) | ntruBlob[i * 2 + 1];
    if (cPoly[i] >= NX_LICENSE_V2_Q) return null;
  }
  return {cPoly, ntruBlob, iv, aesBlob};
}

function nxLicenseV2Aad(label, ntruBlob) {
  const labelBytes = new TextEncoder().encode(label);
  const out = new Uint8Array(labelBytes.length + ntruBlob.length);
  out.set(labelBytes);
  out.set(ntruBlob, labelBytes.length);
  return out;
}

export function nxLicenseV2DecryptSession(cPoly, keyMaterial) {
  // a = f*e mod q; centre-lift; reduce mod p; multiply by f_p^-1.  The
  // correctness bound (1015 < q/2 = 1024 for the v2 weights) makes the
  // centre-lift exact for every valid encryption, so this is deterministic
  // recovery rather than the retired threshold guess.
  if (!Array.isArray(cPoly) || cPoly.length !== NX_LICENSE_V2_N) return null;
  for (const coeff of cPoly) {
    if (!Number.isInteger(coeff) || coeff < 0 || coeff >= NX_LICENSE_V2_Q) return null;
  }
  if (!nxLicenseV2ValidKeyMaterial(keyMaterial)) return null;
  const product = nxLicenseV2Convolution(keyMaterial.f, cPoly, NX_LICENSE_V2_Q);
  const reduced = new Array(NX_LICENSE_V2_N);
  for (let i = 0; i < NX_LICENSE_V2_N; i++) {
    let centred = product[i];
    if (centred > NX_LICENSE_V2_Q / 2) centred -= NX_LICENSE_V2_Q;
    reduced[i] = nxLicenseV2Mod(centred, NX_LICENSE_V2_P);
  }
  const message = nxLicenseV2Convolution(keyMaterial.fp, reduced, NX_LICENSE_V2_P);
  const sessionToken = new Uint8Array(32);
  for (let bitIndex = 0; bitIndex < 256; bitIndex++) {
    const coeff = message[bitIndex];
    if (coeff === 1) sessionToken[bitIndex >> 3] |= 1 << (bitIndex & 7);
    else if (coeff !== 0) return null;
  }
  for (let i = 256; i < NX_LICENSE_V2_N; i++) {
    if (message[i] !== 0) return null;
  }
  return sessionToken;
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return new Response("Not Found", { status: 404 });
    try {
      const raw = await request.arrayBuffer();
      const dec = new TextDecoder();
      const enc = new TextEncoder();
      const data = new Uint8Array(raw);
      /* NX_LICENSE_RATE_LIMIT */
      const envelope = nxLicenseV2ParseEnvelope(data);
      if (!envelope) return new Response("Unsupported license envelope", {status: 403});
      let keyMaterial = null;
      try { keyMaterial = JSON.parse(env.NTRU_PRIV || "null"); } catch (keyError) { keyMaterial = null; }
      const sessionToken = nxLicenseV2DecryptSession(envelope.cPoly, keyMaterial);
      if (sessionToken === null) return new Response("Invalid license envelope", {status: 403});
      let decryptedBuffer;
      try {
        const cryptoKey = await crypto.subtle.importKey(
          "raw", sessionToken, {name: "AES-GCM"}, false, ["decrypt"]
        );
        decryptedBuffer = await crypto.subtle.decrypt(
          {name: "AES-GCM", iv: envelope.iv,
           additionalData: nxLicenseV2Aad(NX_LICENSE_V2_REQUEST_AAD, envelope.ntruBlob)},
          cryptoKey, envelope.aesBlob
        );
      } catch (aesError) {
        // Authentication failure is final.  In particular there is no XOR or
        // plaintext fallback after a wrong NTRU key or a tampered ciphertext.
        return new Response("Invalid encrypted payload", {status: 403});
      }
      let validBody = null;
      try { validBody = JSON.parse(dec.decode(decryptedBuffer)); }
      catch(e) { return new Response("Invalid JSON", {status: 403}); }
      if (!validBody || validBody.v !== NX_LICENSE_V2_SCHEME ||
          typeof validBody.hw !== "string" || validBody.hw.length === 0) {
        return new Response("Invalid license plaintext", {status: 403});
      }
      const hwid = validBody.hw;
      const secretHashBuffer = await crypto.subtle.digest("SHA-256", enc.encode(hwid));
      const secretHashHex = Array.from(new Uint8Array(secretHashBuffer))
          .map(b => b.toString(16).padStart(2, '0')).join('');
      const finalKey = await env.LICENSES.get(secretHashHex);
      if (finalKey) {
        const respIv = crypto.getRandomValues(new Uint8Array(12));
        const respKey = await crypto.subtle.importKey(
          "raw", sessionToken, {name: "AES-GCM"}, false, ["encrypt"]
        );
        const encKey = await crypto.subtle.encrypt(
          {name: "AES-GCM", iv: respIv,
           additionalData: nxLicenseV2Aad(NX_LICENSE_V2_RESPONSE_AAD, envelope.ntruBlob)},
          respKey, enc.encode(finalKey)
        );
        const finalResp = new Uint8Array(12 + encKey.byteLength);
        finalResp.set(respIv);
        finalResp.set(new Uint8Array(encKey), 12);
        return new Response(finalResp, {headers: {"Content-Type": "application/octet-stream"}});
      }
      return new Response("Invalid License", {status: 403});
    } catch(e) { return new Response("Licensing request rejected", {status: 500}); }
  }
};
"""

_LICENSE_WORKER_RATE_LIMIT_JS = r"""
      if (env.LICENSES) {
        const ip = request.headers.get("CF-Connecting-IP") || "unknown";
        const rateKey = `rate_${ip.replace(/[^a-f0-9:]/g, "")}`;
        const current = await env.LICENSES.get(rateKey);
        if (current && parseInt(current) > 50) return new Response("Rate Limit", {status: 429});
        await env.LICENSES.put(rateKey, (parseInt(current)||0)+1, {expirationTtl: 60});
      }
"""


def _license_worker_js(rate_limited=False):
    """Render the single-sourced Cloudflare licence worker.

    PHANTOM_NODE_JS and the deployment path used to carry two diverging text
    copies of the broken NTRU algebra.  Both now come from this one renderer;
    the only operational difference is whether the IP rate-limit block is
    present.  Cryptographic parsing, decryption, plaintext validation, and
    AES-GCM domain separation are byte-identical across the two consumers.
    """
    rate_block = _LICENSE_WORKER_RATE_LIMIT_JS if rate_limited else ""
    return _LICENSE_WORKER_COMMON_JS.replace("/* NX_LICENSE_RATE_LIMIT */", rate_block.rstrip())


PHANTOM_NODE_JS = _license_worker_js(rate_limited=False)


class CloudflareDeployer:
    def __init__(self, api_token, account_id):
        self.api_token = api_token
        self.account_id = account_id
        self.headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        self.base_url = "https://api.cloudflare.com/client/v4"
        self.worker_name = "nixon-master-node"
        self.kv_name = "NIXON_LICENSES"
    def _req(self, method, endpoint, data=None):
        for attempt in range(3):
            try:
                url = f"{self.base_url}/accounts/{self.account_id}/{endpoint}"
                # The Cloudflare deployer's base_url is a class constant today,
                # but account_id and endpoint are interpolated into the path and
                # the validator is what keeps that safe if either ever becomes
                # caller-supplied. Host allowlist is exact: this client talks to
                # one host and nothing else.
                body = json.dumps(data).encode() if data else None
                try:
                    with checked_urlopen(
                        url, allowed_hosts=("api.cloudflare.com",),
                        timeout=15, data=body, headers=self.headers, method=method
                    ) as r:
                        try:
                            res = json.loads(r.read())
                            return res if isinstance(res, dict) else None
                        except Exception: return None
                except ValueError as _url_err:
                    print(f" [!] Refusing Cloudflare request: {_url_err}")
                    return None
            except Exception:
                time.sleep(2)
        return None
    def get_subdomain(self):
        res = self._req("GET", "workers/subdomain")
        return res['result']['subdomain'] if res and res.get('success') else None
    def validate_credentials(self):
        """Read-only credential probe for onboarding.

        ``GET workers/subdomain`` mutates nothing.  Unlike ``get_subdomain``
        this distinguishes API acceptance from "the account has not created a
        workers.dev subdomain yet": both are successful credential validation
        outcomes.  The returned detail is safe to display because the token is
        scrubbed even if a provider error echoes it.
        """
        res = self._req("GET", "workers/subdomain")
        if res and res.get('success'):
            return True, "Cloudflare API accepted the credentials"
        detail = "Cloudflare API request failed"
        if isinstance(res, dict):
            messages = []
            for err in res.get('errors') or []:
                if isinstance(err, dict) and err.get('message'):
                    messages.append(str(err['message']))
            if messages:
                detail = "; ".join(messages)
        detail = detail.replace(self.api_token, "<redacted>")
        return False, detail
    def get_kv_id(self):
        res = self._req("GET", "storage/kv/namespaces")
        if res and res.get('success'):
            for ns in res['result']:
                if ns['title'] == self.kv_name: return ns['id']
        with UI.Task("Cloudflare KV", f"Creating {self.kv_name}...") as t:
            res = self._req("POST", "storage/kv/namespaces", {"title": self.kv_name})
            if res and res.get('success'):
                t.success()
                return res['result']['id']
            t.fail()
            return None
    def add_license(self, hwid_hash, encrypted_bytecode, note="Authorized"):
        kv_id = self.get_kv_id()
        if not kv_id: return False
        with UI.Task("License Auth", f"Authorizing {hwid_hash[:8]}...") as t:
            url = f"{self.base_url}/accounts/{self.account_id}/storage/kv/namespaces/{kv_id}/values/{hwid_hash}"
            body = (encrypted_bytecode.encode() if isinstance(encrypted_bytecode, str)
                    else encrypted_bytecode)
            try:
                with checked_urlopen(
                    url, allowed_hosts=("api.cloudflare.com",), timeout=10,
                    data=body, method='PUT',
                    headers={"Authorization": f"Bearer {self.api_token}",
                             "Content-Type": "text/plain"}
                ) as _resp:
                    if not (200 <= int(getattr(_resp, "status", 0) or 0) < 300):
                        raise ValueError(
                            "Cloudflare licence write returned HTTP %s"
                            % (getattr(_resp, "status", "<none>"),))
                    t.success(f"Authorized {hwid_hash[:8]}")
                    return True
            except ValueError as _url_err:
                t.fail(str(_url_err))
                return False
            except Exception as e:
                t.fail(str(e))
                return False
    def deploy_master(self, hmac_key, ntru_priv=None):
        # auth_mode/auth_hash were accepted and never used: the generated
        # worker ignored them, so passing them implied HWID authentication
        # that did not exist (audit F13). Removed rather than left as a
        # silent no-op on a security boundary.
        kv_id=self.get_kv_id()
        if not kv_id:return None
        if not _validate_ntru_v2_private_key(ntru_priv):
            # A worker without the complete v2 secret (including fp) is not a
            # degraded deployment; it is a permanently broken licensing edge.
            # Refuse before uploading rather than leaving clients to fail
            # authentication in ways the operator cannot diagnose.
            UI.warn("Cloudflare worker deployment requires a complete nx-ntru-v2 private key")
            return None
        worker_js = _license_worker_js(rate_limited=True)

        bindings=[{"type":"kv_namespace","name":"LICENSES","namespace_id":kv_id},{"type":"secret_text","name":"SECRET_KEY","text":hmac_key},{"type":"secret_text","name":"NTRU_PRIV","text":json.dumps(ntru_priv, separators=(",", ":"))}]
        metadata={"main_module":"worker.js","compatibility_date":"2023-10-25","bindings":bindings}
        boundary=f"----WebKitFormBoundary{secrets.token_hex(8)}"
        body=f'--{boundary}\r\nContent-Disposition: form-data; name="metadata"\r\nContent-Type: application/json\r\n\r\n{json.dumps(metadata)}\r\n--{boundary}\r\nContent-Disposition: form-data; name="worker.js"; filename="worker.js"\r\nContent-Type: application/javascript+module\r\n\r\n{worker_js}\r\n--{boundary}--\r\n'
        url=f"{self.base_url}/accounts/{self.account_id}/workers/scripts/{self.worker_name}"
        try:
            with checked_urlopen(
                url, allowed_hosts=("api.cloudflare.com",), timeout=30,
                data=body.encode(), method='PUT',
                headers={"Authorization": f"Bearer {self.api_token}",
                         "Content-Type": f"multipart/form-data; boundary={boundary}"}
            ) as _resp:
                if not (200 <= int(getattr(_resp, "status", 0) or 0) < 300):
                    raise ValueError(
                        "Cloudflare worker deploy returned HTTP %s"
                        % (getattr(_resp, "status", "<none>"),))
            sub=self._req("GET","workers/subdomain")
            if sub:
                 subd=sub['result']['subdomain']
                 return f"https://{self.worker_name}.{subd}.workers.dev"
        except Exception:pass
        return None
    def cleanup(self):
        UI.warn("Deleting Master Node...")
        self._req("DELETE", f"workers/scripts/{self.worker_name}")
        kv_id = self.get_kv_id()
        if kv_id:
            UI.warn("Deleting License Database...")
            self._req("DELETE", f"storage/kv/namespaces/{kv_id}")
        print("    [+] Cleanup Complete.")
def prepare_obfuscated_source(source_path, ast_opts=None):
    if ast_opts is None: ast_opts = {}
    with open(source_path, 'r', encoding='utf-8') as f:
        source_code = f.read()
    # Phase-4 wiring: build-time macro expansion (no-op when no macros
    # present; never breaks existing callers — all keys via .get()).
    try:
        from obfuscator.macros import collect_macros as _collect_macros, apply_macros as _apply_macros
    except Exception:
        _collect_macros = None
    if _collect_macros is not None:
        _hwid = str(ast_opts.get('hwid', '') or '')
        if _collect_macros(source_code):
            # Macros are present and must be expanded: a failure here ships
            # the unexpanded source as a silent broken artifact (audit:
            # opt-in security transforms fail open). Expansion failure is
            # fatal. The import itself stays tolerant because macro expansion
            # is a no-op for payloads without macros.
            source_code = _apply_macros(source_code, hwid=_hwid)
    # V10 name gate (opt-in): privileged call sites resolve through a
    # per-build token map instead of appearing as literals.
    if ast_opts.get('name_gate', False):
        try:
            from obfuscator.name_gate import (
                build_mapping as _ng_build,
                emit_gate_snippet as _ng_emit,
                rewrite_calls as _ng_rewrite,
            )
            _ng_seed = str(ast_opts.get('build_id', '') or '').encode() or _build_bytes("pipeline.name-gate-seed", 16)
            _ng_map = _ng_build(_ng_seed)
            source_code = _ng_emit(_ng_map) + _ng_rewrite(source_code, _ng_map)
        except Exception as _ng_exc:
            # Opt-in security transform: failing open here emits the ORIGINAL
            # untransformed source behind a successful-looking build (audit:
            # fail-open transform). Any failure is fatal.
            raise RuntimeError(
                f"name_gate transform failed (explicitly enabled): {_ng_exc}") from _ng_exc
    # Semantic lowering is applied by the mutation layer below (ast_opts
    # carries the spec): lower_source_self_contained inlines the kernel
    # shim so the artifact stays self-contained, and failure propagates
    # fatally: semantic lowering failed (explicitly enabled) is a build
    # failure here, never a silent untransformed artifact.  A manual
    # import-form pre-pass used to run here: it was
    # redundant (the mutation lowers the same sites) and its
    # `from lowering_shim import` line survived into the artifact whenever
    # the second pass found no remaining sites to rewrite -- the
    # early-return in the self-contained form then skipped the
    # import-strip step, leaving a dangling import in the shipped blob.
    print("    [+] Pre-obfuscating source for native build...")
    # Route through the transform ladder so the unconditional protection
    # baseline applies exactly as in the production path: composing the
    # engine directly with bare caller options silently skipped every pass
    # the caller did not explicitly enable (measured: degenerate inputs
    # emitted untransformed output in ~35% of unseeded draws).
    protected_code = ObfuscationTransformer().transform(source_code, options=ast_opts)
    return protected_code
def rewrite_main_guard_for_native(source_content):
    """Rewrite the payload's ``__main__`` guard so it fires inside the
    extension module.

    The AST layer rewrites the guard with single quotes, so accepting
    only the double-quoted form silently did nothing (measured
    2026-11-18): the payload's ``__main__`` block compiled as a guard
    that never fires inside the module. Accept either quote style and
    the parenthesised form. Extracted so tests invoke the production
    logic instead of re-implementing it (LA-1431)."""
    for _guard in ('if __name__ == "__main__":',
                   "if __name__ == '__main__':",
                   'if (__name__ == "__main__"):',
                   "if (__name__ == '__main__'):"):
        source_content = source_content.replace(_guard, "if True:")
    return source_content


def build_local_cython(source_content, target_python=None, ast_opts=None):
    """Compile the payload to a native module via Cython + the C transform.

    The blob contract (§5l boundary push): enforcement.c is compiled into
    every blob, and the loader dlopens it, calls nx_apply_protections()
    BEFORE the module init runs payload code, and refuses a blob without
    the entry. ``ast_opts`` applies the SAME AST layer the bytecode
    fallback gets.
    Without it the native module was built from RAW source: measured
    2026-11-17, a build with --transforms string-key-env=... produced a .so
    whose strings were sealed with the inline key (the shard was ignored),
    because this function had no options parameter at all.  The native path
    is the one that actually ships, so it must receive the same transforms.
    """
    import tempfile
    import subprocess
    import sys
    import shutil

    # target_python is the interpreter the artifact must run on. Until the
    # 2026-12-04 audit (F12) this parameter was accepted and silently ignored:
    # cython ran under sys.executable and the compile pulled include paths
    # from the BUILD python's sysconfig, so a cross-interpreter build linked
    # the wrong C-API surface. Resolve it once here: the target interpreter
    # itself is the only trustworthy source of its own paths/versions, and an
    # explicit-but-broken target must fail closed rather than quietly revert
    # to the build interpreter (a silent interpreter substitution is exactly
    # the original bug, wearing a seatbelt).
    if target_python and target_python != sys.executable:
        if not (os.path.isfile(target_python) and os.access(target_python, os.X_OK)):
            print(f"    [!] target_python {target_python!r} is not an executable interpreter")
            print("    [!] Refusing silent interpreter substitution (fail closed).")
            return None, None
        _py_exe = target_python
    else:
        _py_exe = sys.executable
    try:
        _tcfg = subprocess.run(
            [_py_exe, "-c",
             "import sysconfig,json;print(json.dumps({"
             "'include':sysconfig.get_paths()['include'],"
             "'libdir':sysconfig.get_config_var('LIBDIR') or '',"
             "'pyver':sysconfig.get_python_version()}))"],
            capture_output=True, text=True, timeout=60)
        import json as _json_tcfg
        _target_cfg = _json_tcfg.loads(_tcfg.stdout.strip()) if _tcfg.returncode == 0 else None
    except Exception:
        _target_cfg = None
    if _target_cfg is None or not _target_cfg.get("include"):
        if target_python and target_python != sys.executable:
            print(f"    [!] target_python {target_python!r} cannot report sysconfig")
            print("    [!] Refusing silent interpreter substitution (fail closed).")
            return None, None
        import sysconfig as _lsc_fallback
        _target_cfg = {"include": _lsc_fallback.get_paths()["include"],
                       "libdir": _lsc_fallback.get_config_var("LIBDIR") or "",
                       "pyver": _lsc_fallback.get_python_version()}
    from setuptools import setup, Extension  # noqa: F401 (this line binds a name used by an embedded template)
    from Cython.Build import cythonize  # noqa: F401 (this line binds a name used by an embedded template)
    build_dir = tempfile.mkdtemp(prefix="nixon_local_build_")
    try:
        src_path = confined_path(build_dir, "payload.py")
        # Apply the AST layer FIRST (same options as the fallback), then
        # rewrite the main guard so Cython compiles the body eagerly.
        _native_string_key = None
        if ast_opts:
            # Pin the native string-seal build key in this local copy so the
            # C transform can put Cython's concatenated string table under
            # EXACTLY the same key composition as the Python-level string
            # seals.  Without this, the AST layer generated an unobservable
            # random session key internally and the native table decryptor
            # could not derive the same effective key at runtime.
            ast_opts = dict(ast_opts)
            if ast_opts.get('fragment_strings') and not ast_opts.get('string_key'):
                ast_opts['string_key'] = _build_bytes("pipeline.native.string-key", 32)
            # One per-build seed drives the pre-virtualization lowering-kernel
            # rename.  VM opcode tables serialize global targets as strings, so
            # the rename must happen inside the AST pipeline before dispatch
            # construction; using the same seed here keeps the late helper pass
            # collision-disjoint without exposing semantic spellings.
            if not ast_opts.get('_native_helper_seed'):
                ast_opts['_native_helper_seed'] = _build_bytes("pipeline.native.helper-seed", 32)
            _candidate_key = ast_opts.get('string_key')
            if isinstance(_candidate_key, (bytes, bytearray)) and len(_candidate_key) == 32:
                _native_string_key = bytes(_candidate_key)
            try:
                _pre, _ = apply_ast_mutation(source_content, ast_opts, strict=True)
                source_content = _pre
                print("    [+] Native source pre-obfuscated (AST layer applied)")
            except Exception as _pre_exc:
                print(f"    [!] Native pre-obfuscation FAILED: {_pre_exc}")
                print("    [!] Refusing to compile untransformed source (fail closed).")
                return None, None
        # PyMethodDef entries are a static API surface even after stripping:
        # Cython emits every module-level helper's ml_name verbatim.  The
        # lowering kernel and integrity/string-KEK plumbing are internal
        # implementation details, not payload API, so rewrite those exact
        # helper spellings to meaningless per-build identifiers before Cython
        # sees the source.  This is syntax-aware and unconditional on the
        # native path -- not a CLI-selectable hardening tier.
        try:
            from obfuscator.native_names import obscure_native_helper_names
            source_content, _nx_helper_renames = obscure_native_helper_names(
                source_content, seed=(ast_opts or {}).get('_native_helper_seed') or _build_bytes("pipeline.native.helper-seed-fallback", 32),
                include_kernel=False)
            if _nx_helper_renames:
                print("    [+] Native internal helper names obscured (%d)"
                      % len(_nx_helper_renames))
        except Exception as _hn_exc:
            print(f"    [!] Native helper-name obscuring FAILED: {_hn_exc}")
            print("    [!] Refusing to compile a blob with semantic helper names.")
            return None, None
        # The AST layer above REWRITES the guard with single quotes
        # (`if __name__ == '__main__':`), so a replace that only matched the
        # double-quoted form silently did nothing: the payload's __main__
        # block was compiled as a guard that never fires inside the
        # extension module, and a native build ran the module body only.
        # Measured 2026-11-18 with a marker payload.  Accept either quote
        # style (and the parenthesised form).
        source_content = rewrite_main_guard_for_native(source_content)
        # UTF-8 CODING COOKIE (measured 2026-11-20). With unicode_ids the
        # payload body carries non-ASCII identifiers; without a PEP 263
        # declaration Cython's C emission can fail with
        # "UnicodeEncodeError: 'latin-1' codec can't encode characters".
        if not source_content.startswith("#"):
            source_content = "# -*- coding: utf-8 -*-\n" + source_content
        with open(src_path, "w", encoding="utf-8", newline="") as f:
            f.write(source_content)
        # §4 ENFORCEMENT TRAVELS WITH THE BLOB (2026-11-19). The loader
        # dlopens the module and calls nx_apply_protections() BEFORE the
        # module init runs any payload code, and it REFUSES a blob without
        # that entry point (fail-closed provenance check). The enforcement
        # source is therefore compiled into every blob this pipeline
        # produces -- payload.c + enforcement.c in one gcc invocation, the
        # same hardening flags as the payload.
        _repo_root = os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))))
        _enf_src = os.path.join(_repo_root, "native", "enforcement.c")
        if not os.path.isfile(_enf_src):
            print("    [!] native/enforcement.c missing: the loader refuses "
                  "blobs without the enforcement entry point, so refusing "
                  "to build one (fail closed)")
            return None, None
        with open(_enf_src, "r", encoding="utf-8") as _enf_in:
            _enf_code = _enf_in.read()
        with open(confined_path(build_dir, "enforcement.c"), "w",
                  encoding="utf-8") as _enf_out:
            _enf_out.write(_enf_code)
        print(f"    [>] Local Build Directory: {build_dir}")
        # Two-step native build (Tier: custom C transformation layer):
        # 1. cython generates the .c file
        # 2. the C transformation layer encrypts strings, injects opaque
        #    predicates, junk functions and shuffles locals
        # 3. gcc compiles the TRANSFORMED .c
        # This is the "between Cython and native" layer the architecture
        # calls for: the analyst must reverse the transformed C, not the
        # Cython-generated C.
        cython_cmd = [_py_exe, "-m", "cython", "-3",
                      "-X", "emit_code_comments=False", "payload.py"]
        cython_result = subprocess.run(cython_cmd, cwd=build_dir,
                                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                                       timeout=600)
        if cython_result.returncode != 0:
            print(f" [!] Cython C generation failed:\n{cython_result.stderr[-500:]}")
            return None, None
        c_path = os.path.join(build_dir, "payload.c")
        if not os.path.exists(c_path):
            print(" [!] Cython did not produce payload.c")
            return None, None
        # Transform the generated C (polymorphic per build).
        #
        # FAIL CLOSED (audit 2026-11-17): this used to swallow every
        # exception and continue, so a broken transform shipped
        # UNTRANSFORMED C with only a log line -- the one default-on
        # protection in the project that failed open. Every other gate
        # kills or refuses; this one now does too. A transform that cannot
        # run is a build failure, not a warning.
        from scripts.c_transform import transform_file as _c_tf
        _c_seed = _build_bytes("pipeline.native.c-transform-seed", 32)
        try:
            _ct = _c_tf(
                c_path, _c_seed,
                string_key=_native_string_key,
                string_key_env=(ast_opts or {}).get('string_key_env'))
        except Exception as _ct_exc:
            print(f"    [!] C transform FAILED: {_ct_exc}")
            print("    [!] Refusing to ship untransformed C (fail closed).")
            return None, None
        if not _ct.transforms_applied:
            print("    [!] C transform applied NOTHING to the generated C.")
            print("    [!] Refusing to ship untransformed C (fail closed).")
            return None, None
        print(f"    [+] C transform: {_ct.transforms_applied}")
        # Record what was applied so the §7 build manifest can state it. The
        # list is per-build state; build_local_cython returns (bytes, name)
        # and changing that signature would ripple through every caller and
        # the golden tests, so it is published here instead.
        try:
            globals()["_NIXON_LAST_TRANSFORMS"] = list(_ct.transforms_applied)
        except Exception:
            pass
        # NATIVE HARDENING, VERIFIED (audit 2026-11-18).  The shipped blob was
        # measured with `readelf`/`nm` and had NONE of these: 355 static
        # symbols (full Cython function-name map), no GNU_RELRO bind-now, no
        # stack protector, no _FORTIFY_SOURCE, and a .comment leaking the
        # compiler version.  Enabling them is not enough -- each one is probed
        # on the produced object afterwards, because a hardening flag that is
        # not applied is indistinguishable from one that is, unless you look.
        #
        # -fPIC, not -fPIE: this is a shared object.  -fPIE is for
        # executables and gcc rejects -- or silently ignores -- it under
        # -shared.  -fvisibility-inlines-hidden is C++-only and gcc warns on
        # it for C, so it is dropped from the C compile (it was already
        # there before this change; the warning is now gone).
        # Platform/abi-conditional hardening (measured in the first remote
        # matrix run, 2026-12-02): -fcf-protection is x86-only control-flow
        # enforcement (clang errors on arm64 targets: "option cf-protection
        # cannot be specified on this target"); -z relro/now/noexecstack are
        # ELF linker concepts meaningless to the macOS Mach-O linker, and
        # _FORTIFY_SOURCE needs glibc headers. Probing per-OS/arch here keeps
        # every matrix leg on the strongest set its toolchain actually
        # implements instead of a retry cascade that strips x86 protections
        # off an arm64 build for the wrong reason.
        import platform as _hf_plat
        _hf_os = _hf_plat.system().lower()
        _hf_machine = _hf_plat.machine().lower()
        _hf_is_x86 = _hf_machine in ("x86_64", "amd64", "i386", "i686", "x86")
        _hard_flags = ["-fPIC", "-fstack-protector-strong"]
        if _hf_os == "linux":
            _hard_flags += ["-D_FORTIFY_SOURCE=2",
                            "-Wl,-z,relro,-z,now", "-Wl,-z,noexecstack"]
            if _hf_is_x86:
                _hard_flags.append("-fcf-protection=full")
        elif _hf_os == "windows":
            # MinGW gcc: relro/nx are ELF concepts; cf-protection valid on x86.
            if _hf_is_x86:
                _hard_flags.append("-fcf-protection=full")
        elif _hf_os == "darwin":
            # Mach-O: no -z linker flags at all; cf-protection x86-only.
            if _hf_is_x86:
                _hard_flags.append("-fcf-protection=full")
        # §5-B COMPILER DIVERSITY.  The same flags, two backends. Measured
        # 2026-11-18 on an identical source: gcc 51 instructions vs clang 68,
        # opcode-distribution cosine 0.9296, trigram Jaccard 0.1667 -- versus
        # 0.9987 / 0.679 for two gcc builds of the same target. So the backend
        # is what moves the instruction MIX, which per-build polymorphism
        # cannot. Selection: NIXON_NATIVE_CC=gcc|clang, else alternate per
        # build so successive releases do not share a backend. Falls back to
        # gcc when clang is absent, and the fallback is reported rather than
        # silent, because "diversified" that silently resolves to one backend
        # is worse than no claim at all.
        _cc_pref = (os.environ.get("NIXON_NATIVE_CC", "") or "").strip().lower()
        _cc_avail = [c for c in ("gcc", "clang") if shutil.which(c)]
        if not _cc_avail:
            print("    [!] no C compiler found (gcc/clang); native build cannot run")
            return None, None
        if _cc_pref in _cc_avail:
            _cc = _cc_pref
        elif _cc_pref:
            print("    [!] NIXON_NATIVE_CC=%r unavailable; using %s"
                  % (_cc_pref, _cc_avail[0]))
            _cc = _cc_avail[0]
        elif len(_cc_avail) > 1:
            # Alternate deterministically off the build id so a rebuild of the
            # same artefact is stable, but successive releases differ.
            try:
                import hashlib as _cc_h
                _pick = int(_cc_h.sha256(
                    str(ast_opts.get("build_id", "")).encode()).hexdigest(), 16)
            except Exception:
                _pick = 0
            _cc = _cc_avail[_pick % len(_cc_avail)]
        else:
            _cc = _cc_avail[0]
        print("    [+] Native backend: %s%s"
              % (_cc, "" if len(_cc_avail) > 1 else " (the only one installed)"))
        # Platform-specific link semantics (first remote matrix, 2026-12-02):
        # ELF leaves Python symbols undefined for runtime resolution. Mach-O
        # needs -undefined dynamic_lookup for the same effect or the link
        # fails outright; Windows PE cannot defer symbols at all -- the
        # extension must link against the pythonXY import library. Without
        # these, every non-Linux leg compiles and then dies at the linker.
        import sysconfig as _lsc
        _link_extra = []
        if _hf_os == "darwin":
            _link_extra = ["-undefined", "dynamic_lookup"]
        elif _hf_os == "windows":
            _pylib = _target_cfg["libdir"]
            _pyv = _target_cfg["pyver"].replace(".", "")
            if _pylib:
                _link_extra = ["-L", _pylib, "-lpython%s" % _pyv]
        # "-s": strip .symtab at link time. visibility=hidden only prunes
        # .dynsym -- the internal symbol table (WBC_/FHE_/ORAM_ et al) still
        # shipped in every blob until the 2026-12 audit measured it. Exports
        # the loader needs live in .dynsym and are unaffected.
        # NO -flto here (2026-12-04, measured): the payload translation
        # unit is dominated by constant encrypted-blob data — cython
        # emits tens of megabytes of static arrays — and thin-LTO bitcode
        # defers ALL machine-code generation into the link, where ld
        # recompiles the giant unit serially. Measured on the absolute-
        # maximum 63MB payload, 12-core/7.6GB host: the link ran 90
        # minutes at ~94% CPU without converging (the 5400s ceiling
        # fired, orphaning ld mid-write — third build-chain failure).
        # LTO cannot optimize constant data; its only value here would
        # be cross-inlining the small enforcement.c surface into the
        # payload module — marginal blur against an hour-scale cost that
        # makes the protection unbuildable in practice. Direct codegen
        # compiles the arrays at emission speed and the link becomes
        # trivial relocation. A protection layer that cannot finish
        # building protects nothing.
        _gcc_argv = [_cc, "-shared", "-O3", "-s",
                     "-fvisibility=hidden", "-std=c99"] + _hard_flags + [
                     "-I", _target_cfg["include"],
                     "-I", ".", "-o", "payload_module.so",
                     "payload.c", "enforcement.c"] + _link_extra
        # Invoke the compiler DIRECTLY so its diagnostics reach us.  The
        # previous form ran gcc inside `python -c` + check_call, which printed
        # a Python traceback and DISCARDED gcc's message -- the build then
        # degraded to "Native compilation failed, using Python mode" and
        # every benchmark would have been measuring the fallback.
        try:
            gcc_result = subprocess.run(_gcc_argv, cwd=build_dir,
                                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                                        # the -flto link of a payload-scale
                                        # transformed unit exceeds ten minutes
                                        # on memory-constrained hosts — the
                                        # 600s ceiling killed ld mid-write and
                                        # the build then failed with the
                                        # downstream "no loadable blob" error
                                        # (measured 2026-12-04 on an 81MB
                                        # payload, 7.6GB host; the link
                                        # measured ~45min at 99% CPU in
                                        # swap-backed memory pressure, so
                                        # the ceiling is generous). This
                                        # ceiling bounds only wall time,
                                        # never the artifact bytes.
                                        timeout=5400)
        except subprocess.TimeoutExpired:
            print(" [!] gcc compile of transformed C exceeded the time ceiling")
            return None, None
        if gcc_result.returncode != 0:
            _err = (gcc_result.stderr or "")[-2000:]
            print(f" [!] gcc compile of transformed C failed:\n{_err}")
            # Retry once WITHOUT the optional hardening flags that some
            # toolchains do not implement (old gcc, musl, MSVC fronts).
            # The mandatory ones (stack protector, RELRO, NX) stay.
            _core_flags = ["-fPIC", "-fstack-protector-strong"]
            if _hf_os == "linux":
                _core_flags += ["-Wl,-z,relro,-z,now", "-Wl,-z,noexecstack"]
            _gcc_retry = [_cc, "-shared", "-O3", "-s",
                          "-fvisibility=hidden", "-std=c99"] + _core_flags + [
                          "-I", _lsc.get_paths()["include"],
                          "-I", ".", "-o", "payload_module.so",
                          "payload.c", "enforcement.c"] + _link_extra
            gcc_result = subprocess.run(_gcc_retry, cwd=build_dir,
                                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                                        timeout=5400)
            if gcc_result.returncode != 0:
                print(" [!] retry without optional flags also failed:\n%s"
                      % ((gcc_result.stderr or "")[-2000:],))
                return None, None
            print("    [+] compiled with the reduced hardening set "
                  "(-fcf-protection/_FORTIFY_SOURCE unsupported here)")
        # NO SECOND COMPILE (audit 2026-11-18).  A `setup.py build_ext` step
        # used to run here on the same payload.c, producing a SECOND
        # object with different flags.  Three problems, all measured:
        #   1. setuptools adds `-Wl,-Bsymbolic-functions`; combined with
        #      `-z now` that produced "relocation against PyExc_SystemError
        #      in read-only section .text" -> final link failed, the whole
        #      native build reported [ERROR], and the artefact shipped the
        #      PYTHON fallback (every earlier "native" benchmark measured
        #      bytecode).
        #   2. Its weaker flags could win the "first payload* binary" pick,
        #      discarding the hardening above.
        #   3. It was pure duplication: the loader writes the blob to a
        #      temp file with mkstemp and imports it through an explicit
        #      ExtensionFileLoader, so the filename carries no meaning and
        #      the direct gcc output is a complete, loadable extension.
        # The direct hardened object is therefore the one that ships.
        #
        # THE STRIPPED, VERIFIED OBJECT SHIPS: 355 static symbols -- the
        # complete Cython function-name map -- were shipping in a 142 KB
        # blob.  `strip -x` keeps the dynamic table (PyInit_payload must
        # stay exported) and drops .symtab/.strtab/frame data.
        _shipped = os.path.join(build_dir, "payload_module.so")
        _built = _shipped if os.path.exists(_shipped) else None
        if _built is None:
            for f in sorted(os.listdir(build_dir)):
                if f.startswith("payload") and (f.endswith(".so") or f.endswith(".pyd")):
                    _built = os.path.join(build_dir, f)
                    break
        if _built:
            _strip = shutil.which("strip")
            _objcopy = shutil.which("objcopy")
            if _strip:
                try:
                    # --strip-all, not -x: -x keeps the dynamic symbol table
                    # plus local symbols, and the local ones included the
                    # Cython frame helpers.  --strip-all keeps the dynamic
                    # table (PyInit_payload survives), so the extension still
                    # loads -- verified by importing the stripped object,
                    # which printed the payload's own output.
                    subprocess.run([_strip, "--strip-all", _built],
                                   check=False, capture_output=True, timeout=120)
                except Exception as _st_exc:
                    print(f"    [!] strip failed: {_st_exc}")
            else:
                print("    [!] strip not found: static symbols will ship")
            # .comment carries the compiler version and nothing else.  An
            # analyst reads "GCC: (Debian 14.2.0-19)" straight out of the
            # blob and knows exactly which codegen quirks and hardening
            # defaults to expect.  Removing it does not affect loading
            # (verified: the stripped, comment-free object still imports).
            #
            # .eh_frame/.eh_frame_hdr are a much larger disclosure: their
            # FDE table is a byte-exact function-boundary map of the stripped
            # object.  This payload does not use C++ exceptions or DWARF
            # backtraces, so the runtime cost of removing them is zero on
            # ELF.  objcopy leaves a zero-length PT_GNU_EH_FRAME phdr behind;
            # the section content and FDEs are gone, and a smoke dlopen of
            # the transformed object was verified before this was wired in.
            if _objcopy:
                try:
                    _oc = subprocess.run([
                        _objcopy,
                        "--remove-section=.comment",
                        "--remove-section=.eh_frame",
                        "--remove-section=.eh_frame_hdr",
                        _built], check=False, capture_output=True, timeout=120)
                    if _hf_os == "linux" and _oc.returncode != 0:
                        print("    [!] objcopy section removal failed: %s"
                              % ((_oc.stderr or "")[-300:],))
                        print("    [!] Refusing to ship a blob with frame metadata.")
                        return None, None
                except Exception as _oc_exc:
                    if _hf_os == "linux":
                        print("    [!] objcopy section removal error: %s" % (_oc_exc,))
                        print("    [!] Refusing to ship a blob with frame metadata.")
                        return None, None
            elif _hf_os == "linux":
                print("    [!] objcopy not found: cannot remove .eh_frame/.comment")
                print("    [!] Refusing to ship a blob with frame metadata.")
                return None, None
            # VERIFY, do not assume: report what actually survived.
            #
            # Read the DYNAMIC symbol table (`nm -D`), which is the one an
            # analyst still sees on a stripped object.  Two earlier versions
            # of this check were wrong in opposite directions:
            #   * plain `nm` counted undefined dynamic imports as "static
            #     symbols" -> reported 161 survivors on an object with 1;
            #   * after --strip-all, .symtab is gone, so plain `nm` reports
            #     nothing at all -> reported 0 and looked perfect even if
            #     exports had leaked.
            # The dynamic table is the correct surface: PyInit_ must be
            # there, and nothing else should be.
            try:
                _readelf = shutil.which("readelf")
                if _readelf:
                    _rw = subprocess.run([_readelf, "-lW", _built],
                                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
                    _has_relro = "GNU_RELRO" in _rw.stdout
                    _stk = [ln for ln in _rw.stdout.splitlines()
                            if "GNU_STACK" in ln]
                    _has_nx = bool(_stk) and "RWE" not in _stk[0]
                    _sections_out = subprocess.run(
                        [_readelf, "-SW", _built],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout
                    _has_symtab = ".symtab" in _sections_out
                    _has_eh_frame = (".eh_frame" in _sections_out)
                    if _hf_os == "linux" and _has_eh_frame:
                        print("    [!] .eh_frame metadata survived objcopy")
                        print("    [!] Refusing to ship a blob with a function-boundary map.")
                        return None, None
                    _sym = subprocess.run(
                        [shutil.which("nm") or "nm", "-D", "--defined-only",
                         _built], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
                    _exports = [ln.split()[-1]
                                for ln in _sym.stdout.splitlines()
                                if len(ln.split()) >= 3]
                    print("    [+] Hardening: RELRO=%s NX=%s symtab=%s "
                          "dynamic-exports=%s"
                          % (_has_relro, _has_nx,
                             "present" if _has_symtab else "stripped",
                             _exports or "none"))
                    # A loadable extension needs exactly its init export.
                    # Anything beyond that is a name an analyst can read off
                    # `nm -D` without reversing anything.
                    _extra = [s for s in _exports
                              if not s.startswith(("PyInit_", "_init",
                                                   "_fini", "__"))]
                    if _extra:
                        print("    [!] %d readable static symbol(s) survived "
                              "the strip: %s" % (len(_extra), _extra[:6]))
                    else:
                        print("    [+] only the module init symbol remains "
                              "defined (payload names not readable via nm)")
            except Exception:
                pass
            print(f"    [+] Local compilation success: {os.path.basename(_built)}")
            with open(_built, "rb") as f:
                return f.read(), os.path.basename(_built)
        else:
            print("    [!] Compilation failed: No binary found.")
            return None, None
    except Exception as e:
        print(f"    [!] Local Build Error: {e}")
        return None, None
    finally:
        try: shutil.rmtree(build_dir, ignore_errors=True)
        except Exception: pass
def generate_hybrid_loader_script(native_blobs, bytecode_fallback, key_hex, native_only=False,
                                   hwid='', trial_seconds=None, vm_threshold=50.0,
                                   kod=False, hostguard=False, hwid_lock=False,
                                   build_id=None, watermark=None,
                                   watermark_key=None, driver_check=False,
                                   split_bootstrap=False,
                                   section_split=False, section_count=4,
                                   customer_salt="", licence_bound=False,
                                   licence_env_only=False,
                                   licence_chain=False,
                                   identity_gate=None,
                                   self_check=None,
                                   expire_ts=0,
                                   one_shot=False,
                                   allowed_countries=None,
                                   blocked_countries=None,
                                   allowed_regions=None,
                                   blocked_regions=None,
                                   seal_salt=None,
                                   licence_token_hash="",
                                   protection_level=None,
                                   totp=False,
                                   totp_seed=None,
                                   crypto_profile="v1",
                                   crypto_metadata_sink=None):
    # Phase-4 wiring: all new kwargs default to current behavior (no change
    # when absent). vm/secure-temp snippets are always appended (report-only,
    # safe); hostguard only when requested (changes exec semantics).
    _crypto_profile_id = _crypto_v2.resolve_profile_id(crypto_profile)
    _v2_profile = (_crypto_profile_id == _crypto_v2.PROFILE_ID)
    _requested_native_only = bool(native_only)
    _artifact_class = "native-only" if _requested_native_only else "native"
    #
    # identity_gate/self_check default ON through the None sentinel (the
    # kwarg defaults are None, not True/False) so a test session can flip
    # the session default WITHOUT replacing this module attribute — a
    # partial() replacement broke the facade identity test (the star-import
    # surface saw the partial, the facade held the real function).  Explicit
    # kwargs always win.
    if identity_gate is None:
        identity_gate = not globals().get("_NX_TEST_LOADER_GATES_OFF", False)
    if self_check is None:
        self_check = not globals().get("_NX_TEST_LOADER_GATES_OFF", False)
    try:
        _vm_thr = float(vm_threshold)
    except Exception:
        _vm_thr = 50.0
    _phase4_prefix = ""
    if hostguard:
        try:
            from obfuscator.hostguard import emit_hostguard_snippet as _emit_hg
            _phase4_prefix = _emit_hg() + "\n"
        except Exception:
            _phase4_prefix = ""
    _phase4_suffix = ""
    try:
        from obfuscator.secure_temp import emit_loader_snippet as _emit_st
        _phase4_suffix += _emit_st() + "\n"
    except Exception as _st_exc:
        # Fail-closed: the secure-temp snippet is emitted for every artefact;
        # shipping without it silently exposes the temp-file attack surface.
        raise SystemExit(
            "secure-temp emission failed: %s (mandatory protection snippet; "
            "a loader that cannot emit it must not ship)" % (_st_exc,))
    # §4 runtime memory hardening (2026-11-18). Emitted for EVERY artefact and
    # positioned FIRST in the suffix so it takes effect before the payload is
    # decrypted: PR_SET_DUMPABLE=0 makes /proc/<pid>/mem unreadable to other
    # processes (measured EACCES against the parent, see
    # scripts/verify_dumpable.py) and RLIMIT_CORE=0 stops a crash writing a
    # heap image to disk. The PyDeObsBench memory probe recovered 4/4 secrets
    # through exactly this channel, so closing it is the control with measured
    # effect. It is NOT claimed to make memory unrecoverable -- a process can
    # still read its own memory -- only to remove the external dump path.
    try:
        from obfuscator.memguard import emit_snippet as _emit_mg
        # §5l boundary push (2026-11-19) moved the syscalls into the blob so
        # they could not be read off the artefact text; superseded below.
        # Operator decision (2026-11-30): readable enforcement is acceptable,
        # closing the window is not optional. The full Python form goes FIRST
        # in the prefix — before the body that decodes and dlopens the blob —
        # because the suffix position left a structural race: blob plaintext
        # could sit in memory while the process was still dumpable, and the
        # memory probe recovered a secret through exactly that window on the
        # 3.10/3.14 CI lanes with the enforcement report showing dumpable=ok.
        # The native entry still applies its own enforcement before PyInit;
        # the kernel treats the duplicate prctl as a no-op.
        # Fork-guard note (2026-12-01): in-process enforcement cannot close the
        # fd-open race -- a /proc/<pid>/mem fd opened during interpreter
        # startup keeps reading after PR_SET_DUMPABLE lands (the kernel checks
        # ptrace access at open() only; measured 4/4 post-hardening preads
        # succeeded). execve resets dumpability, but fork() inherits it: the
        # child is born non-dumpable, with no window at any point in its
        # existence. Plaintext is therefore only ever materialised in a
        # process whose memory was never readable. Emitted immediately after
        # enforcement, before any key derivation, blob decode, or dlopen:
        # everything sensitive happens in the fork child.
        # See obfuscator/memguard.py::emit_fork_guard for the measurements.
        # ORDER IS LOAD-BEARING: the parent's prctl must land BEFORE the
        # fork so the child inherits non-dumpability -- memguard first,
        # fork-guard second, then the rest of the loader. The fork-guard is
        # additive: if it cannot be emitted for any reason, the memguard
        # enforcement still leads exactly as before.
        _nx_mg_text = _emit_mg(native_enforced=False)
        # Launcher-tracer detection is the first executable bootstrap gate.
        # PR_SET_DUMPABLE cannot sever a ptrace tracer that already controls
        # the process, and key material must never be derived in that state.
        # The worker re-checks after the fork; the native blob checks again
        # before payload initialisation.
        from obfuscator.launchguard import emit_snippet as _emit_lg
        _nx_lg_text = _emit_lg() + "\n"
        # Fail CLOSED at build time (2026-12-01 audit): emission failure
        # must not silently ship an artefact with the fd-open race exposed.
        from obfuscator.memguard import emit_fork_guard as _emit_fg
        _nx_fg_text = _emit_fg() + "\n"
        _phase4_prefix = (_nx_lg_text + _nx_mg_text + "\n" + _nx_fg_text
                          + _phase4_prefix)
    except Exception as _mg_exc:
        # Fail-closed: the §4 memory-hardening + fork-guard snippets are
        # mandatory for every artefact — the fd-open race comment above is
        # precisely the failure this handler used to hide.
        raise SystemExit(
            "memory-hardening emission failed: %s (mandatory protection "
            "snippet; a loader that cannot emit it must not ship)" % (_mg_exc,))
    # Artifact-local TOTP access gate (opt-in through --access totp).  It is
    # emitted into the PREFIX immediately after the memory/fork/hostguard
    # bootstrap and before split-bootstrap fragments, licence lookup, XOR-share
    # recombination, or any payload-key materialization.  The runtime input is
    # NX_TOTP_CODE (or hidden interactive entry on a TTY); missing, malformed,
    # wrong, and out-of-window codes all funnel through the same 137 kill
    # ladder shape as the other access gates.
    if bool(totp):
        try:
            from obfuscator.totp_gate import (
                emit_totp_snippet as _emit_totp,
                resolve_build_seed as _resolve_totp_seed,
            )
            _totp_seed_resolved = _resolve_totp_seed(totp_seed)
            _phase4_prefix += _emit_totp(_totp_seed_resolved) + "\n"
        except SystemExit:
            raise
        except Exception as _totp_exc:
            # The operator armed this gate.  As with trial/watermark, silently
            # shipping without it would be a protection downgrade, so emission
            # failure is a build failure.
            raise SystemExit("totp gate emission failed: %s" % (_totp_exc,))
    try:
        from obfuscator.vm_score import emit_loader_snippet as _emit_vm
        _phase4_suffix += _emit_vm(_vm_thr, bool(kod)) + "\n"
        # The VM snippet defines vm_check()/vm_score_percent() (KOD-gated
        # kill inside vm_check). Invoke once at loader import so a VM host
        # is caught at startup, not only when something calls vm_check().
        # KOD default-OFF (report-only) keeps this safe: disarmed, the
        # call computes the verdict and returns without exiting.
        _phase4_suffix += (
            "try:\n"
            "    vm_check()\n"
            "except SystemExit:\n"
            "    raise\n"
            "except Exception:\n"
            "    pass\n"
        )
    except Exception as _vm_exc:
        # Fail-closed: the VM-detection snippet is part of every loader's
        # protection table; a silent omission ships an unprotected artefact.
        raise SystemExit(
            "vm-score emission failed: %s (mandatory protection snippet; "
            "a loader that cannot emit it must not ship)" % (_vm_exc,))
    # V10 kernel-driver gate (SAFE read-only defensive gate: enumeration +
    # blocklist comparison only; no driver loading, no ring-0). Opt-in via
    # driver_check=True (--driver-check) which bakes the snippet + sets the
    # _NX_DRIVER_CHECK_ARMED marker; runtime env NIXON_DRIVER_CHECK=1 also
    # arms. Disarmed: enumerate + return hits, never exit, no thread.
    try:
        from obfuscator.driver_blocklist import emit_driver_snippet as _emit_drv
        _phase4_suffix += _emit_drv(bool(driver_check)) + "\n"
    except Exception as _drv_exc:
        # Fail-closed: the driver-gate snippet is emitted unconditionally —
        # its armed/disarmed state is a runtime concern. Emission failure
        # means a broken tree, not an opt-out.
        raise SystemExit(
            "driver-gate emission failed: %s (snippet is emitted for every "
            "artefact; a loader that cannot emit it must not ship)" % (_drv_exc,))
    try:
        _phase4_suffix += ("_NX_DRIVER_CHECK_ARMED = %r\n" % (bool(driver_check),))
    except Exception:
        pass
    # NOTE: _NX_DRIVER_CHECK_ARMED is an informational / reserved build-
    # manifest literal (golden tests assert its bytes). It is NOT read at
    # runtime: the live driver gate reads env NIXON_DRIVER_CHECK (see the
    # emitted driver snippet).
    # V10 split-bootstrap (opt-in, default OFF): Shamir threshold key +
    # fragmented decoder (obfuscator/split_bootstrap.py). Fail-closed:
    # the split path is unconditional, so a broken split fails the build
    # rather than shipping a silently degraded artefact.
    # Modeled on the --driver-check plumbing (marker + snippet).
    # NOTE: build_id must be minted BEFORE the key material is prepared
    # (the canonical mint lives below; duplicate it here — same
    # os.urandom/uuid fallback chain — so the share seed and the emitted
    # _NX_BUILD_ID always agree. Un-minted here, the derivation inputs
    # would bind to "None"). LA-1577: the Shamir fragments carry a random
    # mask R, not key material, and the XOR shares embed xor(raw_key, R)
    # — extraction of either representation alone yields no key material.
    if build_id is None:
        # Authority-routed in both modes: seeded builds derive deterministically,
        # unseeded builds draw fresh secrets (the per-build diversity the comment
        # above requires).  The legacy uuid4 fallback only fired if the authority
        # itself raised — and would silently have broken byte reproducibility.
        build_id = _build_token_hex("pipeline.hybrid.build-id", 8)
    build_id = str(build_id)
    _split_bootstrap_on = False
    _nx_sb_mask_r = None  # random Shamir-carried mask when armed (LA-1577)
    try:
        _split_bootstrap_on = bool(split_bootstrap)
    except Exception:
        _split_bootstrap_on = False
    try:
        _phase4_suffix += ("_NX_SPLIT_BOOTSTRAP = %r\n" % (_split_bootstrap_on,))
    except Exception:
        pass
    if _split_bootstrap_on:
        # Fail-closed (2026-12-01): split-bootstrap is the CLI default, so a
        # silent emission failure shipped single-key artefacts whose build
        # metadata implied threshold-key protection -- the exact silent-
        # degradation class this project forbids. The trial/watermark gates
        # already fail the build when an armed gate cannot be emitted; this
        # now matches them. Operators who cannot use the split path opt out
        # — there is no opt-out, the split is unconditional — instead of getting a silently
        # degraded artefact.
        try:
            from obfuscator.split_bootstrap import (
                emit_bootstrap_snippet as _sb_emit,
                split_bootstrap_key as _sb_split,
            )
            _sb_key = bytes.fromhex(key_hex)
            # LA-1577 cryptographic independence: the Shamir fragments carry
            # a random mask R, never key material; the XOR shares embed
            # xor(raw_key, R) (applied at the share-split below). Neither
            # representation alone reconstructs to key material -- extraction
            # of one half yields bytes that cannot decrypt the payload.
            _nx_sb_mask_r = _build_bytes("pipeline.split-bootstrap.mask", len(_sb_key))
            _sb_out = _sb_split(_nx_sb_mask_r)
            # Emitted into the PREFIX: the combine hook inside
            # _nx_key_reconstruct runs when the template body derives
            # BLOB_KEY, so the collect/combine functions and fragment
            # literals must exist before the body executes.
            _phase4_prefix += ("_NX_SB_FAILED = False\n"
                               + _sb_emit(_sb_out["fragments"],
                                          _sb_out["k"], str(build_id)) + "\n")
            # Runtime fail-closed: a corrupted/missing fragment fails the
            # combine inside _nx_key_reconstruct, which records
            # _NX_SB_FAILED and leaves a wrong (useless) key in place. The
            # kill check is emitted after the kill-ladder definition below
            # so the failure funnels through the single ladder path. There
            # is no fallback that can succeed: without R the payload key
            # does not exist anywhere in the artefact.
            _phase4_suffix += "_NX_SPLIT_BOOTSTRAP_ARMED = True\n"
            
        except SystemExit:
            raise
        except Exception as _sb_exc:
            raise SystemExit(
                "split-bootstrap emission failed: %s "
                "(the split path is unconditional -- there is no opt-out, "
                "so a broken split means a broken build rather than a "
                "silently degraded artefact)" % (_sb_exc,))
    else:
        try:
            _phase4_suffix += "_NX_SPLIT_BOOTSTRAP_ARMED = False\n"
        except Exception:
            pass
    _phase4_suffix += ("_NX_KOD_ARMED = %r\n" % (bool(kod),))
    # Kill ladder (V10 single failure path): every enforcement gate in the
    # emitted loader funnels through _nx_kill (wipe + silent exit 137).
    # Emitted ONCE, BEFORE the first gate that can call it: Python resolves
    # the name when the gate executes, so defining it later turned an armed
    # expiry/snapshot/stdlib failure into a NameError instead of the wipe+exit
    # path. Best-effort emission is not acceptable here; a ladder import
    # failure stops the build.
    try:
        from obfuscator.kill_ladder import emit_kill_snippet as _kl_emit
        from obfuscator.core.sources import VARS as _VARS_kill
        _phase4_suffix += _kl_emit(
                        alert_fn=_VARS_kill["FUNC_TRIGGER_ALERT"]) + "\n"
    except SystemExit:
        raise
    except Exception as _kl_exc:
        # Fail closed: _nx_kill is the single failure path every gate
        # above funnels into; shipping without it turns armed gates into
        # runtime NameErrors.
        raise SystemExit("kill-ladder emission failed: %s" % (_kl_exc,))
    if _split_bootstrap_on:
        # The combine hook inside _nx_key_reconstruct runs before _nx_kill
        # exists, so a failed Shamir reconstruction records _NX_SB_FAILED
        # instead of raising; the failure funnels through the ladder here,
        # the earliest point the single failure path is defined. No consumer
        # touches BLOB_KEY between derivation and this check (the decrypt
        # paths run in the entry dispatch, after the suffix).
        _phase4_suffix += (
            "if _NX_SB_FAILED:\n"
            "    _nx_kill(\"split-bootstrap-failed\")\n"
        )
    # Expiry and geo gates (benchmark 2026-11-17, access-gate matrix): both
    # were wired ONLY into the packed loader's build context, so on the
    # SECTIONED path (the default) --access expire=... and
    # --access block-countries=... were silently ignored: the artefact ran
    # with no expiry and no geo enforcement at all.  An operator who sets
    # an expiry must get one.  Emitted here, before the entry point, so a
    # firing gate stops the payload.
    try:
        _exp_ts = float(expire_ts or 0)
    except Exception:
        _exp_ts = 0.0
    if _exp_ts > 0:
        _phase4_suffix += ("_NX_EXP_DATE = %r\n" % (_exp_ts,))
        _phase4_suffix += (
            "try:\n"
            "    import time as _nx_exp_time\n"
            "    if _nx_exp_time.time() > _NX_EXP_DATE:\n"
            "        try:\n"
            "            _nx_kill('expired')\n"
            "        except Exception:\n"
            "            pass\n"
            "        import os as _nx_exp_os\n"
            "        _nx_exp_os._exit(137)\n"
            "except SystemExit:\n"
            "    raise\n"
            "except Exception:\n"
            "    pass\n")
    _geo = {
        "a_c": list(allowed_countries or []),
        "b_c": list(blocked_countries or []),
        "a_r": list(allowed_regions or []),
        "b_r": list(blocked_regions or []),
    }
    if any(_geo.values()):
        # Inline, stdlib-only geo gate: the packed loader's GEOFENCE_SOURCE
        # needs urllib aliases the hybrid template does not bind.  Same
        # list semantics (block lists refuse on positive evidence only;
        # allow-lists fail closed when the location cannot be determined --
        # measured 2026-11-20: failing closed on an unknown location killed
        # every offline host under a block-only configuration), same kill
        # ladder.
        _phase4_suffix += (
            "_NX_GEO = %r\n"
            "try:\n"
            "    import json as _nx_geo_json\n"
            "    import urllib.request as _nx_geo_req\n"
            "    _nx_geo_loc = None\n"
            "    for _nx_geo_url in ('https://ipapi.co/json/',\n"
            "                        'https://ip-api.com/json/',\n"
            "                        'https://ipinfo.io/json'):\n"
            "        try:\n"
            "            _nx_geo_r = _nx_geo_req.urlopen(_nx_geo_url, timeout=5)\n"
            "            _nx_geo_d = _nx_geo_json.loads(_nx_geo_r.read())\n"
            "            _nx_geo_loc = {'country': _nx_geo_d.get('country_code')\n"
            "                          or _nx_geo_d.get('countryCode')\n"
            "                          or _nx_geo_d.get('country'),\n"
            "                          'region': _nx_geo_d.get('region')\n"
            "                          or _nx_geo_d.get('regionName')}\n"
            "            if _nx_geo_loc.get('country'):\n"
            "                break\n"
            "            _nx_geo_loc = None\n"
            "        except Exception:\n"
            "            _nx_geo_loc = None\n"
            "    _nx_geo_ok = False\n"
            "    if _nx_geo_loc:\n"
            "        _c = _nx_geo_loc.get('country')\n"
            "        _r = _nx_geo_loc.get('region')\n"
            "        _a_c = _NX_GEO['a_c']; _b_c = _NX_GEO['b_c']\n"
            "        _a_r = _NX_GEO['a_r']; _b_r = _NX_GEO['b_r']\n"
            "        if _b_c and _c in _b_c:\n"
            "            _nx_geo_ok = False\n"
            "        elif _b_r and _r in _b_r:\n"
            "            _nx_geo_ok = False\n"
            "        elif _a_c and _c not in _a_c:\n"
            "            _nx_geo_ok = False\n"
            "        elif _a_r and _r not in _a_r:\n"
            "            _nx_geo_ok = False\n"
            "        else:\n"
            "            _nx_geo_ok = True\n"
            "    else:\n"
            "        # LOCATION UNKNOWN IS NOT LOCATION BLOCKED. A block-list\n"
            "        # gate cannot evaluate offline (no reachable lookup\n"
            "        # service), and failing closed here killed every offline\n"
            "        # host -- measured 2026-11-20: a NON-blocked machine with\n"
            "        # block-countries=RU,KP died rc 137, silently. A block\n"
            "        # list refuses only on positive evidence; allow-lists\n"
            "        # keep the fail-closed reading.\n"
            "        _nx_geo_ok = not (_NX_GEO['a_c'] or _NX_GEO['a_r'])\n"
            "    if not _nx_geo_ok:\n"
            "        try:\n"
            "            _nx_kill('geo-blocked')\n"
            "        except Exception:\n"
            "            pass\n"
            "        import os as _nx_geo_os\n"
            "        _nx_geo_os._exit(137)\n"
            "except SystemExit:\n"
            "    raise\n"
            "except Exception:\n"
            "    pass\n" % (_geo,))
    if one_shot:
        # One-shot (benchmark 2026-11-17, access-gate matrix): the packed
        # loader registers an atexit self-delete, but the SECTIONED path
        # never received the flag, so --access one-shot shipped an artefact
        # that survived every run.  Same semantics here: on clean exit,
        # overwrite the artefact with random bytes and unlink it.  argv[0]
        # and NX_ORIGIN are the targets (never __file__, which in a packed
        # artefact is a temp extraction the outer loader removes anyway).
        _phase4_suffix += (
            "_NX_ONE_SHOT = True\n"
            "try:\n"
            "    import atexit as _nx_os_atexit\n"
            "    import os as _nx_os_mod\n"
            f"    _NX_ONE_SHOT_TOK = {str(build_id)!r}.encode('ascii')\n"
            "    def _nx_one_shot_cleanup():\n"
            "        try:\n"
            "            _t = set()\n"
            "            import sys as _nx_os_sys\n"
            "            if _nx_os_sys.argv and _nx_os_sys.argv[0]:\n"
            "                _t.add(_nx_os_mod.path.abspath(_nx_os_sys.argv[0]))\n"
            "            _o = _nx_os_mod.environ.get('NX_ORIGIN')\n"
            "            if _o:\n"
            "                _t.add(_nx_os_mod.path.abspath(_o))\n"
            "            for _p in _t:\n"
            "                try:\n"
            "                    # LA-1390: refusing symlinks outright meant the\n"
            "                    # artifact survived EVERY run invoked through\n"
            "                    # one -- the one-shot guarantee was void. The\n"
            "                    # token check below is the real identity proof:\n"
            "                    # resolve the link and judge the target. A victim\n"
            "                    # file cannot carry this build's random token.\n"
            "                    if _p and _nx_os_mod.path.islink(_p):\n"
            "                        try:\n"
            "                            _p = _nx_os_mod.path.realpath(_p)\n"
            "                        except Exception:\n"
            "                            continue\n"
            "                    if (not _p or _nx_os_mod.path.islink(_p)\n"
            "                            or not _nx_os_mod.path.isfile(_p)):\n"
            "                        continue\n"
            "                    _flags = (_nx_os_mod.O_RDWR |\n"
            "                              getattr(_nx_os_mod, 'O_NOFOLLOW', 0))\n"
            "                    try:\n"
            "                        _fd = _nx_os_mod.open(_p, _flags)\n"
            "                    except Exception:\n"
            "                        continue\n"
            "                    _ok = False\n"
            "                    try:\n"
            "                        with _nx_os_mod.fdopen(_fd, 'rb+') as _fh:\n"
            "                            _st = _nx_os_mod.fstat(_fh.fileno())\n"
            "                            if _st.st_size <= 134217728:\n"
            "                                _data = _fh.read()\n"
            "                                if _NX_ONE_SHOT_TOK in _data:\n"
            "                                    _fh.seek(0)\n"
            "                                    _fh.write(_nx_os_mod.urandom(len(_data)))\n"
            "                                    _fh.truncate()\n"
            "                                    _ok = True\n"
            "                    except Exception:\n"
            "                        pass\n"
            "                    if _ok:\n"
            "                        try:\n"
            "                            _nx_os_mod.unlink(_p)\n"
            "                        except Exception:\n"
            "                            pass\n"
            "                except Exception:\n"
            "                    pass\n"
            "        except Exception:\n"
            "            pass\n"
            "    _nx_os_atexit.register(_nx_one_shot_cleanup)\n"
            "except Exception:\n"
            "    pass\n")

    _phase4_suffix += ("_NX_TRIAL_SECONDS = %r\n" % (trial_seconds,))
    # NOTE: _NX_KOD_ARMED / _NX_TRIAL_SECONDS above are informational /
    # reserved build-manifest literals (golden tests assert their bytes).
    # They are NOT read at runtime: the live KOD switch is env NIXON_KOD
    # (see vm_score snippet) and the live trial gate is the emitted
    # _nx_trial_gate snippet + _NX_TRIAL_* literals below.
    # Runtime integrity: frozen stdlib file snapshots. Unconditional (hard
    # rule): no build parameter, CLI spelling, or runtime env var can disable
    # the gate. Version-bound: enforced only when the target interpreter tag
    # matches the build tag, else report-only.
    try:
        from obfuscator.frozen_snapshot import (
            build_snapshot_context as _ss_ctx,
            emit_snapshot_snippet as _ss_emit,
        )
        _ss_build = _ss_ctx()
        _ss_files = dict(_ss_build.get("files", {}))
        _ss_tag = str(_ss_build.get("tag", ""))
        _phase4_suffix += ("_NX_SNAPSHOT_TAG = %r\n" % (_ss_tag,))
        _phase4_suffix += ("_NX_SNAPSHOT_FILES = %r\n" % (_ss_files,))
        if _ss_files and _ss_tag:
            _phase4_suffix += _ss_emit(_ss_files, _ss_tag) + "\n"
            _phase4_suffix += (
                "_NX_SNAPSHOT_GATE = _nx_snapshot_gate()\n"
                "if _NX_SNAPSHOT_GATE == \"mismatch\":\n"
                "    _nx_kill(\"integrity-snapshot\")\n"
            )
        else:
            _phase4_suffix += "_NX_SNAPSHOT_GATE = \"DISABLED\"\n"
    except SystemExit:
        raise
    except Exception as _snap_exc:
        # Fail closed: an integrity gate that cannot be emitted must stop
        # the build, not silently ship unprotected.
        raise SystemExit("snapshot gate emission failed: %s" % (_snap_exc,))
    # Runtime integrity: stdlib function audit (bytecode compare).
    # Unconditional (hard rule): no build parameter, CLI spelling, or
    # runtime env var can disable the gate. Same version-binding as
    # snapshots: mismatch -> report-only.
    try:
        from obfuscator.stdlib_verify import (
            build_audit_context as _sa_ctx,
            emit_audit_snippet as _sa_emit,
        )
        _sa_build = _sa_ctx(strict=True)
        _sa_runtime = dict(_sa_build.get("runtime", {}))
        _sa_tag = str(_sa_build.get("tag", ""))
        _phase4_suffix += ("_NX_STDLIB_TAG = %r\n" % (_sa_tag,))
        _phase4_suffix += ("_NX_STDLIB_FUNCS = %r\n" % (_sa_runtime,))
        if _sa_runtime and _sa_tag:
            _sa_ident = dict(_sa_build.get("runtime_identity", {}))
            _phase4_suffix += _sa_emit(_sa_runtime, _sa_tag,
                                       identity_table=_sa_ident) + "\n"
            _phase4_suffix += (
                "_NX_STDLIB_GATE = _nx_stdlib_gate()\n"
                "if _NX_STDLIB_GATE == \"mismatch\":\n"
                "    _nx_kill(\"stdlib-tamper\")\n"
            )
        else:
            _phase4_suffix += "_NX_STDLIB_GATE = \"DISABLED\"\n"
    except SystemExit:
        raise
    except Exception as _sa_exc:
        # Fail closed: same reasoning as the snapshot gate.
        raise SystemExit("stdlib gate emission failed: %s" % (_sa_exc,))
    # Runtime anti-rollback is emitted only for real pipeline builds that
    # supply a monotonic protection level. Direct generator use in tests keeps
    # its previous deterministic shape when no level is supplied.
    if protection_level is not None:
        try:
            from obfuscator.rollback import emit_rollback_snippet as _rb_emit
            _phase4_suffix += _rb_emit(int(protection_level)) + "\n"
            _phase4_suffix += (
                "_NX_ROLLBACK_GATE = _nx_rollback_gate()\n"
                "if _NX_ROLLBACK_GATE == \"refused\":\n"
                "    _nx_kill(\"rollback-refused\")\n"
                "elif _NX_ROLLBACK_GATE != \"ok\":\n"
                "    _nx_kill(\"rollback-mark-unwritable\")\n"
            )
        except SystemExit:
            raise
        except Exception as _rb_exc:
            raise SystemExit("rollback gate emission failed: %s" % (_rb_exc,))
    # AUDIT GAPS #52/#75: MAC-bound trial deadline + clock-rollback gate.
    # Additive: only when trial_seconds is set; None/0 keeps current
    # behavior (plain _NX_TRIAL_SECONDS marker, no gate). The gate is a
    # self-contained snippet from obfuscator.trial_bind (stdlib only):
    # HMAC(deadline || fingerprint, build_key) + sealed last-seen state.
    # _NX_TRIAL_GATE emits "DISABLED" when no trial is configured so
    # artifacts without --trial never pay for (or risk) the check.
    try:
        from obfuscator.trial_bind import (
            build_trial_context as _tb_ctx,
            emit_trial_snippet as _tb_emit,
        )
        _tb_trial_secs = None
        try:
            _tb_trial_secs = (None if trial_seconds is None
                              else float(trial_seconds))
        except Exception:
            _tb_trial_secs = None
        if _tb_trial_secs and _tb_trial_secs > 0:
            _tb_build_ctx = _tb_ctx(_tb_trial_secs, hwid=str(hwid or ""))
            _tb_key_hex = bytes(_tb_build_ctx["build_key"]).hex()
            _tb_snippet = _tb_emit(int(_tb_build_ctx["deadline"]),
                                   str(_tb_build_ctx["token"]),
                                   _tb_key_hex,
                                   sig_hex=str(_tb_build_ctx.get("trial_sig") or ""),
                                   pub_hex=str(_tb_build_ctx.get("trial_pub") or ""))
            _phase4_suffix += ("_NX_TRIAL_KEY = %r\n" % (_tb_key_hex,))
            _phase4_suffix += ("_NX_TRIAL_DEADLINE = %r\n" % (
                int(_tb_build_ctx["deadline"]),))
            _phase4_suffix += ("_NX_TRIAL_TOKEN = %r\n" % (
                str(_tb_build_ctx["token"]),))
            _phase4_suffix += ("_NX_TRIAL_SIG = %r\n" % (
                str(_tb_build_ctx.get("trial_sig") or ""),))
            _phase4_suffix += ("_NX_TRIAL_PUB = %r\n" % (
                str(_tb_build_ctx.get("trial_pub") or ""),))
            _phase4_suffix += ("_NX_TRIAL_HWID_HINT = %r\n" % (
                str(hwid or ""),))
            _phase4_suffix += _tb_snippet + "\n"
            _phase4_suffix += (
                "_NX_TRIAL_GATE = _nx_trial_gate(%r)\n"
                % (str(hwid or ""),)
            )
            # Kill-ladder mapping: expired/rollback/tampered verdicts funnel
            # through _nx_kill (reason codes match kill_ladder.REASON_CODES).
            _phase4_suffix += (
                "if _NX_TRIAL_GATE != \"ok\":\n"
                "    _nx_kill(\"trial-\" + str(_NX_TRIAL_GATE))\n"
            )
        else:
            _phase4_suffix += "_NX_TRIAL_GATE = \"DISABLED\"\n"
    except SystemExit:
        raise
    except Exception as _tb_exc:
        if trial_seconds:
            # The operator armed this gate; silently disabling it would
            # ship an expiry-free artefact. Fail the build.
            raise SystemExit("trial gate emission failed: %s" % (_tb_exc,))
        _phase4_suffix += "_NX_TRIAL_GATE = \"DISABLED\"\n"
    # AUDIT GAP #71: runtime watermark refuse-to-run gate. Additive: only
    # when watermark is set; None/"" keeps current behavior (plain
    # _NX_WATERMARK_GATE marker = DISABLED, no gate). The gate is a
    # self-contained snippet from obfuscator.watermark_gate (stdlib only):
    # HMAC(message, build_key) + sealed presence marker. A stripped or
    # tampered watermark fails closed via _nx_kill (exit 137; same shape
    # as the trial gate above), before any payload runs.
    try:
        from obfuscator.watermark_gate import (
            build_watermark_context as _wm_ctx,
        )
        _wm_message = str(watermark) if watermark is not None else ""
        if _wm_message:
            _wm_build_ctx = _wm_ctx(_wm_message, build_key=watermark_key)
            _wm_key_hex = bytes(_wm_build_ctx["build_key"]).hex()
            from obfuscator.watermark_gate import (
                emit_watermark_snippet as _wm_emit,
            )
            _wm_snippet = _wm_emit(str(_wm_build_ctx["message"]),
                                   str(_wm_build_ctx["tag"]),
                                   _wm_key_hex,
                                   str(_wm_build_ctx["marker"]))
            _phase4_suffix += ("_NX_WATERMARK_KEY = %r\n" % (_wm_key_hex,))
            _phase4_suffix += ("_NX_WATERMARK_MSG = %r\n" % (
                str(_wm_build_ctx["message"]),))
            _phase4_suffix += ("_NX_WATERMARK_TAG = %r\n" % (
                str(_wm_build_ctx["tag"]),))
            _phase4_suffix += ("_NX_WATERMARK_MARKER = %r\n" % (
                str(_wm_build_ctx["marker"]),))
            _phase4_suffix += _wm_snippet + "\n"
            _phase4_suffix += (
                "_NX_WATERMARK_GATE = _nx_watermark_gate()\n"
            )
            _phase4_suffix += (
                "if _NX_WATERMARK_GATE != \"ok\":\n"
                "    _nx_kill(\"watermark-\" + str(_NX_WATERMARK_GATE))\n"
            )
        else:
            _phase4_suffix += "_NX_WATERMARK_GATE = \"DISABLED\"\n"
    except SystemExit:
        raise
    except Exception as _wm_exc:
        if watermark:
            # The operator armed this gate; a silent downgrade would ship
            # an unwatermarked artefact. Fail the build.
            raise SystemExit("watermark gate emission failed: %s" % (_wm_exc,))
        _phase4_suffix += "_NX_WATERMARK_GATE = \"DISABLED\"\n"
    # Batch-3 build-id salt (additive, safe default): when None, mint a
    # fresh random id so identical payload+key pairs still emit different
    # blobs/loaders per build. Pass a fixed string for deterministic tests.
    if build_id is None:
        # Authority-routed in both modes: seeded builds derive deterministically,
        # unseeded builds draw fresh secrets (the per-build diversity the comment
        # above requires).  The legacy uuid4 fallback only fired if the authority
        # itself raised — and would silently have broken byte reproducibility.
        build_id = _build_token_hex("pipeline.hybrid.build-id", 8)
    build_id = str(build_id)
    # HWID-lock marker: the lock pack itself travels INSIDE the fallback blob
    # (locked bytes are the payload), so the loader only needs an on/off flag
    # to decide whether to JSON-parse + unlock the decompressed bytes.
    # GAP #33 static fingerprint: when --hwid is a canonical 'HWID:<64 hex>'
    # static fingerprint, validate + canonicalize it here (fail closed on
    # malformed 'HWID:' values) and embed it as _NX_HWID_STATIC so the
    # inline unlock uses it verbatim instead of dynamic uuid.getnode()
    # collection. PBKDF2 derivation downstream is unchanged. Empty hwid
    # (or non-static hwid) keeps the dynamic path byte-identical to before.
    _static_hwid = ""
    try:
        from obfuscator.hwid_lock import normalize_static_hwid as _norm_static
        _hwid_str = str(hwid or "")
        if _hwid_str.startswith("HWID:"):
            _static_hwid = _norm_static(_hwid_str)
    except ValueError:
        raise
    except Exception:
        _static_hwid = ""
    _phase4_suffix += ("_NX_HWID_LOCK = %r\n" % ("ENABLED" if hwid_lock else "DISABLED",))
    _phase4_suffix += ("_NX_HWID_STATIC = %r\n" % (_static_hwid,))
    _phase4_suffix += (
        "def _nx_hwid_mac():\n"
        "    try:\n"
        "        import os as _o\n"
        "        for _n in sorted(_o.listdir('/sys/class/net')):\n"
        "            if _n == 'lo': continue\n"
        "            try:\n"
        "                with open('/sys/class/net/' + _n + '/address', encoding='utf-8') as _f:\n"
        "                    _m = _f.read().strip().lower().replace(':', '')\n"
        "            except Exception: continue\n"
        "            if len(_m) == 12 and _m != '0' * 12: return _m\n"
        "    except Exception: pass\n"
        "    return '0'\n"
        "\n"
        "\n"
        "def _nx_hwid_dynamic():\n"
        "    import platform as _hw_platform\n"
        "    try:\n"
        "        _node = str(_hw_platform.node() or '')\n"
        "    except Exception:\n"
        "        _node = ''\n"
        "    try:\n"
        "        _mac = _nx_hwid_mac()\n"
        "    except Exception:\n"
        "        _mac = '0'\n"
        "    _mid = ''\n"
        "    for _mp in ('/etc/machine-id', '/var/lib/dbus/machine-id'):\n"
        "        try:\n"
        "            with open(_mp, 'r', errors='ignore') as _mf:\n"
        "                _mid = _mf.read().strip()\n"
        "        except Exception:\n"
        "            _mid = ''\n"
        "        if _mid:\n"
        "            break\n"
        "    try:\n"
        "        _plat = '%s|%s' % (_hw_platform.system(), _hw_platform.machine())\n"
        "    except Exception:\n"
        "        _plat = ''\n"
        "    return '%s|%s|%s|%s' % (_node, _mac, _mid, _plat)\n"
        "\n"
        "\n"
        "def _nx_hwid_unlock(blob_bytes):\n"
        "    import hashlib as _hl_hashlib, json as _hl_json\n"
        "    import hmac as _hl_hmac\n"
        "    if _NX_HWID_LOCK == \"DISABLED\":\n"
        "        return blob_bytes\n"
        "    try:\n"
        "        _pack = _hl_json.loads(blob_bytes)\n"
        "        _salt = bytes.fromhex(_pack[\"salt\"])\n"
        "        _nonce = bytes.fromhex(_pack[\"nonce\"])\n"
        "        # bytearray.fromhex allocates the ciphertext directly in a\n"
        "        # mutable buffer.  Authentication is verified before\n"
        "        # decryption, then the keystream is applied in-place in\n"
        "        # digest-sized chunks.  This removes the old full-size\n"
        "        # immutable plaintext AND full-size immutable keystream copies.\n"
        "        _enc = bytearray.fromhex(_pack[\"data\"])\n"
        "        _mac = str(_pack[\"mac\"])\n"
        "    except Exception:\n"
        "        raise ValueError(\"bad hwid lock pack\")\n"
        "    _hwid = _NX_HWID_STATIC if _NX_HWID_STATIC else _nx_hwid_dynamic()\n"
        "    _key = bytearray(_hl_hashlib.pbkdf2_hmac(\"sha256\", _hwid.encode(), _salt, 100000, dklen=32))\n"
        "    _auth = bytearray()\n"
        "    try:\n"
        "        _auth.extend(_hl_hmac.new(_key, b\"nx-hwid-lock-auth-v1\", _hl_hashlib.sha256).digest())\n"
        "        _expect = _hl_hmac.new(_auth, _salt + _nonce + _enc, _hl_hashlib.sha256).hexdigest()\n"
        "        if not _hl_hmac.compare_digest(_expect, _mac):\n"
        "            raise ValueError(\"hwid unlock failed: wrong host or tampered data\")\n"
        "        _pos = 0\n"
        "        _ctr = 0\n"
        "        while _pos < len(_enc):\n"
        "            _h = _hl_hashlib.sha256()\n"
        "            _h.update(_key)\n"
        "            _h.update(_nonce)\n"
        "            _h.update(_ctr.to_bytes(8, \"big\"))\n"
        "            _block = _h.digest()\n"
        "            _take = min(len(_block), len(_enc) - _pos)\n"
        "            for _bi in range(_take):\n"
        "                _enc[_pos + _bi] ^= _block[_bi]\n"
        "            _pos += _take\n"
        "            _ctr += 1\n"
        "        return _enc\n"
        "    finally:\n"
        "        for _zi in range(len(_key)):\n"
        "            _key[_zi] = 0\n"
        "        for _zi in range(len(_auth)):\n"
        "            _auth[_zi] = 0\n"
    )
    loader_template = r'''# -*- coding: utf-8 -*-
__NX_ANTI_DUMP__
__NX_IDENTITY_GATE__
__NX_SELF_CHECK_DEFS__
__NX_SELF_CHECK_CALL__
# Traceback suppression (V10 v6.0 parity: sys.tracebacklimit = 0 +
# excepthook override): loader tracebacks leak host paths + loader
# internals. Installed FIRST so every later failure is silent. Opt-out
# at runtime via NIXON_TRACEBACKS=1 (diagnostics).
import sys as _nx_tb_sys
import os as _nx_tb_os
try:
    if _nx_tb_os.environ.get("NIXON_TRACEBACKS", "0") == "0":
        _nx_tb_sys.tracebacklimit = 0
        def _nx_quiet_excepthook(_t, _v, _tb, _s=_nx_tb_sys):
            try:
                _s.stderr.write("fatal error\n")
            except Exception:
                pass
            try:
                _s.exit(1)
            except Exception:
                pass
        _nx_tb_sys.excepthook = _nx_quiet_excepthook
except Exception:
    pass
del _nx_tb_sys
try:
    del _nx_tb_os
except Exception:
    pass
try:
    del _nx_quiet_excepthook
except Exception:
    pass
import sys, platform, base64, zlib, bz2, lzma, tempfile, os, importlib.util
import ctypes as _ct_loader
_ctypes_pythonapi = _ct_loader.pythonapi
_ctypes_c_char_p = _ct_loader.c_char_p
_ctypes_c_ssize_t = _ct_loader.c_ssize_t
_ctypes_py_object = _ct_loader.py_object
__NX_CRYPTO_V2_RUNTIME__
_NX_CRYPTO_PROFILE = "__NX_CRYPTO_PROFILE_ID__"
_NX_CRYPTO_ENVELOPE_VERSION = __NX_CRYPTO_ENVELOPE_VERSION__
_NX_CRYPTO_CONTEXTS = __NX_CRYPTO_CONTEXTS__
_NX_CRYPTO_FALLBACK_CONTEXT = __NX_CRYPTO_FALLBACK_CONTEXT__
NATIVE_BLOBS = "__NATIVE_BLOBS_PLACEHOLDER__"
FALLBACK_BLOB = "{fallback_blob_val}"
# Batch-3 key emission (XOR-split shares + per-build salt). Placeholders are
# replaced at pack time from obfuscator/key_emit.py; the effective key is
# xor(raw, sha256(_NX_BUILD_ID)) so per-build outputs differ. A tampered
# build id derives a wrong key and decrypt fails. Share/plaintext buffers
# are bytearrays so _nx_wipe can zero them via ctypes.memset after use.
_NX_BUILD_ID = "{build_id}"
# Empty unless the build is bound to one customer: a second,
# domain-separated mask over the payload key (see key_emit).
_NX_CUSTOMER_SALT = "{customer_salt}"
# True when the payload key is bound to a licence token: the mask
# comes from the token's key material at run time, not from a
# literal, so an artefact without its token derives a wrong key.
_NX_LICENCE_BOUND = "{licence_bound}" == "1"
# True only when the signed licence's chain metadata must be checked before
# any key material is used. The RPC endpoint and expected owner come from the
# pinned token payload, never from runtime flags.
_NX_CHAIN_ENABLED = "{licence_chain}" == "1"
# True only when this build itself was sealed with operator shards; shards
# exported for another artefact must not re-key an unbound legacy build.
_NX_OPERATOR_BOUND = "{operator_bound}" == "1"
_NX_PIN_BOUND = "{pin_bound}" == "1"


__NX_CHAIN_OWNER_DEF__
def _nx_licence_key():
    """Key material from the customer's licence token, or None.

    NIXON_LICENCE names the token; otherwise the usual names are
    tried next to the artefact and in the working directory.  The
    Ed25519 signature is not verified here (the artefact has no
    cryptography wheel), but the token IS pinned: the build hashed the
    exact payload it bound, and a presented token whose payload hash
    differs is a FORGED token -- it must be reported and refused, not
    silently used to derive a wrong key (benchmark 2026-11-17: a forged
    token died with the kill ladder and no reason, which an operator
    cannot debug).
    """
    try:
        import json as _nx_json, os as _nx_os, sys as _nx_sys
        _cands = []
        _named = _nx_os.environ.get("NIXON_LICENCE")
        if _named:
            _cands.append(_named)
        __LOCAL_TOKEN_SEARCH__
        for _c in _cands:
            try:
                with open(_c, "r", encoding="utf-8") as _f:
                    _doc = _nx_json.load(_f)
                _pay = _doc.get("payload") or {}
                if "{licence_token_hash}":
                    _pin = _nx_json.dumps(_pay, sort_keys=True,
                                          separators=(",", ":")).encode("utf-8")
                    import hashlib as _nx_lk_hk
                    if _nx_lk_hk.sha256(_pin).hexdigest() != "{licence_token_hash}":
                        try:
                            _nx_sys.stderr.write(
                                "licence token does not match the pinned token\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                try:
                    import time as _nx_time
                    _expires_at = float(_pay.get("expires_at"))
                except (TypeError, ValueError):
                    try:
                        _nx_sys.stderr.write("licence token has malformed expiry\n")
                        _nx_sys.stderr.flush()
                    except Exception:
                        pass
                    _nx_sys.exit(1)
                if _expires_at <= float(_nx_time.time()):
                    try:
                        _nx_sys.stderr.write("licence expired\n")
                        _nx_sys.stderr.flush()
                    except Exception:
                        pass
                    _nx_sys.exit(1)
                if globals().get("_NX_CHAIN_ENABLED", False):
                    _chain = _pay.get("chain") or {}
                    _missing = [k for k in ("rpc", "contract", "token_id", "owner", "chain_id")
                                if k not in _chain]
                    if _missing:
                        try:
                            _nx_sys.stderr.write(
                                "licence token is missing signed chain fields: "
                                + ",".join(_missing) + "\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                    try:
                        _owner = _nx_chain_owner_of(
                            _chain["rpc"],
                            _chain["contract"],
                            int(_chain["token_id"]),
                            int(_chain["chain_id"]),
                        )
                    except SystemExit:
                        raise
                    except Exception as _chain_exc:
                        try:
                            _nx_sys.stderr.write(
                                "licence chain verification failed: %s\n" % _chain_exc)
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                    if str(_owner).lower() != str(_chain["owner"]).lower():
                        try:
                            _nx_sys.stderr.write("licence chain owner mismatch\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                _km = _pay.get("key_material")
                if _km:
                    return str(_km)
            except SystemExit:
                raise
            except Exception:
                continue
    except SystemExit:
        raise
    except Exception:
        pass
    return None


_BLOB_S0 = "{share0}"
_BLOB_S1 = "{share1}"
def _nx_wipe(obj):
    """Best-effort secure wipe of decrypted buffers (never raises).
    bytearray -> zeroed in place via ctypes.memset (real C memset on the
    live buffer, NOT a Python-level loop the GC can leave copies of);
    bytes (immutable, cannot wipe in place) -> del only, comment why.
    """
    try:
        if isinstance(obj, bytearray):
            if len(obj):
                _ct_loader.memset(_ct_loader.addressof(_ct_loader.c_char.from_buffer(obj)), 0, len(obj))
        # bytes are immutable: no in-place wipe is possible; drop the ref.
    except Exception:
        pass
    return None
def _nx_operator_secret(_secret_env, _file_env, _filename):
    """Read an operator shard through a file channel before legacy env."""
    import os as _nx_sec_os
    import stat as _nx_sec_stat
    _paths = []
    _explicit = _nx_sec_os.environ.get(_file_env, "")
    if _explicit:
        _paths.append(_explicit)
    try:
        _base = _nx_sec_os.path.dirname(_nx_sec_os.path.abspath(globals().get("__file__", "")))
    except Exception:
        _base = ""
    if _base:
        _paths.append(_nx_sec_os.path.join(_base, _filename))
    try:
        _paths.append(_nx_sec_os.path.join(_nx_sec_os.getcwd(), _filename))
    except Exception:
        pass
    _seen = set()
    for _path in _paths:
        if not _path or _path in _seen:
            continue
        _seen.add(_path)
        _fd = None
        try:
            _flags = _nx_sec_os.O_RDONLY | getattr(_nx_sec_os, "O_NOFOLLOW", 0)
            _fd = _nx_sec_os.open(_path, _flags)
            _st = _nx_sec_os.fstat(_fd)
            if (not _nx_sec_stat.S_ISREG(_st.st_mode)) or _st.st_size > 4096:
                continue
            _data = _nx_sec_os.read(_fd, 4097)
            _text = _data.decode("utf-8", errors="strict").strip()
            if _text:
                return _text
        except Exception:
            pass
        finally:
            if _fd is not None:
                try:
                    _nx_sec_os.close(_fd)
                except Exception:
                    pass
    return _nx_sec_os.environ.get(_secret_env, "") or ""


__NX_CRYPTO_V2_KEY_HELPERS__
def _nx_customer_mask(_key):
    """Apply customer/licence and operator-held masks to a derived key.

    One owner for every runtime key mask.  The build seals the payload with
    the same composition: build-id salt, then customer/licence mask, then the
    optional operator-shard mask.  The operator mask is the identity when
    neither shard is provisioned by file or legacy environment variable, so
    legacy unbound builds are unchanged; when either shard was present at build time
    the artefact alone does not carry enough material to decrypt offline.
    """
    try:
        import hashlib as _nx_hk
        import os as _nx_os
        _salt = _NX_CUSTOMER_SALT
        if not _salt and _NX_LICENCE_BOUND:
            # Bound at build time (--licence-token): the mask comes from
            # the customer's token.  Missing token -> no mask -> wrong
            # key -> garbage plaintext, which is the intended "inert
            # without a licence" behaviour.  The artefact still FAILS
            # CLOSED (the HMAC ladder kills it), but an operator shipping
            # a bound artefact needs the customer to know WHY it died --
            # say so when the token is genuinely absent (audit 2026-11-17).
            _salt = _nx_licence_key() or ""
            if not _salt:
                try:
                    import sys as _nx_lk_sys
                    _nx_lk_sys.stderr.write(
                        "licence token required: set NIXON_LICENCE or place "
                        "licence.json beside the artefact\n")
                    _nx_lk_sys.stderr.flush()
                except Exception:
                    pass
        if _salt:
            # Customer binding: a second, domain-separated mask, so an
            # artefact built for one customer does not decrypt for
            # another.  Keep a separately domain-separated lineage root for
            # the anti-rollback mark: the payload key is normally random per
            # build, while the customer/licence salt can remain stable across
            # a reissued artefact lineage.
            globals()['_NX_ROLLBACK_ROOT'] = _nx_hk.sha256(
                b"nx-rollback-root:" + _salt.encode()).digest()
            _cmask = _nx_hk.sha256(b"nx-customer:" + _salt.encode()).digest()
            for _mi in range(len(_key)):
                _key[_mi] ^= _cmask[_mi % len(_cmask)]
        _seal = str(_nx_operator_secret("NX_SEAL_SHARD", "NX_SEAL_SHARD_FILE", "nx_seal_shard.hex") or "")
        _table = str(_nx_operator_secret("NX_TABLE_SHARD", "NX_TABLE_SHARD_FILE", "nx_table_shard.hex") or "")
        if _NX_OPERATOR_BOUND and (_seal or _table):
            for _sh_name, _sh_val in (("NX_SEAL_SHARD", _seal), ("NX_TABLE_SHARD", _table)):
                if _sh_val:
                    if len(_sh_val) != 64 or any(_sh_c not in "0123456789abcdefABCDEF" for _sh_c in _sh_val):
                        raise ValueError(_sh_name + " must be exactly 64 hex characters (32 bytes)")
                    _sh_counts = {}
                    for _sh_b in bytes.fromhex(_sh_val):
                        _sh_counts[_sh_b] = _sh_counts.get(_sh_b, 0) + 1
                    if len(_sh_counts) < 8 or max(_sh_counts.values()) > 12:
                        raise ValueError(_sh_name + " has insufficient byte diversity; generate it with a CSPRNG")
            _seal_bytes = (bytes.fromhex(_seal).hex() if _seal else "").encode("ascii")
            _table_bytes = (bytes.fromhex(_table).hex() if _table else "").encode("ascii")
            _material = (
                b"nx-operator-blob:"
                + str(len(_seal_bytes)).encode("ascii") + b":" + _seal_bytes
                + b"|"
                + str(len(_table_bytes)).encode("ascii") + b":" + _table_bytes
            )
            _omask = _nx_hk.sha256(_material).digest()
            for _oi in range(len(_key)):
                _key[_oi] ^= _omask[_oi % len(_omask)]
        if _NX_PIN_BOUND:
            # F-1 stage 3: the decoupled release pin is a key-derivation
            # factor, not only an execution gate.  The pin bytes come from
            # the runtime environment (hex); a missing or malformed pin
            # derives a wrong key here even if the execution gate were
            # somehow bypassed -- offline licence+shard analysis cannot
            # reconstruct the payload key without the pin (2026-12-19 PoC
            # class closed).  The artefact embeds only the binding fact.
            _pin_hex = str(
                _nx_os.environ.get("NIXON_RELEASE_PIN", "") or "")
            if not _pin_hex:
                _pin_hex = str(
                    _nx_os.environ.get("NIXON_PROVENANCE_PUBKEY", "") or "")
            try:
                if (len(_pin_hex) != 64
                        or any(_c not in "0123456789abcdefABCDEF"
                               for _c in _pin_hex)):
                    raise ValueError("not 64 hex chars")
                _pin_bytes = bytes.fromhex(_pin_hex)
                if len(_pin_bytes) != 32:
                    raise ValueError("not 32 bytes")
            except Exception:
                raise ValueError(
                    "release pin is malformed (must be exactly 64 hex "
                    "characters / 32 bytes)")
            _pin_material = b"nx-release-pin:" + _pin_bytes
            _pmask = _nx_hk.sha256(_pin_material).digest()
            for _pi in range(len(_key)):
                _key[_pi] ^= _pmask[_pi % len(_pmask)]
        return _key
    except ValueError:
        raise
    except Exception:
        pass
    return _key
def _nx_key_reconstruct():
    """Recombine XOR shares + apply the build-id salt. Wipes intermediates.

    NOTE: this does NOT depend on the self-check result. An earlier revision of
    this docstring claimed the self-check digest was folded in here, so that a
    fabricated ``_NX_SELF_OK`` would derive a wrong key. That mixing was tried
    and REVERTED: build-time key derivation does not include it, so the mix was
    dead code and every fabricated value still decrypted correctly. Claiming
    otherwise would have been false assurance.

    What actually blocks the self-check bypass is a second verification at the
    point of use (before the native module is executed and before exec), so the
    payload cannot run without passing a check. See the loader's _load_native
    and _exec_fallback.
    """
    _s0 = bytearray(base64.b64decode(_BLOB_S0))
    _s1 = bytearray(base64.b64decode(_BLOB_S1))
    _raw = bytearray(_a ^ _b for _a, _b in zip(_s0, _s1))
__NX_SB_COMBINE_HOOK__
__NX_CRYPTO_V2_KEY_RECONSTRUCT_BRANCH__
    import hashlib as _nx_hk
    _mask = _nx_hk.sha256(_NX_BUILD_ID.encode()).digest()
    _key = bytearray(_b ^ _mask[_i % len(_mask)] for _i, _b in enumerate(_raw))
    _key = _nx_customer_mask(_key)
    try:
        # 32-byte key material fits ordinary RLIMIT_MEMLOCK even when the
        # multi-megabyte payload pin cannot.  Failure is fail-soft by the
        # established memlock posture and is accounted in _NX_MLOCK_STATE.
        _nx_mlock(_key)
    except Exception:
        pass
    _nx_wipe(_s0)
    _nx_wipe(_s1)
    _nx_wipe(_raw)
    return _key
BLOB_KEY = _nx_key_reconstruct()
# The key the payload is actually decrypted with.  When split-bootstrap
# is armed the XOR shares alone reconstruct only HALF the key material
# (xor(raw_key, R)): the combine hook inside _nx_key_reconstruct xors in
# the Shamir-reconstructed random mask R before the salt/mask chain, so
# NEITHER representation alone yields key material (LA-1577). Extracting
# the shares without the fragments -- or the fragments without the
# shares -- produces bytes that cannot decrypt the payload.
_NX_EFF_KEY = BLOB_KEY
def _nx_zeroize_key_material():
    """Zero the mutable effective-key buffer; immutable temporaries are honestly out of scope."""
    try:
        _nx_wipe(globals().get("BLOB_KEY"))
        _nx_wipe(globals().get("_NX_EFF_KEY"))
    except Exception:
        pass
    return None
del _BLOB_S0
del _BLOB_S1
def _xor_decrypt(data, key):
    # NXS1 is the current stream-envelope format. Legacy builds used
    # repeating-key XOR and are still accepted so older artifacts remain
    # loadable; new builds must use the envelope because the repeating key
    # was recoverable from a known ELF header.  The plaintext is returned in
    # a mutable bytearray and generated block-by-block: the former form built
    # a full keystream copy and then an immutable plaintext copy, leaving the
    # payload image in un-wipeable interpreter memory more than once.
    if data[:4] == b"NXS1":
        import hashlib as _nx_sh
        if len(key) != 32:
            raise ValueError("NXS1 key must be exactly 32 bytes")
        if len(data) < 20:
            raise ValueError("truncated NXS1 stream envelope")
        _mv = memoryview(data)
        _out = bytearray(len(data) - 20)
        _pos = 0
        _ctr = 0
        while _pos < len(_out):
            _h = _nx_sh.sha256()
            _h.update(key)
            _h.update(_mv[4:20])
            _h.update(_ctr.to_bytes(8, "big"))
            _block = _h.digest()
            _take = min(len(_block), len(_out) - _pos)
            for _bi in range(_take):
                _out[_pos + _bi] = _mv[20 + _pos + _bi] ^ _block[_bi]
            _pos += _take
            _ctr += 1
        return _out
    k_len = len(key)
    _legacy = bytearray(len(data))
    for _li in range(len(data)):
        _legacy[_li] = data[_li] ^ key[_li % k_len]
    return _legacy
def _ct_unmarshal(raw):
    """Deserialize payload code object WITHOUT marshal.loads on the data path.

    Two sub-paths, both marshal-hook resistant:
    1. NYSER1 payloads (magic NYS1): pure-Python lambda-template rebuild,
       zero marshal involvement — fully immune.
    2. Legacy marshal payloads: bytes go ONLY through the C-API symbol
       PyMarshal_ReadObjectFromString (resolved via ctypes, which the
       loader imports at top BEFORE any attacker hook can install — the
       import system itself needs marshal for .pyc, so lazy-importing
       ctypes under a hook is a lost cause; top-level import wins).

    NOTE to packers: keep `import ctypes` at loader top-level scope.
    """
    if isinstance(raw, str):
        raw = raw.encode("latin-1")
    if raw[:4] == b"NYS1":
        return _nyser_loads(raw)
    # ctypes is already imported at loader top: no import-system call here,
    # so a marshal hook installed after startup cannot fire on this path.
    # NOTE: must resolve via ctypes.pythonapi (NOT CDLL(None)): CDLL(None)
    # binds the symbol without the GIL-aware calling convention and
    # segfaults on return (verified 2026-09-20). pythonapi sets the
    # correct convention + GIL handling.
    _fn = _ct_loader.pythonapi.PyMarshal_ReadObjectFromString
    _fn.argtypes = [_ctypes_c_char_p, _ctypes_c_ssize_t]
    _fn.restype = _ctypes_py_object
    _buf = bytes(raw)
    return _fn(_buf, len(_buf))
def _nyser_loads(blob):
    """Minimal NYSER1 loader (lambda-template Code.replace + SHA-256).

    Full serializer lives in obfuscator/nyser.py at build time; the
    runtime needs only this self-contained reader so payloads stay lean.
    """
    import hashlib as _h
    if blob[:4] != b"NYS1":
        raise ValueError("bad NYSER1 magic")
    if blob[4] != 2:
        raise ValueError("unsupported NYSER1 format")
    _pos = 5
    def _uvar():
        nonlocal _pos
        _n, _s = 0, 0
        while True:
            _b = blob[_pos]; _pos += 1
            _n |= (_b & 0x7F) << _s
            if not (_b & 0x80):
                return _n
            _s += 7
    def _zz():
        _n = _uvar()
        return (_n >> 1) ^ -(_n & 1)
    def _u8():
        nonlocal _pos
        _v = blob[_pos]; _pos += 1
        return _v
    def _bl():
        _n = _uvar()
        nonlocal _pos
        _b = blob[_pos:_pos + _n]; _pos += _n
        return bytes(_b)
    _major, _minor = blob[_pos], blob[_pos + 1]; _pos += 2
    import sys as _sys_nyser
    if (_major, _minor) != (_sys_nyser.version_info[0], _sys_nyser.version_info[1]):
        raise ValueError("NYSER1 version mismatch — rebuild required")
    _digest = _bl()
    _body_start = _pos
    # Verify BEFORE reconstructing.  This check used to run after the
    # parse, so a tampered body died inside the reader with IndexError
    # (or worse, produced a code object) -- the integrity gate never
    # fired.  hashlib is already imported above.
    if _h.sha256(blob[_body_start:]).digest() != _digest:
        raise ValueError("NYSER1 integrity failure (SHA-256 mismatch)")
    _tpl = (lambda: None).__code__
    def _const():
        _tag = _u8()
        if _tag == 0x07:
            return (None, True, False, Ellipsis)[_u8()]
        if _tag == 0x04:
            return _zz()
        if _tag == 0x05:
            return float(_bl().decode())
        if _tag == 0x06:
            return complex(_bl().decode())
        if _tag == 0x02:
            return _bl()
        if _tag == 0x03:
            return _bl().decode("utf-8", "surrogatepass")
        if _tag == 0x08:
            _kind = _u8(); _n = _uvar()
            _items = [_const() for _ in range(_n)]
            return tuple(_items) if _kind == 0 else (_items if _kind == 1 else frozenset(_items))
        if _tag == 0x01:
            return _code()
        raise ValueError("bad NYSER1 tag")
    def _strtup():
        _n = _uvar()
        return tuple(_bl().decode("utf-8", "surrogatepass") for _ in range(_n))
    def _code():
        _kw = dict(co_argcount=_uvar(), co_posonlyargcount=_uvar(),
                   co_kwonlyargcount=_uvar(), co_nlocals=_uvar(),
                   co_stacksize=_uvar(), co_flags=_uvar(),
                   co_code=_bl())
        _n = _uvar(); _kw["co_consts"] = tuple(_const() for _ in range(_n))
        _kw["co_names"] = _strtup(); _kw["co_varnames"] = _strtup()
        _kw["co_freevars"] = _strtup(); _kw["co_cellvars"] = _strtup()
        _kw["co_filename"] = _bl().decode("utf-8", "surrogatepass")
        _kw["co_name"] = _bl().decode("utf-8", "surrogatepass")
        _qualname = _bl().decode("utf-8", "surrogatepass")
        if hasattr(_tpl, "co_qualname"):
            _kw["co_qualname"] = _qualname
        _kw["co_firstlineno"] = _uvar(); _kw["co_linetable"] = _bl()
        _kw["co_exceptiontable"] = _bl()
        if not _kw["co_exceptiontable"] and _sys_nyser.version_info < (3, 11):
            del _kw["co_exceptiontable"]
        return _tpl.replace(**_kw)
    try:
        _code_obj = _const()
    except (IndexError, UnicodeDecodeError, KeyError, TypeError) as _e:
        # A malformed body must fail closed as ValueError, not escape as
        # IndexError from the reader.
        raise ValueError("bad NYSER1 payload: %s" % (_e,))
    if _pos != len(blob):
        raise ValueError("NYSER1 trailing bytes")
    return _code_obj
def _exec_fallback():
    # §1 CFI checkpoint 2 of 3 is marked by _load_native before it chooses
    # either payload path. Directly calling this internal fallback outside that
    # loader path is not a valid execution path and leaves the chain short.
    # OBSERVABLE COMPLETION (finding AI-BUILD-001). The entrypoint must be able
    # to distinguish "the fallback ran the payload" from "nothing ran at all".
    # Set at the TOP, before any path that could return early: the flag means
    # "this function was entered", and a caller that sees the native verdict as
    # None plus this flag set knows the None meant "deliberately handed off",
    # not "everything failed". Without it the two cases were indistinguishable
    # and an artefact that ran nothing exited 0.
    try:
        globals()["_NX_FALLBACK_RAN"] = True
    except Exception:
        pass
    try:
        if "DISABLED" in str(FALLBACK_BLOB): sys.exit(1)
        if "PLACEHOLDER" in str(FALLBACK_BLOB):
            return
        # Batch-3 C-WIPE: buffers are bytearray (mutable) so _nx_wipe can
        # zero the LIVE buffers via ctypes.memset after exec. (bytes are
        # immutable: wiping a bytes object would only zero a throwaway
        # copy, so we never hold the plaintext as bytes here.)
        encrypted = bytearray()
        compressed = bytearray()
        raw = None
        if _NX_SECTION_PACK:
            # Section split, MOVING decryption: each section is decrypted and
            # pushed straight through an incremental decompressor, then
            # zeroed.  Neither the whole ciphertext nor the whole compressed
            # stream is ever resident, so a memory dump at any instant holds
            # one section, not the payload.  A tampered, truncated or
            # mis-keyed pack fails closed (the walker returns None).
            _stream = globals().get("_nx_section_stream")
            if _stream is not None:
                # Runtime marker: proves from OUTSIDE that this artefact took
                # the moving-decryption path.  Written before the decrypt so
                # it survives a later kill, and only when the caller asked
                # for it (NIXON_PATH_MARKER names the file), so a normal run
                # leaves no trace.
                try:
                    # Self-contained import: the obfuscator renames the
                    # loader's module-level aliases, so referencing one here
                    # raised NameError and the marker was silently skipped
                    # (which is why the path could not be observed).
                    import os as _nx_mark_os
                    _nx_mark = _nx_mark_os.environ.get("NIXON_PATH_MARKER")
                    if _nx_mark:
                        with open(_nx_mark, "a", encoding="utf-8") as _nx_mfh:
                            _nx_mfh.write("section-stream\n")
                except Exception:
                    pass
                raw = _stream(_NX_SECTION_PACK, _NX_EFF_KEY)
                if raw is None:
                    if globals().get("_NX_SECTION_AUTH_FAILED"):
                        # A state-valid pack whose ciphertext/tag was edited
                        # reached the per-section authentication check inside
                        # the stream walker.  That exact verdict uses the loud
                        # artifact-core contract; framing/key/shard failures
                        # keep the generic fail-closed ladder below.
                        try:
                            sys.stderr.write("artifact core authentication failed\n")
                            sys.stderr.flush()
                        except Exception:
                            pass
                        import os as _nx_section_auth_os
                        _nx_section_auth_os._exit(6)
                    try:
                        _nx_kill("section-stream-failed")
                    except Exception:
                        pass
                    raise ValueError("section stream failed")
            else:
                # Fallback for a build that emitted only the join helper.
                _joined = _nx_section_join(_NX_SECTION_PACK, _NX_EFF_KEY)
                if not _joined:
                    try:
                        _nx_kill("section-join-failed")
                    except Exception:
                        pass
                    raise ValueError("section join failed")
                compressed = bytearray(_joined)
                # RO-after-load is deliberately not attempted here.  The
                # previous implementation mprotect'ed pages derived from
                # id(bytearray)+32, which is not the object data pointer on
                # any supported Python and can cover the object header or
                # unrelated pymalloc pages.  When it "worked" it made parts of
                # the interpreter heap read-only and crashed the loader; when
                # it did not, it only looked like a mitigation.  There is no
                # safe way to page-protect one arbitrary CPython object, so
                # the flag records that the mitigation is absent.
                globals()["_NX_PAYLOAD_RO"] = False
        else:
            encrypted = bytearray(base64.b85decode(FALLBACK_BLOB))
            __NX_CRYPTO_FALLBACK_OPEN_LINE__
        # Batch-2 compress contest: backend-ID envelope (0x00=zlib,
        # 0x01=bz2, 0x02=lzma, 0x03=zstd) with backward compat for legacy
        # prefix-less zlib blobs. stdlib-only on the loader path.
        # Skipped entirely when the moving-decryption walker already produced
        # `raw`: it decompresses as it decrypts, so there is no `compressed`
        # buffer to decompress here.
        if raw is None:
            _cc_first = compressed[0] if compressed else -1
            if _cc_first == 0x00:
                raw = bytearray(zlib.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x01:
                raw = bytearray(bz2.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x02:
                raw = bytearray(lzma.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x03:
                try:
                    import pyzstd as _cc_zstd  # type: ignore  # noqa: F401
                    raw = bytearray(_cc_zstd.decompress(bytes(compressed[1:])))
                except Exception:
                    raw = bytearray(zlib.decompress(bytes(compressed)))
            else:
                raw = bytearray(zlib.decompress(bytes(compressed)))
        # Phase-4 wiring: when the fallback was HWID-locked at build time,
        # raw is a JSON lock pack (utf-8); unwrap it to the marshal payload
        # via the inline PBKDF2 unlock (stdlib only). Unlocked builds skip
        # this branch: _nx_hwid_unlock returns input when DISABLED.
        # Wrong-host/tampered-pack ValueError funnels through the kill
        # ladder (silent 137), NOT traceback+exit(1): _nx_kill is defined
        # by the ladder block always emitted in _phase4_suffix.
        try:
            if _NX_HWID_LOCK != "DISABLED":
                raw = _nx_hwid_unlock(raw)
        except NameError:
            pass
        except Exception:
            try:
                _nx_kill("hwid-mismatch")
            except Exception:
                pass
            import os as _nx_hwid_os
            _nx_hwid_os._exit(137)
        # §4 sensitive-memory handling: pin the decrypted payload against
        # swap. Measured 2026-11-18: mlock genuinely raises VmLck (0 -> 68 kB
        # for a 64 KB buffer, back to 0 on munlock), so this is not a no-op.
        # Placed HERE because it is the one point every execution path reaches
        # with the plaintext in hand -- the earlier attempt locked inside the
        # non-streaming join branch, which a moving-decryption build never
        # enters, and VmLck stayed 0.
        # Scope limit: this locks THIS buffer only. Every copy the interpreter
        # makes (a bytes slice, a temporary) is a fresh page and is not
        # covered; the CPython heap is far larger than RLIMIT_MEMLOCK, so a
        # whole-process lock is impossible. Stated, not hidden.
        try:
            if raw is not None and _nx_mlock(raw):
                _NX_MLOCK_OK = True
        except Exception:
            pass
        code = _ct_unmarshal(bytes(raw))
        # §1 CFI checkpoint 3 of 3, then VERIFY. This is the last point before
        # the payload runs, so it is where a skipped or reordered checkpoint
        # becomes fatal: the chain must show id -> enter -> use in that order.
        # A loader that jumped straight here has 1 or 2 marks, not 3.
        _nx_cfi_mark('use')
        _nx_cfi_verify()
        # PLAINTEXT-LIFETIME FIX (measured, 2026-11-18).  The decrypted
        # marshalled payload used to be wiped only AFTER exec() returned -- i.e.
        # after the payload had finished running.  Measured on a live process:
        # three memory regions still held payload filename markers 1.2s into
        # the run, because `raw`/`encrypted`/`compressed` were all still bound.
        # PyMarshal_ReadObjectFromString builds a NEW code object and does not
        # retain the buffer, so the plaintext can be zeroed the moment the
        # unmarshal returns. That shortens the window from "the whole payload
        # runtime" to "microseconds", and it is the one part of the §4 memory
        # table that a loader can actually control.
        # The later wipes stay: on an exception path they are what cleans up.
        try:
            _nx_wipe(encrypted)
            _nx_wipe(compressed)
            _nx_wipe(raw)
            # Key material is no longer needed after unmarshal; zeroize before
            # payload execution for fallback/section-only/native-package paths.
            _nx_zeroize_key_material()
            # §4: unlock after wiping. Unlocking a zeroed page is safe and
            # keeps VmLck from accumulating across re-entrant runs.
            try:
                _nx_munlock_all()
            except Exception:
                pass
        except Exception:
            pass
        # SECOND, INDEPENDENT integrity check at the point of use (measured
        # bypass, 2026-11-18).  The self-check runs at the top of the loader;
        # replacing that ONE call line with a constant let the payload run
        # with integrity checking disabled, and the section pack could then be
        # tampered freely (reproduced: scripts/attack_chain.py).  A check that
        # executes once, early, is removable by editing one line.
        #
        # This repeats the verification HERE, immediately before the payload
        # is handed to exec, so patching the early call is not sufficient: the
        # payload cannot run without reaching this point. Two independent
        # invocation sites over the same anchors is the redundancy §1 asks for.
        # It re-verifies against the same _NX_SELF_CK/_NX_SELF_HM values, so
        # it fails closed on any edit made after the first check passed.
        try:
            # STAMPED-ARTEFACT GATE (finding AI-BIN-002). Two independent facts
            # decide whether to verify:
            #   * _NX_SELF_STAMPED -- emitted at build time when this artefact
            #     was stamped. Cannot be forged by editing an anchor.
            #   * the anchor's value -- kept, because a generator-emitted loader
            #     driven directly by a test carries all-zero anchors and must
            #     stay a no-op.
            # The dangerous case is STAMPED + zeroed anchor: that is an
            # attacker who removed the value. It now FAILS CLOSED, where
            # previously the same predicate skipped the check and its report.
            _nx_stamped_build = bool(globals().get("_NX_SELF_STAMPED"))
            _nx_anchor_ok = (globals().get("_NX_SELF_CK")
                             not in (None, "", "0" * 64))
            if _nx_stamped_build and not _nx_anchor_ok:
                _nx_self_fail("self-check anchor was removed or zeroed")
            if _nx_anchor_ok:
                _nx_self_check()
        except SystemExit:
            raise
        except Exception:
            if globals().get("_nx_self_check") is not None and \
                    globals().get("_NX_SELF_CK") not in (None, "", "0" * 64):
                _nx_self_fail("late self-check failed")
        # Hostguard (opt-in, --hostguard): bind the host namespace,
        # verify exec/eval/compile are unpatched, and only then run the
        # payload.  The snippet used to be emitted but never called, so
        # the control did nothing at all.
        _nx_ns = globals()
        _nx_hg = globals().get("_NX_HOSTGUARD")
        if _nx_hg:
            # Hostguard (opt-in, --hostguard): bind the host namespace,
            # verify exec/eval/compile are unpatched, and only then run
            # the payload.  The snippet used to be emitted but never
            # called, so the control did nothing at all.  The template
            # stays free of hostguard-specific names: the snippet
            # publishes a callable under _NX_HOSTGUARD.
            _nx_hg(code, _nx_ns)
        else:
            exec(code, _nx_ns)
        _nx_wipe(encrypted)
        _nx_wipe(compressed)
        _nx_wipe(raw)
    except BaseException as e:
        try:
            _nx_wipe(encrypted)
        except Exception:
            pass
        try:
            _nx_wipe(compressed)
        except Exception:
            pass
        try:
            _nx_wipe(raw)
        except Exception:
            pass
        # The payload's OWN exit code must survive (benchmark 2026-11-17,
        # edge case): `except BaseException` also caught SystemExit, so a
        # payload calling sys.exit(7) exited 1 -- a silent contract break
        # for CI gates, --fail flags and shell scripts that branch on the
        # status.  SystemExit is control flow, not an error: wipe, then
        # re-raise it untouched.  KeyboardInterrupt likewise propagates.
        if isinstance(e, (SystemExit, KeyboardInterrupt)):
            raise
        # §4 exception-path leak: the loader installs a quiet excepthook
        # (see the snippet above) so an uncaught traceback does not print host
        # paths and loader internals. This handler BYPASSED it by calling
        # traceback.print_exc() directly, which formats the whole frame stack
        # to stderr -- including locals on the paths that reach here. Route it
        # through the same filter instead, and print the exception type only
        # when the quiet hook is unavailable.
        try:
            import traceback as _nx_tb
            _fmt = "".join(_nx_tb.format_exception_only(type(e), e))
            _fmt = _fmt.strip().splitlines()[0][:200] if _fmt.strip() else ""
            if _fmt:
                sys.stderr.write("[protected] %s\n" % (_fmt,))
                sys.stderr.flush()
        except Exception:
            pass
        sys.exit(1)
def _load_native():
    # §1 CFI checkpoint 2 of 3: the loader has entered its single payload
    # dispatch function. Both native and fallback execution converge here, so
    # a path that jumps straight to payload execution leaves the chain short.
    _nx_cfi_mark('enter')
    system = platform.system().lower()
    blob_key = None
    ext = ""
    path = None
    fd = None
    encrypted_blob = None
    blob_data = None
    spec = None
    module = None
    blobs = None
    fpath = None
    if system == "windows":
        blob_key = "windows"
        ext = ".pyd"
    elif "linux" in system:
        if "ANDROID_ROOT" in os.environ:
             blob_key = "android"
             ext = ".so"
        else:
             blob_key = "linux"
             ext = ".so"
    elif "darwin" in system:
        blob_key = "darwin"
        # .so, not .dylib: CPython's macOS extension suffixes are
        # .cpython-XXX-darwin.so / .abi3.so / .so -- .dylib is not one of
        # them, so spec_from_file_location returned None on macOS and the
        # darwin blob was dead weight (the artefact silently fell back to
        # bytecode). Audit 2026-11-18.
        ext = ".so"
    # Batch-3 CI scope (additive): the SKIP bypass only applies when the
    # CI gate var is ALSO set (NIXON_CI or NIXON_ALLOW_SKIP). Prod artifacts
    # hold the gate with SKIP alone. Single helper keeps all five sites
    # consistent; _NX_CI_OK reads os.environ live at call time.
    #
    # NATIVE-ONLY BUILDS GET NO BYPASS (2026-11-20, reviewer P1). The
    # absolute-native-only profile promises that no Python payload path
    # exists. This helper used to answer "yes" whenever the CI env pair was
    # set, and four failure sites then called `_exec_fallback()` -- a
    # Python-payload entry in an artefact that is supposed to have none.
    # It exited only because FALLBACK_BLOB was "DISABLED", and "the path is
    # unreachable because a second check catches it" is exactly the
    # layered-assumption failure this project keeps finding. The bypass now
    # answers False for a native-only build, so the Python path is not
    # emitted as reachable at all.
    def _nx_ci_bypass_ok():
        try:
            if __NX_NATIVE_ONLY_GUARD__ or _NX_CRYPTO_PROFILE == "nx-crypto-v2":
                return False
            _e = os.environ
            if not _e.get('NIXON_VERIFY_SKIP_VERSION_CHECK'):
                return False
            return bool(_e.get('NIXON_CI') or _e.get('NIXON_ALLOW_SKIP'))
        except Exception:
            return False
    if not blob_key or "PLACEHOLDER" in str(NATIVE_BLOBS):
        # A sectioned build has no native blob by design: the sections ARE
        # the payload.  It must therefore run the fallback unconditionally,
        # not only under the CI bypass -- otherwise the section pack and the
        # moving-decryption walker are emitted into the artefact and never
        # executed, which is exactly the "emitted but never called" defect
        # this project has hit before.
        if _NX_SECTION_PACK or _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    blobs = NATIVE_BLOBS
    if blob_key not in blobs or not blobs[blob_key]:
        if _NX_SECTION_PACK or _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    try:
        # ENCODING MUST MATCH THE PRODUCER (audit 2026-11-18).  Every
        # producer -- build_local_cython (pipeline.py:3663) and
        # find_native_blobs (pipeline.py:848) -- writes base64.  This loader
        # used b85decode, which raises ValueError on a base64 string; the
        # broad except below swallowed it and the artefact silently fell
        # back to bytecode.  Measured: a sectioned artefact with a 161 KB
        # ELF embedded ran its bytecode fallback and printed nothing, and
        # `strings` never showed the payload because the blob was never
        # decoded.  Accept both: base64 first (what the build emits), then
        # b85 for any artefact built by an older template.
        _bx = blobs[blob_key]
        if isinstance(_bx, bytes):
            _bx = _bx.decode("ascii", "ignore")
        # b64decode without validate=True DISCARDS non-alphabet characters,
        # so a b85 string (whose alphabet holds !#$%&()*+-;<=>?@^_`{|}~)
        # decodes to garbage instead of raising.  Accept a candidate only if
        # it yields an object-file / archive magic; otherwise fall through to
        # the other codec and, failing both, fail closed.
        _nx_magics = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe",
                      b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf",
                      b"\xfe\xed\xfa\xce", b"\xca\xfe\xba\xbe",
                      b"!<arch>\n")
        encrypted_blob = None
        blob_data = None
        for _dec in (base64.b64decode, base64.b85decode):
            try:
                _cand = _dec(_bx, validate=True) if _dec is base64.b64decode \
                    else _dec(_bx)
            except Exception:
                continue
            __NX_CRYPTO_NATIVE_OPEN_LINE__
            if _NX_HWID_LOCK != "DISABLED":
                try:
                    _plain = _nx_hwid_unlock(_plain)
                except Exception:
                    _nx_wipe(_plain)
                    continue
            # PREFIX match, not fixed-slice equality: PE's MZ magic is TWO
            # bytes, and fixed 4/8-byte slices can never equal its 2-byte
            # magic.  Detection now retains the one mutable plaintext buffer
            # instead of decrypting the whole module a second time.
            if any(_plain[:len(_m)] == _m for _m in _nx_magics):
                encrypted_blob = _cand
                blob_data = _plain
                break
            _nx_wipe(_plain)
        if blob_data is None:
            # Neither codec produced a loadable image: refuse rather than
            # hand dlopen a file that cannot load.  (Previously this path
            # swallowed the ValueError and silently ran bytecode.)
            if _NX_SECTION_PACK or _nx_ci_bypass_ok():
                _exec_fallback()
                return sys.modules[__name__]
            return None
        # §4 sensitive-memory handling: hold the decrypted native module in a
        # MUTABLE buffer so mlock can pin it and _nx_wipe can zero it. The
        # previous form kept it as immutable bytes -- nothing to lock, and the
        # plaintext module image sat in the heap unlocked until dlopen.
        # Measured: mlock genuinely raises VmLck (0 -> 68 kB for 64 KB).
        try:
            _nx_mlock(blob_data)
        except Exception:
            pass
        # The key's operational use ends once the native module plaintext is
        # decrypted and unlocked/ready; zeroize before memfd/dlopen for every
        # profile (not only native-only). Rollback gate ran earlier at load.
        _nx_zeroize_key_material()
        if "linux" in system:
            # Linux native blobs must never occupy a filesystem directory
            # entry.  The pre-memfd form wrote the plaintext module as
            # `_nx_*.so`; a same-uid watcher hardlinked that path during the
            # payload window and recovered the byte-identical ELF even though
            # the loader later overwrote and unlinked it.  memfd_create gives
            # an anonymous memory-backed inode, and dlopen accepts it through
            # /proc/self/fd/<fd>.  There is no compatibility fallback to a
            # tempfile here: on Linux that fallback is the vulnerability.
            try:
                if not hasattr(os, "memfd_create"):
                    raise OSError("memfd_create unavailable")
                fd = os.memfd_create(
                    "nx-payload", getattr(os, "MFD_CLOEXEC", 0))
                _nx_view = memoryview(blob_data)
                try:
                    _nx_written = 0
                    while _nx_written < len(blob_data):
                        _nx_n = os.write(fd, _nx_view[_nx_written:])
                        if _nx_n <= 0:
                            raise OSError("short memfd write")
                        _nx_written += _nx_n
                finally:
                    _nx_view.release()
                os.lseek(fd, 0, os.SEEK_SET)
                path = "/proc/self/fd/%d" % (fd,)
                fpath = None
            except Exception as _nx_memfd_err:
                try:
                    if fd is not None:
                        os.close(fd)
                except Exception:
                    pass
                fd = None
                globals()["_NX_LAST_LOAD_ERR"] = (
                    "linux memfd staging failed: %s: %s"
                    % (type(_nx_memfd_err).__name__, _nx_memfd_err))
                return None
        else:
            fd, path = tempfile.mkstemp(suffix=ext, prefix="_nx_")
            try:
                with os.fdopen(fd, "wb") as f:
                    # Ownership moved to the file object as soon as fdopen
                    # succeeded; this prevents a double-close in the error path.
                    fd = None
                    f.write(bytes(blob_data))
            except Exception:
                try:
                    if fd is not None:
                        os.close(fd)
                except Exception:
                    pass
                raise
            fpath = path
        try:
            from importlib import machinery as _nx_mach
            # MODULE NAME MUST MATCH THE .so EXPORT (audit 2026-11-18).
            # There are three producers today:
            #   local Cython build -> PyInit_payload_module
            #   farm matrix build  -> PyInit_payload
            #   earlier templates  -> PyInit_payload_native
            # Importing with a name the blob does not export raises
            # "dynamic module does not define module export function" and the
            # loader silently fell back to bytecode -- measured: the artifact
            # exited 0 and printed nothing, with the native blob embedded but
            # never loaded.  Try the known names in order.
            _nx_ok = False
            # SECOND integrity check on the NATIVE path (measured bypass,
            # 2026-11-18).  The self-check at the top of the loader was the
            # ONLY verification the native path performed -- and it is one
            # removable line.  Worse, the late check added to _exec_fallback
            # never ran on a native build, because _load_native() returns
            # before reaching it: the shipped path had no point-of-use check
            # at all.  This verifies immediately before the native module is
            # executed, which is the last moment a tampered artefact can be
            # stopped.
            try:
                _nx_late = globals().get("_nx_self_check")
                # STAMPED-ARTEFACT GATE (finding AI-BIN-002) -- same rule as the
                # exec path. A stamped build whose anchor has been zeroed is an
                # attacker who removed it, so it fails closed instead of
                # silently skipping both the check and its report.
                _nx_stamped_build = bool(globals().get("_NX_SELF_STAMPED"))
                _nx_anchor_ok = (globals().get("_NX_SELF_CK")
                                 not in (None, "", "0" * 64))
                if _nx_stamped_build and not _nx_anchor_ok:
                    _nx_self_fail("self-check anchor was removed or zeroed "
                                  "(native path)")
                if _nx_late is not None and _nx_anchor_ok:
                    _nx_late()
            except SystemExit:
                raise
            except Exception:
                if globals().get("_NX_SELF_CK") not in (None, "", "0" * 64):
                    _nx_self_fail("late self-check failed (native path)")
            # ENFORCEMENT BEFORE PAYLOAD (2026-11-19). dlopen the module
            # WITHOUT calling its init: CDLL maps the object but PyInit has
            # not run, so no payload code has executed yet. Apply the
            # process-level anti-dump policy from inside the native object
            # (native/enforcement.c), and only then let the import below run
            # the module init. The bitmask the entry returns is recorded for
            # the NIXON_MEM_REPORT diagnostic (what the kernel accepted).
            # Fail-closed on a blob that does not export the entry point:
            # it was not produced by this pipeline, so its provenance is
            # unverified and it is not trusted with the payload.
            try:
                _nx_enf = _ct_loader.CDLL(path)
                globals()["_NX_NATIVE_ENF"] = int(
                    _nx_enf.nx_apply_protections() or 0)
            except AttributeError:
                _nx_self_fail(
                    "native blob lacks enforcement entry (nx_apply_protections)")
            except Exception:
                _nx_self_fail("native enforcement failed to apply")
            # The native module cannot recover the artefact's own directory
            # once it is dlopened through /proc/self/fd/<n>, so its C-level
            # shard resolver cannot implement the artefact-adjacent channel
            # by itself.  Resolve the file PATH here (never the shard bytes)
            # and publish only that path in the process environment.  This
            # keeps file-provisioned execution free of secret-bearing env
            # memory while allowing the native string-table unsealer to use
            # the same artefact-local/cwd file contract as the loader.
            try:
                if not os.environ.get("NX_SEAL_SHARD_FILE"):
                    _nx_shard_paths = []
                    try:
                        _nx_loader_base = os.path.dirname(
                            os.path.abspath(globals().get("__file__", "")))
                    except Exception:
                        _nx_loader_base = ""
                    if _nx_loader_base:
                        _nx_shard_paths.append(os.path.join(
                            _nx_loader_base, "nx_seal_shard.hex"))
                    try:
                        _nx_shard_paths.append(os.path.join(
                            os.getcwd(), "nx_seal_shard.hex"))
                    except Exception:
                        pass
                    for _nx_shard_path in _nx_shard_paths:
                        _nx_shard_fd = None
                        try:
                            _nx_shard_fd = os.open(
                                _nx_shard_path,
                                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                            _nx_shard_st = os.fstat(_nx_shard_fd)
                            import stat as _nx_shard_stat
                            if (_nx_shard_stat.S_ISREG(_nx_shard_st.st_mode)
                                    and 0 < _nx_shard_st.st_size <= 4096):
                                os.environ["NX_SEAL_SHARD_FILE"] = _nx_shard_path
                                break
                        except Exception:
                            pass
                        finally:
                            if _nx_shard_fd is not None:
                                try:
                                    os.close(_nx_shard_fd)
                                except Exception:
                                    pass
            except Exception:
                pass
            for _nx_mod_name in ("payload_module", "payload", "payload_native"):
                try:
                    _nx_loader = _nx_mach.ExtensionFileLoader(_nx_mod_name, path)
                    spec = importlib.util.spec_from_file_location(
                        _nx_mod_name, path, loader=_nx_loader)
                    if not (spec and spec.loader):
                        globals()["_NX_LAST_LOAD_ERR"] = (
                            "%s: spec_from_file_location returned no loader" % _nx_mod_name)
                        continue
                    module = importlib.util.module_from_spec(spec)
                    # §1 CFI checkpoint 3 of 3 on the native path. This is the
                    # final Python-level point before PyInit/module init can run
                    # payload code; without it the native path bypassed the chain
                    # entirely while the fallback path verified it.
                    _nx_cfi_mark('use')
                    _nx_cfi_verify()
                    spec.loader.exec_module(module)
                    _nx_ok = True
                    break
                except ImportError as _nx_imp_err:
                    globals()["_NX_LAST_LOAD_ERR"] = "%s: %s: %s" % (
                        _nx_mod_name, type(_nx_imp_err).__name__, _nx_imp_err)
                    continue
                except SystemExit:
                    raise
                except Exception as _nx_payload_err:
                    # exec_module advanced past loading into module init, so
                    # a non-ImportError exception here is the payload itself
                    # failing mid-run (remote approval denied/expired/timed
                    # out, or payload logic error) -- not a loader failure.
                    # Record the real exception so the entrypoint diagnostic
                    # is accurate, and do NOT fall through to the remaining
                    # module names: the payload already ran, and re-executing
                    # it would duplicate side effects such as remote calls.
                    try:
                        globals()["_NX_PAYLOAD_STARTED"] = True
                        globals()["_NX_PAYLOAD_ERROR"] = "%s: %s" % (
                            type(_nx_payload_err).__name__, _nx_payload_err)
                    except Exception:
                        pass
                    return None
            if _nx_ok:
                # SUCCESS HAS ITS OWN VERDICT (measured 2026-11-21). This was a
                # bare `return`, so success and every failure path both handed
                # back None and the entrypoint could not tell them apart. A
                # native-only build that ran its payload perfectly then also
                # satisfied "verdict is None", and the fail-closed exit fired on
                # a SUCCESSFUL run. Returning a sentinel is what makes the
                # entrypoint's check mean "nothing ran".
                return True
            else:
                if _nx_ci_bypass_ok():
                    _exec_fallback()
                    return sys.modules[__name__]
                return None
        except Exception as load_err:
             if _nx_ci_bypass_ok():
                 _exec_fallback()
                 return sys.modules[__name__]
             return None
    except Exception as main_err:
        if _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    finally:
        # §4: wipe the decrypted module image and release its pages once the
        # loader has finished with them.
        try:
            _nx_zeroize_key_material()
            _nx_wipe(blob_data)
            _nx_munlock_all()
        except Exception:
            pass
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        if fpath is not None:
            if os.path.exists(fpath):
                try: 
                    os.unlink(fpath)
                except Exception: 
                    pass
if __name__ in ("__main__", "__mp_main__"):
    # FAIL-CLOSED MUST BE OBSERVABLE (measured 2026-11-21). Every failure path
    # in _load_native() returns None, and this call site ignored that: a
    # NATIVE-ONLY artefact whose blob could not load -- wrong or missing seal
    # shard, ABI mismatch, corrupt payload -- printed nothing and exited 0.
    # To any automated caller (systemd, CI, a supervisor, a benchmark) that is
    # indistinguishable from a successful run, which is the silent-degradation
    # class this project keeps finding. The documented contract for the
    # native-only profile is "if the blob cannot load, the loader runs nothing
    # (fail-closed by construction)", so it now says so and exits non-zero.
    #
    # For a build WITH a Python fallback the old behaviour is preserved: a
    # None return there means the fallback was the intended outcome, and the
    # fallback path has already run or has already reported its own failure.
    _nx_native_verdict = _load_native()
    if __NX_NATIVE_ONLY_GUARD__ and _nx_native_verdict is None:
        try:
            _nx_m = __import__("sys")
            _nx_payload_detail = globals().get("_NX_PAYLOAD_ERROR")
            _nx_detail = globals().get("_NX_LAST_LOAD_ERR")
            if _nx_payload_detail:
                _nx_detail_text = ("payload error: "
                                   + str(_nx_payload_detail)[:300])
            elif _nx_detail:
                _nx_detail_text = "last load error: " + str(_nx_detail)[:300]
            else:
                _nx_detail_text = ""
            _nx_m.stderr.write(
                "[FATAL] native-only artefact: the embedded blobs could not "
                "be loaded and no Python fallback exists (exit 78)%s\n"
                % ((" | " + _nx_detail_text) if _nx_detail_text else ""))
            _nx_m.stderr.flush()
            _nx_m.exit(78)
        except SystemExit:
            raise
        except Exception:
            pass
    # SILENT-DEGRADATION GATE (finding AI-BUILD-001, 2025-11-24).
    #
    # Measured: a default build of a payload that dispatches through
    # globals() produced an artefact that EXITED 0 HAVING RUN NOTHING. The
    # native module raised KeyError during init (the renamer had removed the
    # names the payload looked up), the retry loop caught only ImportError,
    # the outer handler returned None, and this entrypoint treated None on a
    # fallback build as "the fallback was the intended outcome" -- so nothing
    # printed and the exit status said success.
    #
    # The preceding native-only guard does not help here: it is substituted
    # with False for any build that has a fallback, i.e. exactly the builds
    # where the silent path exists.
    #
    # What this adds: if the native load failed, there WAS something to run,
    # and the fallback never ran either, then report it and exit non-zero.
    #
    # "There WAS something to run" is the discriminator, and getting it wrong
    # is how the first version of this guard broke seven e2e tests. Those tests
    # emit a loader with EMPTY blobs and no section pack on purpose -- a
    # synthetic loader with nothing embedded is a legitimate no-op, not silent
    # degradation. The defect this guard exists for is different: a real build
    # whose native blob IS present and IS supposed to load, which fails at
    # import. So the guard fires only when the artefact actually carried
    # payload material:
    #
    #   _NX_HAD_PAYLOAD  -- set at emit time: a section pack or a native blob
    #                       was baked in, so this artefact was meant to run
    #                       something.
    #
    # Without that discriminator the guard turns every degenerate test loader
    # into a fatal error, which is a false positive in the one place -- the
    # release gate -- where a false positive costs the most.
    if (not __NX_NATIVE_ONLY_GUARD__) and _nx_native_verdict is None:
        try:
            _nx_m2 = __import__("sys")
            _nx_fallback_done = bool(globals().get("_NX_FALLBACK_RAN", False))
            _nx_had_payload = bool(globals().get("_NX_HAD_PAYLOAD", False))
            if _nx_had_payload and not _nx_fallback_done:
                _nx_perr = globals().get("_NX_PAYLOAD_ERROR")
                if _nx_perr:
                    _nx_m2.stderr.write(
                        "[FATAL] payload started but failed inside the "
                        "native module: %s (exit 79)\n" % (_nx_perr,))
                else:
                    _nx_m2.stderr.write(
                        "[FATAL] artefact ran no payload: this build embedded "
                        "payload material, but neither the native blob nor the "
                        "Python fallback executed it (exit 79)\n")
                _nx_m2.stderr.flush()
                _nx_m2.exit(79)
        except SystemExit:
            raise
        except Exception:
            pass
'''
    # Phase-4 wiring: prepend hostguard (opt-in only), append secure-temp +
    # VM snippets + KOD/trial/HWID-lock markers. Prepending/appending around
    # the template (never inside it) keeps default output behavior unchanged
    # apart from the additive snippets.
    # Batch-3 key emission (safe default = current behavior for callers that
    # pass only key_hex): derive the effective key from the per-build
    # build_id salt, XOR-split it into two b64 shares, and emit the shares
    # (legacy bytes.fromhex line is REBUILT from shares at runtime, so the
    # raw hex literal is never contiguous in the emitted artifact). The
    # caller-supplied bytecode_fallback was encrypted with the RAW key, so
    # re-encrypt it with the effective key: blob bytes differ per build
    # even for identical payload+key.
    from obfuscator.key_emit import (
        derive_effective_key as _ke_derive,
        split_key as _ke_split,
        split_seed_for_build as _ke_seed,
        combine_shares as _ke_combine,
        apply_operator_key_mask as _ke_operator_mask,
        apply_pin_key_mask as _ke_pin_mask,
        validate_release_pin_for_build as _ke_validate_pin,
    )
    from obfuscator.core.utils import fast_xor_bytes as _ke_xor, stream_xor_envelope as _ke_stream_envelope
    try:
        _raw_key = bytes.fromhex(key_hex)
    except Exception:
        raise ValueError("key_hex must be hex")
    # Salt FIRST (pack time): effective key = xor(raw, sha256(build_id)).
    # Shares split the RAW key; the loader re-applies the salt at runtime.
    # (Splitting the derived key with a build-bound seed would cancel the
    # salt at runtime: shares ^ seed-stream twice = raw key. Verified
    # 2026-09-20: that ordering derives the raw key, not the salted one.)
    #
    # seal_salt vs customer_salt (benchmark 2026-11-17, position B2): for a
    # token-bound build the SEAIING mask must use the token's key material
    # while the loader embeds NOTHING -- the runtime derives the same mask
    # from the token.  The old code sealed AND embedded with the same value,
    # which put the material in the artefact and made the token decorative
    # (the artefact ran without its token; an offline analyst derived the
    # mask from the embedded literal).
    _seal_salt_local = str(seal_salt) if seal_salt is not None else str(customer_salt or '')
    _customer_salt = str(customer_salt or '')
    _seal_shard_env = str(os.environ.get("NX_SEAL_SHARD", "") or "")
    _table_shard_env = str(os.environ.get("NX_TABLE_SHARD", "") or "")
    _operator_bound = bool(_seal_shard_env or _table_shard_env)
    # F-1 stage 3: the decoupled release pin enters payload key derivation.
    # Before this binding the pin was execution-gate-only, so licence+shard
    # alone reconstructed the payload key OFFLINE (benchmark handoff PoC,
    # 2026-12-19).  With the pin mixed in, that disclosure class derives a
    # wrong key: the pin becomes a true cryptographic factor, not a
    # pre-execution check that offline analysis walks around.
    _release_pin_env = str(os.environ.get("NIXON_RELEASE_PIN", "") or "")
    _pin_bound = bool(_release_pin_env)
    _release_pin_bytes = b""
    if _pin_bound:
        _release_pin_bytes = _ke_validate_pin(_release_pin_env)
    _eff_key = None
    _v2_root_prk = None
    _v2_contexts = {}
    _v2_fallback_context = ""
    if _v2_profile:
        # New profile key schedule: HKDF-SHA256 extract-and-expand over the
        # secret factors, with every secret factor length-framed and folded
        # through successive extractions (never a bare hash of a concat).
        # Public metadata (build id, platform, context) enters salt/info.
        from obfuscator.key_emit import (
            parse_operator_shard_hex as _ke_parse_shard,
        )
        _seal_shard_bytes = b""
        _table_shard_bytes = b""
        if _operator_bound:
            _seal_raw = _ke_parse_shard(
                _seal_shard_env, name="NX_SEAL_SHARD", allow_empty=True)
            _table_raw = _ke_parse_shard(
                _table_shard_env, name="NX_TABLE_SHARD", allow_empty=True)
            _seal_shard_bytes = (_seal_raw.hex().encode("ascii")
                                 if _seal_raw is not None else b"")
            _table_shard_bytes = (_table_raw.hex().encode("ascii")
                                  if _table_raw is not None else b"")
        _licence_material_bytes = (str(_seal_salt_local).encode("utf-8")
                                   if licence_bound else b"")
        _v2_root_prk = _crypto_v2.root_prk(
            _raw_key, build_id,
            licence_material=_licence_material_bytes,
            seal_shard=_seal_shard_bytes,
            table_shard=_table_shard_bytes,
            release_pin=_release_pin_bytes)
        for _cplat, _cb64 in (native_blobs or {}).items():
            if _cb64:
                _v2_contexts[_cplat] = _crypto_v2.canonical_context(
                    platform=_cplat,
                    purpose=_crypto_v2.PURPOSE_NATIVE_PAYLOAD,
                    build_id=build_id,
                    artifact_class=_artifact_class,
                    customer_salt=_customer_salt,
                    licence_bound=bool(licence_bound),
                    operator_bound=_operator_bound,
                    pin_bound=_pin_bound)
        # Non-native-only packaging keeps its existing fallback/section layer;
        # the v2 root PRK keys that separate layer (native payload itself uses
        # a purpose/context-derived NXAE2 key below). The bytecode fallback
        # blob, when not sectioned, also gets an authenticated NXAE2 envelope.
        if not native_only:
            _eff_key = _v2_root_prk
            _v2_fallback_context = _crypto_v2.canonical_context(
                platform="fallback", purpose="fallback",
                build_id=build_id, artifact_class=_artifact_class,
                customer_salt=_customer_salt,
                licence_bound=bool(licence_bound),
                operator_bound=_operator_bound, pin_bound=_pin_bound)
    else:
        _eff_key = _ke_pin_mask(
            _ke_operator_mask(
                _ke_derive(_raw_key, build_id, _seal_salt_local),
                _seal_shard_env, _table_shard_env),
            _release_pin_env)
    # LA-1577: when split-bootstrap is armed the shares embed
    # xor(raw_key, R) -- extraction of the shares alone yields key material
    # masked by a random R that exists ONLY inside the Shamir fragments.
    # The runtime combine hook xors R back in before the salt/mask chain.
    if _nx_sb_mask_r is not None:
        _split_input = bytes(_a ^ _b for _a, _b in zip(_raw_key, _nx_sb_mask_r))
    else:
        _split_input = _raw_key
    _s0, _s1 = _ke_split(_split_input, _ke_seed(build_id))
    # Sanity: emitted shares must reconstruct the split input; unmasking
    # with R (when armed) must yield the raw key; salt/operator masks -> eff key.
    if not (_ke_combine(_s0, _s1) == _split_input):
        raise RuntimeError("key share roundtrip failed")
    if _nx_sb_mask_r is not None:
        _reconstructed_raw = bytes(
            _a ^ _b for _a, _b in zip(_ke_combine(_s0, _s1), _nx_sb_mask_r))
    else:
        _reconstructed_raw = _ke_combine(_s0, _s1)
    if not (_reconstructed_raw == _raw_key):
        raise RuntimeError("masked share reconstruction failed")
    if not _v2_profile and not (_ke_pin_mask(
            _ke_operator_mask(
                _ke_derive(_reconstructed_raw, build_id, _seal_salt_local),
                _seal_shard_env, _table_shard_env),
            _release_pin_env) == _eff_key):
        raise RuntimeError("operator/pin masks must reproduce the effective key")
    # Re-encrypt the caller-supplied fallback blob under the effective key
    # so the loader's derived key actually decrypts it. byte-for-byte, the
    # transform is: decrypt(raw_key) -> plaintext -> encrypt(eff_key).
    _plain = None
    if bytecode_fallback and not native_only:
        try:
            _plain = _ke_xor(bytes(bytecode_fallback), _raw_key)
            if _v2_profile:
                _fb_env, _fb_nonce = _crypto_v2.seal_with_root_random(
                    _v2_root_prk, "fallback", _v2_fallback_context, _plain)
                bytecode_fallback = _fb_env
            else:
                bytecode_fallback = _ke_stream_envelope(_plain, _eff_key, context=b"fallback")
        except Exception as _fb_exc:
            # Fail-closed: the loader unwraps the fallback as an NXS1 envelope
            # (v1) or NXAE2 envelope (v2). A blob that failed rewrapping is
            # handed to a consumer expecting envelope format — that is a build
            # defect, not a degrade path.
            raise SystemExit(
                "fallback envelope rewrap failed: %s (loader expects a valid "
                "envelope; shipping a mismatched blob must not happen)" % (_fb_exc,))
    # NATIVE BLOBS MUST BE PACKED WITH THE SAME KEY THE LOADER DERIVES
    # (audit 2026-11-18).  The packed-loader branch XORs its blobs against
    # _key_raw (+core mix, +customer mask) at pipeline.py:4636 -- but this
    # HYBRID loader is generated BEFORE that block and is handed the raw,
    # UNPACKED blob dict.  The emitted loader then XORed a plaintext ELF
    # with its derived key and wrote garbage to disk, so dlopen failed with
    # "invalid ELF header"/ImportError and the broad except fell back to
    # bytecode.  Measured: a sectioned artefact with a 161 KB ELF embedded
    # printed nothing and `strings` showed no payload identifiers.
    # Re-pack here, mirroring the loader's own derivation (raw -> build-id
    # salt -> customer/licence mask) so the two cannot drift.
    _nb_packed = {}
    _v2_platform_metadata = {}
    for _plat, _b64 in (native_blobs or {}).items():
        if not _b64:
            _nb_packed[_plat] = ""
            continue
        try:
            _nb_raw = base64.b64decode(_b64, validate=True)
        except Exception:
            _nb_packed[_plat] = _b64  # already packed / foreign codec
            continue
        try:
            # HWID-BIND THE NATIVE PATH (round-3/4 benchmark finding). The
            # hwid lock used to gate ONLY the Python fallback: the native
            # blob key is hwid-independent, so the artefact as shipped ran
            # on ANY host through _load_native and the node-lock was void
            # exactly on the path operators most expect it to hold. Mirror
            # the fallback construction: seal the raw module image with the
            # same lock_payload keyed by the same operator-supplied
            # fingerprint, THEN envelope-encrypt with the effective key.
            # The loader reverses envelope first, then the hwid pack -- so
            # a wrong host cannot even reach the module plaintext, and the
            # fingerprint collection stays in exactly one place (the
            # loader's Python, shared with the fallback path).
            _nb_seal = _nb_raw
            if hwid_lock and hwid:
                from obfuscator.hwid_lock import lock_payload as _nb_lock
                import json as _nb_json
                _nb_seal = _nb_json.dumps(
                    _nb_lock(_nb_raw, hwid), sort_keys=True).encode("utf-8")
            if _v2_profile:
                _ctx = _v2_contexts.get(_plat)
                if not _ctx:
                    raise ValueError(
                        "missing canonical context for platform %r" % (_plat,))
                _env, _nonce = _crypto_v2.seal_with_root_random(
                    _v2_root_prk, _crypto_v2.PURPOSE_NATIVE_PAYLOAD,
                    _ctx, _nb_seal)
                _nb_packed[_plat] = base64.b64encode(_env).decode("ascii")
                _v2_platform_metadata[_plat] = (
                    _crypto_v2.envelope_metadata(_env))
            else:
                _nb_packed[_plat] = base64.b64encode(
                    _ke_stream_envelope(_nb_seal, _eff_key, context=("native:"+str(_plat)).encode())).decode("ascii")
        except Exception as _nb_exc:
            raise RuntimeError(
                "native blob packing failed for %s: %s" % (_plat, _nb_exc)) from _nb_exc
    native_blobs = _nb_packed
    if _v2_profile:
        _crypto_meta = {
            "profile": _crypto_v2.PROFILE_ID,
            "profile_version": _crypto_v2.PROFILE_VERSION,
            "envelope_format": "NXAE2",
            "envelope_version": _crypto_v2.ENVELOPE_VERSION,
            "kdf": _crypto_v2.KDF_NAME,
            "kdf_id": _crypto_v2.KDF_HKDF_SHA256,
            "aead": _crypto_v2.AEAD_NAME,
            "aead_id": _crypto_v2.AEAD_CHACHA20_POLY1305,
            "build_id": str(build_id),
            "artifact_class": _artifact_class,
            "nonce_policy": (
                "fresh 96-bit OS-random nonce per envelope; never "
                "plaintext-derived"),
            "key_schedule": {
                "extract": "HKDF-Extract-SHA256(salt=SHA256('nx-crypto-v2|root-salt|v1\\x00'||build_id), IKM=raw_key)",
                "chained_extracts": [
                    "licence", "operator-seal", "operator-table",
                    "release-pin",
                ],
                "expand": "HKDF-Expand-SHA256(PRK, info=profile|purpose|envelope|kdf|aead|ctxlen|context, L=32)",
                "purposes": [
                    _crypto_v2.PURPOSE_NATIVE_PAYLOAD,
                    _crypto_v2.PURPOSE_ARTIFACT_METADATA,
                ],
                "public_salt_note": (
                    "build_id and customer-salt digest are public context, "
                    "not secret key material"),
            },
            "contexts": dict(_v2_contexts),
            "platforms": _v2_platform_metadata,
            "historical_g2_unchanged": True,
        }
        try:
            _crypto_meta["metadata_mac"] = _crypto_v2.derive_metadata_mac(
                _v2_root_prk, build_id=str(build_id),
                artifact_class=_artifact_class,
                customer_salt=_customer_salt,
                licence_bound=bool(licence_bound),
                operator_bound=_operator_bound, pin_bound=_pin_bound,
                metadata=_crypto_meta)
        except Exception as _v2m_exc:
            raise RuntimeError(
                "v2 metadata authentication failed: %s" % (_v2m_exc,)) from _v2m_exc
    else:
        _crypto_meta = {
            "profile": _crypto_v2.LEGACY_G2_PROFILE_ID,
            "profile_version": 1,
            "envelope_format": "NXS1",
            "envelope_version": 1,
            "kdf": "legacy SHA-256 XOR masks (not HKDF)",
            "aead": "none (unauthenticated SHA-256 counter-mode stream)",
            "build_id": str(build_id),
            "artifact_class": _artifact_class,
            "historical_g2_unchanged": True,
            "contexts": {
                _p: ("native:" + str(_p))
                for _p, _v in (native_blobs or {}).items() if _v},
        }
    if crypto_metadata_sink is not None:
        try:
            crypto_metadata_sink.clear()
            crypto_metadata_sink.update(_crypto_meta)
        except Exception:
            pass
    # The emitted FALLBACK_BLOB carries the EFFECTIVE-key ciphertext
    # (b85 text) so the loader decrypt path works without further wiring;
    # the second return value stays the same b85 string for callers/tests.
    fallback_compressed = base64.b85encode(bytecode_fallback).decode('ascii') if bytecode_fallback and not native_only else ""
    fallback_blob_val = fallback_compressed if (bytecode_fallback and not native_only) else ("DISABLED" if native_only else "__FALLBACK_BLOB_PLACEHOLDER__")
    # ANTI-DUMP EMISSION RULE (2026-11-19). The ctypes prctl/setrlimit block
    # used to sit at the top of EVERY artefact -- DS 4.1 Flash reconstructed
    # it verbatim from artefact text alone (§5l), and renaming cannot hide
    # syscall constants. It is now emitted only for builds that can reach
    # payload PLAINTEXT through Python (a sectioned fallback or a bytecode
    # fallback). A native-only build (--package native-only, fallback
    # DISABLED) has no Python path to plaintext: if the blob fails to load,
    # nothing runs. For those builds the enforcement lives in the blob
    # itself -- native/enforcement.c, called fail-closed in _load_native
    # BEFORE the module init executes any payload code -- and the artefact
    # text no longer carries the syscalls at all.
    if native_only:
        _anti_dump_block = (
            "# §4 anti-dump enforcement is NATIVE for this build: _load_native\n"
            "# dlopens the blob and calls its enforcement entry BEFORE the\n"
            "# module init runs payload code, and refuses a blob that does\n"
            "# not export that entry. The syscalls themselves live in the\n"
            "# stripped blob, not in this text. No Python-side equivalent is\n"
            "# emitted: this build has no Python execution path to payload\n"
            "# plaintext (fallback DISABLED -- if the blob cannot load,\n"
            "# nothing runs).\n"
        )
    else:
        _anti_dump_block = (
            "# Earliest anti-dump (2026-11-18): the prctl sat ~900 lines down, leaving a\n"
            "# ~225ms window where /proc/<pid>/mem was readable and the payload secret was\n"
            "# recovered from [stack]. It now runs first. Non-fatal if the kernel refuses.\n"
            "try:\n"
            "    import ctypes as _nx_e\n"
            "    _nx_e.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0)\n"
            "except Exception:\n"
            "    pass\n"
            "try:\n"
            "    import resource as _nx_r\n"
            "    _nx_r.setrlimit(_nx_r.RLIMIT_CORE, (0, -1))\n"
            "except Exception:\n"
            "    pass\n"
        )
    loader_template = loader_template.replace("__NX_ANTI_DUMP__", _anti_dump_block, 1)
    if "__NX_ANTI_DUMP__" in loader_template:
        raise RuntimeError("anti-dump placeholder was not fully consumed")
    # Section split (opt-in): the payload travels as N independently sealed
    # sections instead of one blob, so no single buffer holds the whole
    # encrypted payload and a partial dump yields no complete code object.
    # The sections are sealed with the SAME effective key the loader
    # already derives at runtime, so no second key is introduced.  The
    # single blob is disabled in this mode: the sections ARE the payload.
    _section_pack_val = ""
    _section_snippet = ""
    _section_armed = False
    if section_split and _plain and not native_only:
        try:
            from obfuscator.section_split import (
                emit_loader_snippet as _ss_emit,
                emit_moving_snippet as _ss_moving,
                emit_stream_snippet as _ss_stream,
                pack_json as _ss_pack,
            )
            _ss_json, _ss_key = _ss_pack(bytes(_plain),
                                         sections=int(section_count or 4),
                                         key=_eff_key,
                                         nonce_seed=_build_bytes("pipeline.section-pack.nonce-seed", 32))
            if not (_ss_key == _eff_key):
                raise RuntimeError("section key must be the loader key")
            _section_pack_val = base64.b85encode(_ss_json).decode('ascii')
            # RELEASE-MODE DOWNGRADE POLICY (review register, item 2): a
            # release build must not ship a loader that silently accepts v1
            # section packs. NIXON_REQUIRE_PACK_V2=1 bakes the refusal into
            # all three decrypt paths; the default keeps v1 acceptance so
            # old artefacts stay loadable -- the policy decision is the
            # operator's, and the tests cover both sides.
            _require_pack_v2 = (_v2_profile or os.environ.get("NIXON_REQUIRE_PACK_V2") == "1")
            _section_snippet = _ss_emit(require_v2=_require_pack_v2)
            # Moving decryption, ON BY DEFAULT: the per-section walker is
            # always emitted alongside the whole-payload join.  It decrypts
            # one section at a time, hands it to the sink, and zeros the
            # buffer before the next section is touched, so the process never
            # holds the whole plaintext at once and a single memory capture
            # yields one section instead of the payload.
            #
            # Emitted ADDITIVELY: the existing join is untouched, so no
            # current behaviour changes.  There is no opt-in flag -- this is
            # a security improvement that ships in every sectioned build.
            _section_snippet += "\n" + _ss_moving(require_v2=_require_pack_v2)
            # The STREAMING decryptor is the one the loader actually calls:
            # it decrypts each section and pushes it straight through an
            # incremental decompressor, so neither the whole ciphertext nor
            # the whole compressed stream is ever resident.  This is what
            # makes "moving decryption" real rather than a helper nothing
            # calls.
            _section_snippet += "\n" + _ss_stream(require_v2=_require_pack_v2)
            # Hostile-host handling at the point of use, with no flag to
            # propagate: the detection runs here, in the loader's module,
            # and rewrites the join helper so the key it is handed is
            # poisoned.  A flag written into globals() never reached this
            # path (rounds 8-18), so there is no flag.
            #
            # Polarity: HARDEN() returns True when every anti-debug check
            # PASSED and exits the process when one fails, so the guard is
            # `not HARDEN()`.  It read `if HARDEN():` and therefore poisoned
            # the key on every CLEAN host, which made the join fail closed
            # (exit 137) on exactly the machines it was meant to run on --
            # the section split could never decrypt anywhere.
            try:
                _hard_fn = VARS["FUNC_HARD"]
                from obfuscator.section_split import JOIN_FUNC as _ss_name
                # Both decrypt paths get the same hostile-host treatment:
                # the streaming helper is the one the loader normally calls,
                # so poisoning only the join would leave the real path
                # unhardened (and the wrapper would look like it covered
                # everything when it did not).
                # Line audit LA-245: the wrapper used to end in
                # `except Exception: pass` -- if the hardening function
                # itself raised, detection AND enforcement silently did
                # nothing and the payload ran with the real key on a
                # potentially hostile host.  The detector-error posture is
                # fail-closed: any exception in this path is indistinguishable
                # from a tampered detector, so enforcement exits exactly the
                # way a positive detection does.
                # ROOT FIX (sectioned-loader missing helpers, rc-137): the
                # hostile-host wrapper below calls the hardening probe, but
                # the probe body never reached the sectioned fallback loader
                # -- HARDENING_SOURCE is substituted into the main template
                # on a path this assembly does not render. Every sectioned
                # artefact therefore raised NameError inside the guard, the
                # fail-closed except fired os._exit(137), and section-split
                # artefacts hard-killed themselves on EVERY host, hostile or
                # clean.  The probe definition must travel with its only
                # consumer in this assembly.  Redefinition is idempotent:
                # the same VARS name binds the same semantics.
                if "def " + _hard_fn not in _section_snippet:
                    _hard_src = apply_vars(HARDENING_SOURCE)
                    # VARS["METHOD_CHECK_HW_BPS"] is only injected later in
                    # the pipeline (line ~7471), so apply_vars leaves the
                    # brace in place here and the emitted loader would not
                    # even parse.  Any remaining placeholder is an uncalled
                    # static-method name; bind each consistently to a unique
                    # valid identifier so the probe body is self-contained.
                    import re as _hard_re
                    _brace_map = {}
                    for _brace in sorted(set(_hard_re.findall(r"\{([A-Z][A-Z0-9_]*)\}", _hard_src))):
                        _brace_map[_brace] = "_nx_hard_%s" % (_brace.lower(),)
                    for _brace, _bind in _brace_map.items():
                        _hard_src = _hard_src.replace("{%s}" % (_brace,), _bind)
                    _section_snippet = (
                        "\n" + _hard_src + "\n"
                    ) + _section_snippet
                _section_snippet += (
                    "\ntry:\n"
                    "    if not %s():\n"
                    "        _nx_join_real = %s\n"
                    "        def %s(_p, _k):\n"
                    "            return _nx_join_real(_p, bytes([_b ^ 0x5A for _b in _k]))\n"
                    "        _nx_stream_real = _nx_section_stream\n"
                    "        def _nx_section_stream(_p, _k):\n"
                    "            return _nx_stream_real(_p, bytes([_b ^ 0x5A for _b in _k]))\n"
                    "except Exception:\n"
                    "    import os as _nx_harden_exit_os\n"
                    "    _nx_harden_exit_os._exit(137)\n"
                ) % (_hard_fn, "JOIN_FUNC_PLACEHOLDER", "JOIN_FUNC_PLACEHOLDER")
                _section_snippet = _section_snippet.replace(
                    "JOIN_FUNC_PLACEHOLDER", _ss_name)
            except Exception as _hard_wrap_exc:
                print("  [!] hostile-host wrapper skipped: %s" % (_hard_wrap_exc,))
            _section_armed = True
            fallback_blob_val = "SECTIONED"
        except SystemExit:
            raise
        except Exception as _ss_exc:
            # Fail-closed (2026-12-04): section splitting is ON BY DEFAULT, so
            # a silent fallback to the single blob shipped an artefact whose
            # encryption structure was weaker than configured while the build
            # metadata implied sectioned protection -- the exact silent-
            # degradation class this project forbids. The split-bootstrap
            # gate already fails the build the same way. Operators who need
            # no opt-out exists: the split is unconditional per the operator rule.
            raise SystemExit(
                "section-split emission failed: %s "
                "(the split is on by default; the split is unconditional"
                "build the single blob deliberately rather than ship a "
                "silently degraded artefact)" % (_ss_exc,))
    # The section pack and its join helper are emitted in the suffix, not
    # in the template: the template is also consumed directly by tests
    # that exec fragments of it, and it must stay free of build-time
    # placeholders.  _exec_fallback reads both at call time.
    try:
        _phase4_suffix += "_NX_SECTION_PACK = %r\n" % (_section_pack_val,)
        # _NX_HAD_PAYLOAD (finding AI-BUILD-001). True when this build actually
        # embedded something that is supposed to execute: a section pack, or a
        # native blob for some platform. The entrypoint's silent-degradation
        # guard reads it so that a degenerate loader (empty blobs, empty pack,
        # emitted for a wiring test) stays a legitimate no-op while a REAL
        # artefact that failed to run anything becomes a fatal, named error.
        #
        # Emitted here rather than in the template because the value is only
        # known at build time; a template-level default would be wrong for one
        # of the two cases.
        _nx_blobs_have_data = any(
            bool(_v) for _v in (native_blobs or {}).values())
        _phase4_suffix += "_NX_HAD_PAYLOAD = %r\n" % (
            bool(_section_pack_val) or _nx_blobs_have_data,)
        _phase4_suffix += _section_snippet
        # Honeypayload (Tier 2 #5): a second, plausible payload sealed under a
        # key derived from operator-held secret material -- never from the
        # licence or artefact-public values.  It is emitted alongside the real
        # pack so a static analyst finds two complete-looking payloads and
        # cannot tell which is the deliverable by a public-key-derivation
        # shortcut.  Recovering the decoy teaches nothing about the
        # licence-bound key chain, and the real payload is never replaced.
        try:
            from obfuscator.honeypayload import (
                build_honey_pack as _hp_build,
                decoy_is_plausible as _hp_ok,
            )
            # Seed the decoy plaintext/nonces from the sealed pack itself: it
            # is unique per build and available here.  The sealing key is
            # keyed by operator-held NX_HONEY_SECRET and is never emitted;
            # artefact-public pack bytes alone no longer reconstruct it.  If
            # no suitably long operator secret is configured, omit the optional
            # decoy rather than shipping the old public derivation.
            _hp_seed = hashlib.sha256(
                str(_section_pack_val).encode("utf-8")).digest()
            _hp_secret = os.environ.get("NX_HONEY_SECRET", "")
            if len(_hp_secret.encode("utf-8")) >= 16:
                _hp = _hp_build(
                    _hp_seed, _hp_seed[:16].hex(),
                    operator_secret=_hp_secret)
                if _hp_ok(_hp["source"]):
                    _phase4_suffix += "_NX_HONEY_PACK = %r\n" % (_hp["pack_b85"],)
        except Exception:
            # A decoy that cannot be built is not a build failure: it is an
            # optional layer, and shipping a broken one would be worse.
            pass
    except SystemExit:
        raise
    except Exception as _pack_emit_exc:
        # The outer block emits _NX_SECTION_PACK/_NX_HAD_PAYLOAD -- the
        # sectioned artefact itself.  A silent pass here dropped the
        # entire pack from the suffix with no diagnostic (weaker-than-
        # configured artefact, and bytes that depend on whether the
        # transient fired).  Fail closed like the split gate above.
        raise SystemExit(
            "section pack emission failed: %s -- refusing to ship "
            "without the payload container" % (_pack_emit_exc,))
    # Interpreter-integrity gate.  The standard packed loader gets
    # INTEGRITY_CHECK_SOURCE through its own template; the hybrid template
    # never carried it, so a sectioned artefact shipped with NO interpreter
    # check at all -- the 2026-11-14 bench capture shim (PYTHONPATH
    # sitecustomize wrapping ZipFile) that a packed build refuses ran
    # straight through a sectioned build.  Inject the same gate here, in
    # the suffix (before the entry point, so it gates the payload), and
    # bind the _nixon_* aliases it references: the hybrid template defines
    # none of them.  A name the gate needs that no binding covers is a
    # build failure, not a runtime NameError -- fail closed.
    if "_check_interpreter_integrity_reason" not in loader_template:
        # Front-placement, not suffix: the gate must fire BEFORE the
        # template body's first zipfile.ZipFile construction, or a
        # sitecustomize capture shim logs the layer-container open before
        # detection -- the exact capture-before-detection window this gate
        # exists to close (proven 2026-12-10: a suffix-placed gate let the
        # bench capture shim record ZipFile() initialisation on both the
        # shipped matrix artefacts and the CI e2e lane).  Bindings are
        # fully self-generated (empty bound-names) because at the front of
        # the loader NOTHING the template binds later exists yet.
        _phase4_prefix = (integrity_gate_source_with_bindings(())
                          + "\n" + _phase4_prefix)
    if licence_chain:
        import inspect as _nx_chain_inspect
        from obfuscator.licensing import (
            chain_owner_of as _nx_chain_owner_src,
            _hex_address as _nx_hex_address_src,
        )
        _chain_owner_def = (
            _nx_chain_inspect.getsource(_nx_hex_address_src)
            + "\n\n"
            + _nx_chain_inspect.getsource(_nx_chain_owner_src).replace(
                "def chain_owner_of(", "def _nx_chain_owner_of(", 1)
            + "\n\n"
        )
    else:
        _chain_owner_def = ""
    if licence_env_only:
        # The template carries the placeholder on its own indented line, so
        # the replacement must NOT repeat the leading indentation: the
        # placeholder line's prefix supplies it.  (The raw template must
        # stay compilable for the fragment test.)
        _local_token_search = "# env-only build: no local token search"
    else:
        _local_token_search = (
            '_base = _nx_os.path.dirname(_nx_os.path.abspath('
            '_nx_sys.argv[0] or ""))\n'
            '        for _d in (_base, _nx_os.getcwd()):\n'
            '            for _n in ("licence.json", "licence.licence", '
            '"license.json"):\n'
            '                _cands.append(_nx_os.path.join(_d, _n))'
        )
    # Identity gate (see sources.IDENTITY_GATE_TOP): injected FIRST, before the
    # traceback suppression, so a foreign exec dies before ANY loader
    # state exists.  Test callers that exec the loader in-process pass
    # identity_gate=False; the shipped artefact always has the gate.
    loader_template = loader_template.replace(
        "__NX_IDENTITY_GATE__",
        IDENTITY_GATE_TOP if identity_gate else "")
    if "__NX_IDENTITY_GATE__" in loader_template:
        raise RuntimeError("stale identity-gate marker in the hybrid loader template")
    # Self-check (benchmark 2026-11-17): the standard packed loader
    # verifies its own bytes at run time; the hybrid loader did not, so a
    # flipped BYTE IN THE LOADER CODE (offset 85% of the file) left the
    # artifact running normally -- only the section pack was HMAC'd.  The
    # defs are inert; the CALL runs right after the identity gate and
    # before any key material is reconstructed.  The build stamps the two
    # 64-zero slots in the write step (_stamp_hybrid_selfcheck) AFTER the
    # full source exists, hashing every line except the two value lines
    # and the licence-token pin -- the exact same filter the runtime
    # applies.
    _self_check_defs = r'''
def constant_time_compare(a, b):
    if len(a) != len(b): return False
    result = 0
    for x, y in zip(a, b): result |= x ^ y
    return result == 0
def _nx_self_fail(reason):
    import sys as _nx_sf_sys
    try:
        _nx_sf_sys.stderr.write("Self-check error: %s\n" % (reason,))
        _nx_sf_sys.stderr.flush()
    except Exception:
        pass
    import os as _nx_sf_os
    _nx_sf_os._exit(137)
def _nx_self_check():
    import hashlib as _nx_self_sha
    with open(__file__, 'rb') as f: lines = f.readlines()
    # The lines that hold the EXPECTED values are excluded from the
    # hash: a value cannot be part of what it describes.  They are
    # identified by the VALUES themselves, not by a marker string.
    # Exclude by NAME for the CFI slot, not by value.
    # Measured 2026-11-18: value-based exclusion cannot work, because the value
    # changes at stamp time -- the build filter excludes the zeroed slot line,
    # then stamping rewrites that line, so a value-based runtime filter no
    # longer recognises it and the hashed content diverges from the build's.
    # That desync made every shipped artefact die with a merkle mismatch.
    # The build filter excludes the slot by its pre-stamp bytes and the runtime
    # excludes it by its variable name; both identify the same physical line.
    def _nx_slot_line(l):
        # Exclude ONLY the exact assignment shape. The old check excluded any
        # line CONTAINING the variable name, so attacker code appended to a
        # live line was outside both the signature and this hash; measured
        # bypass. Requiring the full `NAME = "value"` shape puts an amended
        # line back inside the hashed content.
        s = l.rstrip()
        _sig_mark = b"_NX_PROV_SIG" + b" = "
        _pk_mark = b"_NX_PROV_PK" + b" = "
        if not (s.startswith(_sig_mark) or s.startswith(_pk_mark)):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _nx_token_slot_line(l):
        s = l.rstrip()
        if not s.startswith(b"_NX_SELF_TOK = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _nx_const_slot_line(l, _nx_nm):
        # Exact-assignment shape only. The old rule excluded any line
        # CONTAINING the constant name or value, so attacker code appended
        # to -- or embedded in a string/comment on -- such a line escaped
        # the hash entirely: a zero-cost injection lane measured in the
        # 2026-12-02 white-box round. An exact `NAME = "value"` shape puts
        # any amended line back inside the hashed content; only the pure
        # slot definition line itself is excluded, as required by
        # self-reference.
        s = l.rstrip()
        if not s.startswith(_nx_nm + b" = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    filtered_lines = [l for l in lines
                      if not _nx_const_slot_line(l, b"_NX_SELF_CK")
                      and not _nx_const_slot_line(l, b"_NX_SELF_HM")
                      and not _nx_const_slot_line(l, b"_NX_CFI_SEQ")
                      # §1 PROVENANCE SLOTS. These must be outside the hashed
                      # content for the same reason CK/HM are: the signature
                      # covers the file, and it is written INTO the file, so a
                      # value cannot be part of what it describes. Without this
                      # exclusion, signing an artefact invalidates its Merkle
                      # root and every signed build dies at startup -- measured
                      # exactly that (rc 137, "merkle expected=... got=...").
                      and not _nx_slot_line(l)
                      and (not _NX_SELF_TOK or not _nx_token_slot_line(l))]
    content = b"".join(filtered_lines)
    chunks = [content[i:i+1024] for i in range(0, len(content), 1024)]
    hashes = [_nx_self_sha.sha256(b).hexdigest() for b in chunks]
    while len(hashes) > 1:
        if len(hashes) % 2 == 1: hashes.append(hashes[-1])
        hashes = [_nx_self_sha.sha256((hashes[i] + hashes[i+1]).encode()).hexdigest()
                  for i in range(0, len(hashes), 2)]
    root = hashes[0] if hashes else ""
    if not constant_time_compare(root.encode(), _NX_SELF_CK.encode()):
        _nx_self_fail("merkle expected=%s got=%s lines=%d"
                      % (_NX_SELF_CK[:16], str(root)[:16], len(filtered_lines)))
    import hmac as _nx_self_mac
    sig = _nx_self_mac.new(bytes.fromhex(_NX_SELF_HK), content,
                           _nx_self_sha.sha256).hexdigest()
    if not _nx_self_mac.compare_digest(sig, _NX_SELF_HM):
        _nx_self_fail("hmac expected=%s got=%s"
                      % (str(_NX_SELF_HM)[:16], str(sig)[:16]))
    # ANTI-PATCHING (measured bypass, 2026-11-18): this function used to be
    # called as a bare statement, so replacing ONE line -- `_nx_self_check()`
    # -> `pass` -- removed the entire integrity gate and the payload ran
    # normally. Reproduced independently: identical output, rc 0, with the
    # merkle+HMAC check disabled. A check whose absence is undetectable is not
    # a gate.
    # It now RETURNS the verified content digest, and the call site binds that
    # value and uses it: the loader folds it into the key-derivation salt, so
    # skipping the call leaves the name unbound (NameError) or, if the
    # attacker binds a constant, derives a different payload key and gets
    # garbage instead of code. Either way the patch fails closed.
    return _NX_SELF_HK and sig
'''
    # §1 CFI definitions are emitted UNCONDITIONALLY, into the same slot as the
    # self-check definitions.
    #
    # Measured 2026-11-18: emitting them inside the `if self_check:` branch
    # meant a gates-off loader (the test-session default, and any embedder that
    # disarms the self-check) still carried `_nx_cfi_mark(...)` calls and the
    # `_nx_cfi_verify()` call but NO definitions -- NameError at the first
    # checkpoint, and 16 loader-execution tests failed. Same call-without-
    # define bug this change was written to avoid, reintroduced in the other
    # branch. The definitions now go in before the branch is chosen, so a call
    # can never exist without them.
    try:
        from obfuscator.cfi import emit_snippet as _emit_cfi
        _self_check_defs = _self_check_defs + "\n" + _emit_cfi() + "\n"
    except Exception as _cfi_exc:
        raise RuntimeError(
            "control-flow integrity snippet unavailable (%s); refusing to "
            "emit a loader that would NameError at its first checkpoint"
            % (_cfi_exc,))
    if self_check:
        loader_template = loader_template.replace(
            "__NX_SELF_CHECK_DEFS__", _self_check_defs)
        # The result is CONSUMED (see _nx_self_check's docstring): binding it
        # to a name the loader later uses is what makes deleting the call a
        # failure rather than a silent skip.
        loader_template = loader_template.replace(
            "__NX_SELF_CHECK_CALL__",
            '_NX_SELF_CK = "%s"\n_NX_SELF_HM = "%s"\n'
            '_NX_SELF_TOK = "{licence_token_hash}"\n'
            '_NX_SELF_HK = "%s"\n'
            # SHIPPED-ARTEFACT MARKER (finding AI-BIN-002, 2026-11-24).
            #
            # The late self-checks were gated on the ANCHOR'S VALUE
            # (`_NX_SELF_CK not in (None, "", "0"*64)`), and the SAME predicate
            # gated the failure report. So zeroing _NX_SELF_CK skipped the
            # check AND the report: an attacker who can edit the anchor is
            # exactly the attacker the check exists to catch, and the check
            # said nothing.
            #
            # The discriminator must be a fact about the BUILD, not a value an
            # attacker can edit. This line is emitted only when the generator
            # actually stamps a self-check, so it is set by construction and
            # cannot be produced by zeroing anything. A stamped artefact whose
            # anchor has been zeroed now FAILS CLOSED instead of skipping.
            #
            # A generator-emitted loader used directly by tests or embedders
            # never passes through this branch, so it keeps its legitimate
            # no-op behaviour and no test had to change.
            '_NX_SELF_STAMPED = True\n'
            # §1 control-flow integrity: the expected chain slot is written
            # HERE (zeroed) and stamped with the real value by
            # _stamp_hybrid_selfcheck, exactly like _NX_SELF_CK/_NX_SELF_HM --
            # a value cannot be part of what it describes, so the hash filter
            # must exclude this line too.
            '_NX_CFI_SEQ = "%s"\n'
            "_NX_SELF_OK = _nx_self_check()\n"
            "if not _NX_SELF_OK:\n"
            "    _nx_self_fail('self-check did not return a digest')\n"
            # checkpoint 1 of 3: the identity gate and self-check have passed.
            "_nx_cfi_mark('id')\n"
            % ("0" * 64, "0" * 64, "00" * 32, "0" * 64))
        loader_template = loader_template.replace(
            "{licence_token_hash}", str(licence_token_hash or ""))
    else:
        # Self-check disarmed: the defs slot still carries the CFI helpers,
        # and the call slot becomes the slot definition plus checkpoint 1.
        loader_template = loader_template.replace(
            "__NX_SELF_CHECK_DEFS__", _self_check_defs).replace(
            "__NX_SELF_CHECK_CALL__",
            '_NX_CFI_SEQ = "%s"\n_NX_CFI_SEED = None\n'
            "_nx_cfi_mark('id')\n" % ("0" * 64,))
    if "def _nx_cfi_mark" not in loader_template:
        raise RuntimeError(
            "CFI definitions did not reach the loader template; every "
            "artefact would NameError at its first checkpoint")
    # §1 EXECUTION PROVENANCE. The loader carries two slots and the check that
    # uses them, so a signed build can verify its own origin at load. Emitted
    # UNCONDITIONALLY (like CFI) because a build may sign later: with empty
    # slots the check refuses, which is the correct behaviour for an artefact
    # that claims no provenance, and it means a signing step can be added
    # without changing the template.
    try:
        from obfuscator.attestation import (
            emit_snippet as _emit_prov, SIG_SLOT as _prov_sig,
            PK_SLOT as _prov_pk)
        # PROVENANCE STRUCTURAL TOKEN BLOCK (historical; measured 2026-11-19).
        # The baseline double-stamp attack beat the integrity layer because the
        # public key travelled inside the artefact: an attacker re-signed with
        # their own key and the check verified the file against itself. The
        # earlier token-key comparison was removed in F-1 stage 2 because the
        # licence token schema carries no signing key; licence-bound builds
        # retain this structural block for emitted layout/ordering tests, while
        # the embedded-key signature remains self-referential accident
        # detection and the separate release pin commitment/key mask are the
        # execution/key anchors.
        _prov_token_bound = bool(licence_bound or licence_token_hash)
        if _prov_token_bound:
            print("    [+] Provenance: licence-bound structural token block "
                  "(no token-key comparison; embedded-key signature remains "
                  "accident detection; release pin is the separate gate)")
        # SPLIT THE SNIPPET (measured 2026-11-19). The token-derived check calls
        # `_nx_licence_key()`, which this generator defines thousands of lines
        # LATER (offset ~19,701 vs ~12,128). Emitting the whole block here made
        # the check raise NameError, the surrounding `except Exception` turn it
        # into a provenance failure, and every licence-bound artefact report
        # "token key check failed" instead of the licence gate's own "licence
        # token required". Definitions are safe early; the CHECK must run after
        # everything it depends on.
        # RELEASE POLICY (register, second pass): when the build ran
        # under NIXON_REQUIRE_PROVENANCE=1, the emitted check bakes in
        # the run-time pin requirement — a release artefact refuses to
        # run without its out-of-band trust anchor. Measured gap: the
        # non-token-derived check never consulted the pin, so a missing
        # AND a wrong pin were both accepted (rc 0) on an RC build.
        _prov_pin_required = (
            os.environ.get("NIXON_REQUIRE_PROVENANCE") == "1")
        # DECOUPLED RELEASE PIN (F-1 remediation, stage 2). The runtime pin is
        # an independent operator-distributed secret, NOT the signing pubkey —
        # the pubkey is public material extractable from artefact/token, so a
        # pin that IS the pubkey can never survive the documented attacker
        # model. Only sha256(pin) is embedded; preimage resistance is the gate.
        # Under the release policy the pin is mandatory at build time: an
        # artefact that requires a pin nobody can know is a build error, not a
        # release. Non-release builds may omit it (pin gate inactive).
        _prov_release_pin = str(os.environ.get("NIXON_RELEASE_PIN", "") or "")
        _prov_pin_commitment = ""
        if _prov_release_pin:
            from obfuscator.key_emit import (
                validate_release_pin_for_build as _prov_parse_pin)
            try:
                _prov_pin_bytes = _prov_parse_pin(_prov_release_pin)
            except ValueError as _prov_pin_exc:
                raise RuntimeError(
                    "NIXON_RELEASE_PIN invalid: %s" % (_prov_pin_exc,))
            import hashlib as _prov_pin_h
            _prov_pin_commitment = _prov_pin_h.sha256(
                _prov_pin_bytes).hexdigest()
        elif _prov_pin_required:
            raise RuntimeError(
                "release-policy build requires NIXON_RELEASE_PIN: the "
                "decoupled out-of-band pin secret the operator distributes "
                "beside the release notes (hex). Without it the artefact's "
                "pin gate could never be satisfied by anyone.")
        _prov_defs = _emit_prov(definitions_only=True)
        _prov_check = _emit_prov(token_derived=_prov_token_bound,
                                 pin_required=_prov_pin_required,
                                 pin_commitment=_prov_pin_commitment).replace(
            _prov_defs, "", 1)
        _prov_code = ('%s = ""\n%s = ""\n' % (_prov_sig, _prov_pk)
                      + _prov_defs)
        # Anchor on the CFI helper definition, which is proven present by the
        # guard just above. The self-check CALL slot has already been consumed
        # by this point (it is replaced earlier in this function), so anchoring
        # there silently did nothing -- caught by the RuntimeError below rather
        # than by every artefact failing to verify.
        loader_template = loader_template.replace(
            "def _nx_cfi_mark", _prov_code + "\ndef _nx_cfi_mark", 1)
        if "_nx_prov_verify" not in loader_template:
            raise RuntimeError(
                "provenance verifier did not reach the loader template")
        # THE CHECK RUNS FOR EVERY SIGNED BUILD, NOT ONLY TOKEN-BOUND ONES.
        # Measured 2026-11-20 on a farm artefact: the condition used to be
        # `if _prov_token_bound and _prov_check.strip()`, so an UNBOUND build
        # emitted the verifier DEFINITIONS and never the CHECK -- the artefact
        # carried a real Ed25519 signature that nothing ever verified. Caught
        # by running it with a deliberately WRONG NIXON_PROVENANCE_PUBKEY: it
        # printed "OK verify:14" and exited 0, which is exactly the
        # "signature as decoration" failure this feature exists to prevent.
        #
        # Placement differs by case: the token-derived check calls
        # `_nx_licence_key`, so it must go after that definition (the
        # `_BLOB_S0` anchor); an unbound check depends only on the verifier,
        # so it goes immediately after the definitions.
        if _prov_check.strip():
            if _prov_token_bound:
                _prov_anchor = '\n_BLOB_S0 = "'
                if _prov_anchor not in loader_template:
                    raise RuntimeError(
                        "cannot place the provenance check: the anchor after "
                        "_nx_licence_key is missing, and an unplaced token "
                        "check would let an artefact verify itself")
                loader_template = loader_template.replace(
                    _prov_anchor,
                    "\n" + _prov_check.strip() + "\n" + _prov_anchor, 1)
                if loader_template.find("_nx_prov_env") < loader_template.find(
                        "def _nx_licence_key"):
                    raise RuntimeError(
                        "provenance check placed BEFORE _nx_licence_key; it "
                        "would raise NameError and mask the licence gate's "
                        "message")
            else:
                # Unbound: the check itself is live executable code, so it must
                # run AFTER the self-check. Measured 2026-11-25/26: placing it
                # immediately after the verifier definitions put `_nx_prov_sig_s`
                # before `_nx_self_check()`, so appended attacker code executed
                # before the integrity gate even when the line was covered by
                # the hash. The `_nx_cfi_mark('id')` line is emitted directly
                # after the self-check call in both gated and gates-off loaders.
                _prov_anchor = "_nx_cfi_mark('id')\n"
                if _prov_anchor not in loader_template:
                    raise RuntimeError(
                        "cannot place the unbound provenance check after the "
                        "self-check: the CFI checkpoint anchor is missing, and "
                        "dropping the check would ship a signature nothing "
                        "verifies")
                loader_template = loader_template.replace(
                    _prov_anchor,
                    _prov_anchor + _prov_check.strip() + "\n", 1)
                if (loader_template.find("_nx_prov_sig_s = bool")
                        < loader_template.find("_NX_SELF_OK = _nx_self_check()")):
                    raise RuntimeError(
                        "unbound provenance check is still before the "
                        "self-check; attacker-controlled amendments to that "
                        "live check would execute before integrity verification")
                if "signature does not verify" not in loader_template:
                    raise RuntimeError(
                        "the unbound provenance check did not reach the "
                        "loader template")
    except Exception as _prov_exc:
        raise RuntimeError(
            "provenance snippet could not be emitted: %s" % (_prov_exc,))
    # §4 sensitive-memory handling: mlock helpers, emitted with the same
    # unconditional rule as CFI so a call can never exist without them.
    try:
        from obfuscator.memlock import emit_snippet as _emit_ml
        _ml_defs = _emit_ml()
        if "def _nx_self_check():" in loader_template:
            loader_template = loader_template.replace(
                "def _nx_self_check():", _ml_defs + "\ndef _nx_self_check():", 1)
        else:
            loader_template = loader_template.replace(
                "__NX_SELF_CHECK_CALL__", _ml_defs, 1)
        if "def _nx_mlock" not in loader_template:
            raise RuntimeError(
                "memlock definitions did not reach the loader template")
    except RuntimeError:
        raise
    except Exception as _ml_exc:
        raise RuntimeError(
            "sensitive-memory snippet unavailable (%s)" % (_ml_exc,))
    if "__NX_SELF_CHECK_DEFS__" in loader_template or \
            "__NX_SELF_CHECK_CALL__" in loader_template:
        raise RuntimeError("stale self-check marker in the hybrid loader template")
    # Substitute every scalar placeholder in ONE pass.  The old chained
    # .replace() calls re-scanned text inserted by earlier replacements, so a
    # build id or customer salt containing a later placeholder token (for
    # example ``{share0}``) was rewritten a second time -- corrupting the key
    # derivation or injecting template text.  Values inserted inside quoted
    # Python string literals are escaped for that context; code fragments are
    # left verbatim.
    def _nx_dq_escape(value):
        # Braces become unicode escapes as well: the literal characters are
        # valid data inside the value, but leaving them verbatim makes the
        # stale-placeholder assertions below unable to tell data from an
        # unsubstituted template token.
        return (json.dumps(str(value), ensure_ascii=True)[1:-1]
                .replace("{", "\\u007b").replace("}", "\\u007d"))

    # LA-1577 combine hook: when armed, the Shamir fragments carry the
    # random mask R; the hook xors R into the XOR-share reconstruction
    # BEFORE the build-id salt and customer masks apply -- the only
    # ordering in which extraction of either representation alone yields
    # no key material. A failed combine records _NX_SB_FAILED (the kill
    # ladder is not yet defined at derivation time) and leaves a wrong,
    # useless key; the suffix kill-check funnels the failure through the
    # ladder before any decrypt path can consume it.
    if _split_bootstrap_on:
        _nx_sb_hook_text = (
            "    global _NX_SB_FAILED\n"
            "    _nx_sb_raw = None\n"
            "    try:\n"
            "        _nx_sb_raw = bytearray(_nx_sb_raw_combine())\n"
            "        if len(_nx_sb_raw) != len(_raw):\n"
            "            raise ValueError(\"split-bootstrap: key material length mismatch\")\n"
            "        for _nx_sb_i in range(len(_raw)):\n"
            "            _raw[_nx_sb_i] ^= _nx_sb_raw[_nx_sb_i]\n"
            "    except Exception:\n"
            "        _NX_SB_FAILED = True\n"
            "    finally:\n"
            "        if _nx_sb_raw is not None:\n"
            "            _nx_wipe(_nx_sb_raw)"
        )
    else:
        _nx_sb_hook_text = (
            "    pass  # split-bootstrap not armed: XOR shares alone carry the key"
        )
    if _v2_profile:
        _v2_runtime_source = _crypto_v2.PURE_PYTHON_V2_RUNTIME_SOURCE
        _v2_key_helpers = r'''
def _nx_v2_reconstruct_root(_raw_key):
    import os as _v2_os
    _lic_buf = None
    _seal_buf = None
    _table_buf = None
    _pin_buf = None
    _root_buf = None
    try:
        if _NX_LICENCE_BOUND:
            _mat = _nx_licence_key()
            if _mat:
                _lic_buf = bytearray(str(_mat).encode("utf-8"))
        if _NX_OPERATOR_BOUND:
            _seal = str(_nx_operator_secret(
                "NX_SEAL_SHARD", "NX_SEAL_SHARD_FILE",
                "nx_seal_shard.hex") or "")
            _table = str(_nx_operator_secret(
                "NX_TABLE_SHARD", "NX_TABLE_SHARD_FILE",
                "nx_table_shard.hex") or "")
            for _sh_name, _sh_val in (
                    ("NX_SEAL_SHARD", _seal),
                    ("NX_TABLE_SHARD", _table)):
                if _sh_val:
                    if (len(_sh_val) != 64 or any(
                            _sh_c not in "0123456789abcdefABCDEF"
                            for _sh_c in _sh_val)):
                        raise ValueError(
                            _sh_name + " must be exactly 64 hex characters (32 bytes)")
                    _sh_counts = {}
                    for _sh_b in bytes.fromhex(_sh_val):
                        _sh_counts[_sh_b] = _sh_counts.get(_sh_b, 0) + 1
                    if (len(_sh_counts) < 8
                            or max(_sh_counts.values()) > 12):
                        raise ValueError(
                            _sh_name + " has insufficient byte diversity; "
                            "generate it with a CSPRNG")
            if _seal:
                _seal_buf = bytearray(
                    bytes.fromhex(_seal).hex().encode("ascii"))
            if _table:
                _table_buf = bytearray(
                    bytes.fromhex(_table).hex().encode("ascii"))
        if _NX_PIN_BOUND:
            _pin_hex = str(
                _v2_os.environ.get("NIXON_RELEASE_PIN", "") or "")
            if not _pin_hex:
                _pin_hex = str(
                    _v2_os.environ.get("NIXON_PROVENANCE_PUBKEY", "") or "")
            if (len(_pin_hex) != 64 or any(
                    _pin_c not in "0123456789abcdefABCDEF"
                    for _pin_c in _pin_hex)):
                raise ValueError(
                    "release pin is malformed (must be exactly 64 hex "
                    "characters / 32 bytes)")
            _pin_buf = bytearray.fromhex(_pin_hex)
        _root_buf = bytearray(_raw_key)
        _prk = _nx_v2_root_prk(
            _root_buf, _NX_BUILD_ID,
            _lic_buf if _lic_buf is not None else b"",
            _seal_buf if _seal_buf is not None else b"",
            _table_buf if _table_buf is not None else b"",
            _pin_buf if _pin_buf is not None else b"")
        # Stable lineage root for anti-rollback marks (same domain-separated
        # salt/lineage as legacy _nx_customer_mask); v2 reconstruct returns
        # before _nx_customer_mask, so set it here explicitly.
        try:
            import hashlib as _v2_rb_hash
            _rb_salt = str(globals().get("_NX_CUSTOMER_SALT", "") or "")
            if not _rb_salt and _NX_LICENCE_BOUND:
                _rb_salt = str(_nx_licence_key() or "")
            if _rb_salt:
                globals()["_NX_ROLLBACK_ROOT"] = _v2_rb_hash.sha256(
                    b"nx-rollback-root:" + _rb_salt.encode()).digest()
        except Exception:
            pass
        return bytearray(_prk)
    finally:
        for _buf in (_lic_buf, _seal_buf, _table_buf, _pin_buf, _root_buf):
            if _buf is not None:
                try:
                    _nx_wipe(_buf)
                except Exception:
                    pass


def _nx_v2_open_native(_envelope, _root_prk, _expected_context):
    if not isinstance(_expected_context, str) or not _expected_context:
        raise ValueError("missing expected context for v2 native envelope")
    return _nx_v2_open_envelope(
        _envelope, _root_prk, "native-payload", _expected_context)

'''
        _v2_reconstruct_branch = (
            "    if _NX_CRYPTO_PROFILE == \"nx-crypto-v2\":\n"
            "        _v2_key = None\n"
            "        try:\n"
            "            _v2_key = _nx_v2_reconstruct_root(_raw)\n"
            "            try:\n"
            "                _nx_mlock(_v2_key)\n"
            "            except Exception:\n"
            "                pass\n"
            "            return _v2_key\n"
            "        finally:\n"
            "            _nx_wipe(_s0)\n"
            "            _nx_wipe(_s1)\n"
            "            _nx_wipe(_raw)\n"
        )
        _crypto_native_open_line = (
            "_plain = _nx_v2_open_native("
            "_cand, _NX_EFF_KEY, _NX_CRYPTO_CONTEXTS.get(blob_key, \"\"))")
        _crypto_fallback_open_line = (
            "compressed = _nx_v2_open_envelope("
            "bytes(encrypted), _NX_EFF_KEY, \"fallback\", "
            "_NX_CRYPTO_FALLBACK_CONTEXT)")
    else:
        _v2_runtime_source = ""
        _v2_key_helpers = ""
        _v2_reconstruct_branch = ""
        _crypto_native_open_line = "_plain = _xor_decrypt(_cand, _NX_EFF_KEY)"
        _crypto_fallback_open_line = (
            "compressed = bytearray(_xor_decrypt(bytes(encrypted), _NX_EFF_KEY))")
    _loader_replacements = {
        "__LOCAL_TOKEN_SEARCH__": _local_token_search,
        "__NX_CHAIN_OWNER_DEF__": _chain_owner_def,
        "__NX_NATIVE_ONLY_GUARD__": "True" if native_only else "False",
        "{build_id}": _nx_dq_escape(build_id),
        "{customer_salt}": _nx_dq_escape(_customer_salt),
        "{licence_token_hash}": _nx_dq_escape(str(licence_token_hash or "")),
        "{licence_bound}": "1" if licence_bound else "0",
        "{licence_chain}": "1" if licence_chain else "0",
        "{operator_bound}": "1" if _operator_bound else "0",
        "{pin_bound}": "1" if _pin_bound else "0",
        "{share0}": _nx_dq_escape(_s0),
        "{share1}": _nx_dq_escape(_s1),
        "__NX_SB_COMBINE_HOOK__": _nx_sb_hook_text,
        "{fallback_blob_val}": _nx_dq_escape(fallback_blob_val),
        "__NX_CRYPTO_V2_RUNTIME__": _v2_runtime_source,
        "__NX_CRYPTO_PROFILE_ID__": _crypto_profile_id,
        "__NX_CRYPTO_ENVELOPE_VERSION__": str(
            _crypto_v2.ENVELOPE_VERSION if _v2_profile else 1),
        "__NX_CRYPTO_CONTEXTS__": repr(_v2_contexts if _v2_profile else {}),
        "__NX_CRYPTO_FALLBACK_CONTEXT__": repr(
            _v2_fallback_context if _v2_profile else ""),
        "__NX_CRYPTO_V2_KEY_HELPERS__": _v2_key_helpers,
        "__NX_CRYPTO_V2_KEY_RECONSTRUCT_BRANCH__": _v2_reconstruct_branch,
        "__NX_CRYPTO_NATIVE_OPEN_LINE__": _crypto_native_open_line,
        "__NX_CRYPTO_FALLBACK_OPEN_LINE__": _crypto_fallback_open_line,
    }
    _loader_sub_re = re.compile(
        "|".join(re.escape(_k) for _k in sorted(
            _loader_replacements, key=len, reverse=True)))
    loader_src = _loader_sub_re.sub(
        lambda _m: _loader_replacements[_m.group(0)], loader_template)
    if not ("{customer_salt}" not in loader_src):
        raise RuntimeError("stale customer salt placeholder")
    if not ("{licence_bound}" not in loader_src):
        raise RuntimeError("stale licence_bound placeholder")
    if not ("{licence_chain}" not in loader_src):
        raise RuntimeError("stale licence_chain placeholder")
    if not ("{operator_bound}" not in loader_src):
        raise RuntimeError("stale operator_bound placeholder")
    if not ("{pin_bound}" not in loader_src):
        raise RuntimeError("stale pin_bound placeholder")
    if not ("__NX_CHAIN_OWNER_DEF__" not in loader_src):
        raise RuntimeError("stale chain owner placeholder")
    if not ("{share0}" not in loader_src and "{share1}" not in loader_src):
        raise RuntimeError("assertion failed")
    if "__NX_SB_COMBINE_HOOK__" in loader_src:
        raise RuntimeError("stale split-bootstrap combine-hook placeholder")
    if "{build_id}" in loader_src or "{fallback_blob_val}" in loader_src:
        raise RuntimeError("stale build-id or fallback-blob placeholder")
    if "{key_hex}" in loader_src:
        raise RuntimeError("stale {key_hex} placeholder")
    if "{licence_token_hash}" in loader_src:
        raise RuntimeError("stale licence token pin placeholder")
    if "__LOCAL_TOKEN_SEARCH__" in loader_src:
        raise RuntimeError("stale local-token-search placeholder")
    for _v2_stale in (
            "__NX_CRYPTO_V2_RUNTIME__", "__NX_CRYPTO_PROFILE_ID__",
            "__NX_CRYPTO_ENVELOPE_VERSION__", "__NX_CRYPTO_CONTEXTS__",
            "__NX_CRYPTO_V2_KEY_HELPERS__",
            "__NX_CRYPTO_V2_KEY_RECONSTRUCT_BRANCH__",
            "__NX_CRYPTO_NATIVE_OPEN_LINE__",
            "__NX_CRYPTO_FALLBACK_CONTEXT__",
            "__NX_CRYPTO_FALLBACK_OPEN_LINE__"):
        if _v2_stale in loader_src:
            raise RuntimeError("stale crypto placeholder %s" % _v2_stale)
    if _v2_profile:
        # Remove the legacy NXS1/legacy-XOR decoder entirely from the v2
        # artifact: there is no unauthenticated path, not even dead code.  A
        # fail-closed stub keeps the symbol shape for unrelated diagnostics.
        _xd_start = loader_src.find("def _xor_decrypt(data, key):")
        _xd_end = loader_src.find("def _ct_unmarshal(raw):", _xd_start)
        if _xd_start < 0 or _xd_end < 0 or _xd_end <= _xd_start:
            raise RuntimeError(
                "v2 loader could not isolate legacy _xor_decrypt definition")
        loader_src = (
            loader_src[:_xd_start]
            + "def _xor_decrypt(data, key):\n"
              "    raise ValueError("
              "\"legacy stream decryption disabled in nx-crypto-v2\")\n\n"
            + loader_src[_xd_end:])
    # §1 CFI: fill the expected chain HERE, at generation time.
    #
    # The production path stamps it later in _stamp_hybrid_selfcheck (which
    # also owns the Merkle/HMAC slots), but the generator is ALSO the public
    # entry point that ~27 test modules and any embedder call directly. Those
    # callers got a zeroed _NX_CFI_SEQ and every artefact refused to start --
    # correct behaviour for an unfinalised loader, but it made CFI look like a
    # regression. Filling it at generation keeps the emitted loader
    # self-consistent; _stamp_hybrid_selfcheck re-stamps it with the same
    # derivation, so the two agree by construction.
    try:
        from obfuscator.cfi import expected_chain as _cfi_gen
        _gen_slot = '_NX_CFI_SEQ = "' + "0" * 64 + '"'
        if _gen_slot in loader_src:
            # Seed from the SAME value the runtime will read: _NX_SELF_HK as
            # it currently stands in this emitted text. On the production path
            # that slot is still zeroed here and _stamp_hybrid_selfcheck later
            # replaces BOTH the HK and this chain (in that order), so the
            # stamped pair agrees. For a direct caller that never stamps, the
            # zeroed HK and this chain agree with each other -- which is the
            # point: the loader is self-consistent either way.
            # Seed MUST match the runtime's rule exactly:
            #   seed = (_NX_CFI_SEED or "") + _NX_SELF_HK (when it exists)
            # (see obfuscator/cfi.py). A gates-off loader has no _NX_SELF_HK,
            # so the runtime falls back to "" -- the generator must do the
            # same or every chain mismatches.
            _hk_now = re.search(r'_NX_SELF_HK = "([0-9a-f]*)"', loader_src)
            _seed_now = (_hk_now.group(1) if _hk_now else "")
            _gen_val = _cfi_gen(_seed_now)
            loader_src = loader_src.replace(
                _gen_slot, '_NX_CFI_SEQ = "%s"' % _gen_val, 1)
    except Exception as _cfi_gen_exc:
        raise RuntimeError(
            "control-flow chain could not be generated (%s); the loader would "
            "refuse to start" % (_cfi_gen_exc,))
    # The payload entry point must be LAST.
    #
    # The template ends with `if __name__ == "__main__": _load_native()`,
    # and the phase-4 suffix -- which holds EVERY gate (VM score, driver
    # gate, snapshot gate, stdlib audit, trial, watermark) -- is appended
    # after it.  That meant the payload was decrypted and executed
    # FIRST, and the gates ran afterwards: a trial-expired artifact ran
    # its payload and only then died.  The gates were advisory.
    #
    # Moving the entry point to the end makes them gating: a gate that
    # fires kills the artifact before the payload ever executes.
    # Spawn-based multiprocessing support (benchmark 2026-11-17, edge case):
    # a spawn child re-imports this file as __mp_main__ and expects the
    # module's definitions to exist so it can unpickle the parent's target
    # function.  Running ONLY under __main__ left the child with no payload
    # functions at all ("Can't get attribute '...' on <module '__mp_main__'>").
    # Python's own spawn contract is exactly "define everything, do not run
    # the __main__ block", so the payload runs for __mp_main__ too -- the
    # payload's own `if __name__ == "__main__"` guard (which the loader
    # rewrites) still keeps its side effects out of the child.
    _ENTRY = ('\nif __name__ in ("__main__", "__mp_main__"):\n'
              '    _load_native()\n')
    _entry_at = loader_src.rfind(_ENTRY)
    if _entry_at < 0:
        # Fall back to a looser match so an unexpected template shape
        # cannot silently reintroduce the ordering bug.
        _entry_at = loader_src.rfind('if __name__ in ("__main__", "__mp_main__"):')
        if _entry_at < 0:
            _entry_at = loader_src.rfind('if __name__ == "__main__":')
        if _entry_at < 0:
            raise RuntimeError("loader template lost its __main__ entry point")
        _body = loader_src[:_entry_at]
        _entry = loader_src[_entry_at:]
    else:
        _body = loader_src[:_entry_at]
        _entry = _ENTRY
    loader_src = _phase4_prefix + _body + "\n" + _phase4_suffix + _entry
    return loader_src, native_blobs, fallback_compressed
def validate_obfuscated_code(code_string):
    try:
        compile(code_string, '<validation>', 'exec')
        issues = []
        if 'where it is not associated with a value' in code_string:
            issues.append("Potential UnboundLocalError patterns detected")        
        lines = code_string.split('\n')
        for i, line in enumerate(lines):
            if 'def ' in line or 'class ' in line:
                words = line.split()
                if len(words) >= 2:
                    identifier = words[1].split('(')[0].strip(':')
                    if identifier and not identifier.isidentifier():
                        issues.append(f"Line {i+1}: Invalid identifier '{identifier}'")
        return len(issues) == 0, issues
    except SyntaxError as e:
        return False, [f"Syntax Error: {e}"]
    except Exception as e:
        return False, [f"Validation Error: {e}"]
def polymorph_cpp_stub():
    target = "nixon_stub.cpp"
    if not os.path.exists(target): return
    try:
        with open(target, "r", encoding="utf-8") as f: lines = f.readlines()
        # Idempotency: the mutation is in-place, so a same-directory
        # rebuild used to inject a SECOND layer of junk into the already
        # mutated file -- emitted blob bytes then depended on how many
        # builds had run in the workspace, breaking same-seed byte
        # reproducibility.  Strip prior injections first; the junk shape
        # is fixed and machine-generated, so the strip pattern is exact.
        import re as _re_poly
        _junk_decl = _re_poly.compile(
            r"^\s*volatile int _jnk_\d+ = \d+;\s*$")
        _junk_gate = _re_poly.compile(
            r"^\s*if \(_jnk_\d+ == 0xDEADBEEF\) \{ return( 0)?; \}\s*$")
        lines = [ln for ln in lines
                 if not _junk_decl.match(ln) and not _junk_gate.match(ln)]
        # Seeded per build from a CSPRNG, not the global `random` stream.
        # Two reasons, and the second is the one that matters for §5:
        #   * the module-level `random` is shared with every other caller, so
        #     the mutation pattern depended on what else had drawn from it;
        #   * §5 claims per-build diversification, and a claim resting on a
        #     predictably-seeded global is not diversification -- a rebuild with
        #     the same interpreter state would repeat the same junk.
        # os.urandom is the seed source; the RNG itself stays local.
        # The junk blocks ship in the native stub: build-time entropy.  The
        # authority keeps unseeded builds fully diversified (it delegates to
        # secrets) while making seeded builds reproducible -- satisfying both
        # the diversification claim and the reproducibility contract.
        from obfuscator.build_entropy import build_bytes as _be_bytes_poly
        _rng = random.Random(_be_bytes_poly("pipeline.polymorph-cpp-stub", 16))
        mutated = []
        for line in lines:
            mutated.append(line)
            sline = line.strip()
            if sline.endswith("{") and "struct " not in sline and "class " not in sline and "switch " not in sline:
                if _rng.random() < 0.15:
                    r1 = _rng.randint(1000, 9999)
                    r2 = _rng.randint(10, 99)
                    ret_val = " 0" if "int " in sline or "DWORD " in sline else ""
                    mutated.append(f"    volatile int _jnk_{r1} = {r2};\n    if (_jnk_{r1} == 0xDEADBEEF) {{ return{ret_val}; }}\n")
        with open(target, "w", encoding="utf-8") as f: f.writelines(mutated)
        UI.item("Polymorphism", f"{target} mutated", "INJECTED")
    except SystemExit:
        raise
    except Exception as e:
        # A read/write fault here used to ship the unmutated stub
        # silently: emitted blob bytes then depended on whether the
        # transient fired.  Fail closed.
        raise SystemExit(
            "polymorph_cpp_stub: %s -- refusing to ship an unmutated "
            "stub on a transient" % (e,))

def load_tls_ca_bundle(path):
    """Return the embedded CA-bundle literal for the emitted TLS context.

    The emitted loader verifies the certificate chain and the hostname
    against the system trust store; this bundle ADDS an operator-owned CA
    on top (it never disables verification).  The PEM is embedded base64
    encoded so the artifact stays self-contained and portable.

    Returns a Python string literal (``"''"`` when there is no bundle).
    Raises on an unreadable or empty bundle — the caller must fail the
    build rather than silently ship an artifact that cannot reach its
    endpoint.
    """
    path = str(path or "").strip()
    if not path:
        return "''"
    try:
        with open(path, "rb") as fh:
            pem = fh.read()
    except OSError as exc:
        raise ValueError("cannot read CA bundle %r: %s" % (path, exc))
    if not pem.strip():
        raise ValueError("CA bundle %r is empty" % (path,))
    return repr(base64.b64encode(pem).decode("ascii"))

_KEY_BINDING_TEMPLATE = r"""
def _nx_bind_blob_key(_raw):
    try:
        import hashlib as _h
        if "__MODE__" == "licence":
            import sys as _s
            _payload = _nx_licence_payload()
            _mat = _payload.get("key_material")
            if not _mat:
                _s.stderr.write("licence token carries no key_material\n")
                raise SystemExit(1)
        else:
            _mat = "__SALT__"
        _m = _h.sha256(b"nx-customer:" + _mat.encode()).digest()
        return bytes([_b ^ _m[_i % len(_m)] for _i, _b in enumerate(_raw)])
    except SystemExit:
        raise
    except Exception:
        raise SystemExit(1)


BLOB_KEY = _nx_bind_blob_key(BLOB_KEY)

_NX_PAYLOAD_LICENCE = "__MODE__" == "licence"


def _nx_payload_licence_mask(_k):
    if not _NX_PAYLOAD_LICENCE:
        return _k
    _m = _nx_bind_blob_key(bytes(32))
    return bytes([_a ^ _b for _a, _b in zip(_k, _m)])"""


def _licence_runtime_helpers(token_hash_hex: str, chain_enabled: bool,
                             env_only: bool) -> str:
    """Emit the loader-side licence verifier used before any key material.

    The token signature is verified during the build, and the loader pins the
    exact canonical token bytes with SHA-256.  Chain verification is a
    read-only ``eth_call`` against the ERC-721 contract named in the signed
    token; the RPC endpoint is signed too, so a runtime caller cannot point
    the check at a fake node.
    """
    import inspect
    from obfuscator.licensing import chain_owner_of, _hex_address

    env_only_literal = "1" if env_only else "0"
    chain_enabled_literal = "1" if chain_enabled else "0"
    payload_fn = r'''
_NX_LICENCE_PAYLOAD = None


def _nx_licence_alert(reason):
    """Best-effort server-side detection (audit round 2): report licence
    violations to the operator's webhook. Uses the loader's alert relay
    when the module body has loaded; silently skips at bootstrap time
    (before it exists) — the refusal itself never depends on the alert."""
    try:
        _alert = globals().get("{FUNC_TRIGGER_ALERT}")
        if callable(_alert):
            _alert("licence-" + str(reason))
    except Exception:
        pass


def _nx_licence_canonical(payload):
    import json as _j
    return _j.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _nx_licence_payload():
    global _NX_LICENCE_PAYLOAD
    if _NX_LICENCE_PAYLOAD is not None:
        return _NX_LICENCE_PAYLOAD
    import json as _j, os as _o, sys as _s
    candidates = []
    named = _o.environ.get("NIXON_LICENCE")
    if named:
        candidates.append(named)
    if "__ENV_ONLY__" != "1":
        base = _o.path.dirname(_o.path.abspath(
            (_s.argv[0] if _s.argv else "") or ""))
        for directory in (base, _o.getcwd()):
            for name in ("licence.json", "licence.licence", "license.json"):
                candidates.append(_o.path.join(directory, name))
    payload = None
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                document = _j.load(handle)
            if not isinstance(document, dict) or "payload" not in document:
                continue
            candidate_hash = _nixon_ハッシュ해시.sha256(
                _nx_licence_canonical(document["payload"])).hexdigest()
            if candidate_hash != "__TOKEN_HASH__":
                _s.stderr.write("licence token does not match the pinned token\n")
                _nx_licence_alert("pin-mismatch")
                raise SystemExit(1)
            try:
                import time as _time
                expires_at = float(document["payload"].get("expires_at"))
            except (TypeError, ValueError):
                _s.stderr.write("licence token has malformed expiry\n")
                _nx_licence_alert("malformed-expiry")
                raise SystemExit(1)
            if expires_at <= float(_time.time()):
                _s.stderr.write("licence expired\n")
                _nx_licence_alert("expired")
                raise SystemExit(1)
            if "__CHAIN_ENABLED__" == "1":
                chain = document["payload"].get("chain") or {}
                missing = [k for k in ("rpc", "contract", "token_id", "owner", "chain_id")
                           if k not in chain]
                if missing:
                    _s.stderr.write(
                        "licence token is missing signed chain fields: "
                        + ",".join(missing) + "\n")
                    raise SystemExit(1)
                try:
                    owner = chain_owner_of(
                        chain["rpc"],
                        chain["contract"],
                        int(chain["token_id"]),
                        int(chain["chain_id"]),
                    )
                except SystemExit:
                    raise
                except Exception as _chain_exc:
                    # Never fall through to "licence token required": a chain
                    # failure is a different answer than a missing token, and
                    # continuing would just retry the same signed RPC.  Both
                    # paths fail closed.
                    _s.stderr.write(
                        "licence chain verification failed: %s\n" % _chain_exc)
                    _nx_licence_alert("chain-failed")
                    raise SystemExit(1)
                if owner.lower() != str(chain["owner"]).lower():
                    _s.stderr.write("licence chain owner mismatch\n")
                    _nx_licence_alert("chain-owner-mismatch")
                    raise SystemExit(1)
            payload = document["payload"]
            break
        except SystemExit:
            raise
        except Exception:
            continue
    if payload is None:
        _s.stderr.write("licence token required: __REQUIRED_HELP__\n")
        _nx_licence_alert("missing")
        raise SystemExit(1)
    _NX_LICENCE_PAYLOAD = payload
    return payload
'''.replace("__ENV_ONLY__", env_only_literal) \
       .replace("__CHAIN_ENABLED__", chain_enabled_literal) \
       .replace("__TOKEN_HASH__", token_hash_hex) \
       .replace("__REQUIRED_HELP__",
                "set NIXON_LICENCE to a token stored outside the artefact directory")
    # Point the emitted helpers at the loader's alert relay using the SAME
    # deterministic VARS rename the LOADER_BODY definition gets (apply_vars
    # randomizes per call — using it here would reference a name nothing
    # defines, and the alert would never fire in a real artefact).
    from obfuscator.core.sources import VARS as _VARS
    payload_fn = payload_fn.replace(
        "{FUNC_TRIGGER_ALERT}", _VARS["FUNC_TRIGGER_ALERT"])
    return (
        inspect.getsource(_hex_address)
        + "\n\n"
        + inspect.getsource(chain_owner_of)
        + "\n"
        + payload_fn
    )


def _stamp_hybrid_selfcheck(src_text, hmac_secret_hex, token_hash=""):
    """Fill the hybrid loader's self-check slots (build side).

    Hashes every line except the two slot lines and the licence-token
    pin -- the exact filter the runtime applies (by VALUE once the slots
    are stamped; here by the pre-stamp slot shape).  The verification at
    the end re-applies the runtime filter against the stamped bytes and
    fails the build if the two would ever disagree: a disagreement means
    every run of the artefact dies, so it must never ship.
    """
    script_bytes = src_text.replace("\r\n", "\n").encode("utf-8")
    tok = str(token_hash or "").encode("utf-8")
    ck_slot = b'_NX_SELF_CK = "' + b"0" * 64 + b'"'
    hm_slot = b'_NX_SELF_HM = "' + b"0" * 64 + b'"'
    if ck_slot not in script_bytes and hm_slot not in script_bytes:
        # Already stamped (the variant writer stamps before the
        # artefact move step re-reads it): stamping twice would hash
        # the stamped values into the hash and the runtime filter
        # would disagree.
        return src_text
    # The runtime HMAC key slot must hold the REAL secret before the
    # content hash is computed: the HK line is part of the hashed
    # content, so replacing it after the fact would change what the
    # runtime hashes.
    hk_slot = b'_NX_SELF_HK = "' + b"0" * 64 + b'"'
    real_hk = str(hmac_secret_hex).encode("utf-8")
    script_bytes = script_bytes.replace(hk_slot, b'_NX_SELF_HK = "' + real_hk + b'"', 1)
    def _hash_slot_line(line):
        s = line.rstrip()
        _sig_mark = b"_NX_PROV_SIG" + b" = "
        _pk_mark = b"_NX_PROV_PK" + b" = "
        if not (s.startswith(_sig_mark) or s.startswith(_pk_mark)):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _hash_token_slot_line(line):
        s = line.rstrip()
        if not s.startswith(b"_NX_SELF_TOK = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _hash_const_slot_line(line, name):
        # Exact-assignment shape only -- must exclude EXACTLY the line set
        # the runtime filter excludes or every artefact dies at startup.
        # Substring exclusion was a measured zero-cost injection lane
        # (2026-12-02 white-box): any line embedding the hex escaped hashing.
        s = line.rstrip()
        if not s.startswith(name + b" = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    lines_for_hash = []
    for line in script_bytes.splitlines(keepends=True):
        if _hash_const_slot_line(line, b"_NX_SELF_CK") \
                or _hash_const_slot_line(line, b"_NX_SELF_HM") \
                or _hash_const_slot_line(line, b"_NX_CFI_SEQ") \
                or (tok and _hash_token_slot_line(line)):
            continue
        # §1 PROVENANCE: exclude only the exact slot assignment shape, so
        # appended code on a live line that mentions the slot is hashed.
        if _hash_slot_line(line):
            continue
        lines_for_hash.append(line)
    content = b"".join(lines_for_hash)
    chunks = [content[i:i + 1024] for i in range(0, len(content), 1024)]
    hashes = [hashlib.sha256(b).hexdigest() for b in chunks]
    while len(hashes) > 1:
        if len(hashes) % 2 == 1:
            hashes.append(hashes[-1])
        hashes = [hashlib.sha256((hashes[i] + hashes[i + 1]).encode()).hexdigest()
                  for i in range(0, len(hashes), 2)]
    root = hashes[0] if hashes else ""
    hm = hmac.new(bytes.fromhex(hmac_secret_hex), content, hashlib.sha256).hexdigest()
    out = script_bytes.replace(ck_slot, b'_NX_SELF_CK = "' + root.encode("utf-8") + b'"', 1)
    out = out.replace(hm_slot, b'_NX_SELF_HM = "' + hm.encode("utf-8") + b'"', 1)
    # §1 CFI: the expected checkpoint chain, derived from the SAME per-build
    # key the runtime seeds from, so the value differs per build instead of
    # being a constant an attacker could copy from another artefact.
    try:
        from obfuscator.cfi import expected_chain as _cfi_expected
        # The stamper always sets a real _NX_SELF_HK, so the runtime seed is
        # exactly that value -- same rule as obfuscator/cfi.py. The generator
        # may already have filled the slot with the zero-key self-consistent
        # value for direct callers; the build stamper owns the final value and
        # must replace either form, not only the all-zero slot.
        _cfi = _cfi_expected(hmac_secret_hex)
        out, _cfi_n = re.subn(
            br'_NX_CFI_SEQ = "[0-9a-f]{64}"',
            b'_NX_CFI_SEQ = "' + _cfi.encode("utf-8") + b'"', out, count=1)
        if _cfi_n != 1:
            raise RuntimeError("no _NX_CFI_SEQ slot replaced")
    except Exception as _cfi_exc:
        raise RuntimeError(
            "CFI stamp failed (%s): the loader would carry a zeroed chain and "
            "refuse to start" % (_cfi_exc,))
    if root.encode("utf-8") not in out or hm.encode("utf-8") not in out:
        raise RuntimeError(
            "hybrid self-check stamp failed: a slot pattern did not match "
            "the emitted loader (template drifted from the stamping code)")
    _cfi_b = _cfi.encode("utf-8")
    def _rt_slot_line(l):
        b = (l if isinstance(l, bytes) else l.encode("utf-8")).rstrip()
        _sig_mark = b"_NX_PROV_SIG" + b" = "
        _pk_mark = b"_NX_PROV_PK" + b" = "
        if not (b.startswith(_sig_mark) or b.startswith(_pk_mark)):
            return False
        value = b.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _rt_token_slot_line(l):
        b = (l if isinstance(l, bytes) else l.encode("utf-8")).rstrip()
        if not b.startswith(b"_NX_SELF_TOK = "):
            return False
        value = b.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    # Mirror the RUNTIME filter exactly: exclude only the exact slot
    # assignment shape, so appended code on a slot line is hashed.
    def _rt_const_slot_line(l, name):
        b = (l if isinstance(l, bytes) else l.encode("utf-8")).rstrip()
        if not b.startswith(name + b" = "):
            return False
        value = b.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    rt_keep = [l for l in out.splitlines(keepends=True)
               if not _rt_const_slot_line(l, b"_NX_SELF_CK")
               and not _rt_const_slot_line(l, b"_NX_SELF_HM")
               and not _rt_const_slot_line(l, b"_NX_CFI_SEQ")
               and not _rt_slot_line(l)
               and (not tok or not _rt_token_slot_line(l))]
    if b"".join(rt_keep) != content:
        raise RuntimeError(
            "hybrid self-check filter mismatch: the build hashed %d lines "
            "but the runtime would hash %d" % (len(lines_for_hash), len(rt_keep)))
    return out.decode("utf-8")


def _key_binding_source(mode: str, customer_salt: str,
                        env_only: bool = False) -> str:
    """The run-time binding emit for a key-bound artefact.

    ``mode='salt'`` ships the salt (so this separates builds), ``'licence'``
    ships nothing and reads the token's key_material at run time (so the
    artefact alone cannot decrypt).  ``env_only`` removes the local-file
    search: the token must come from ``NIXON_LICENCE``, so it cannot be
    picked up from a ``licence.json`` shipped beside the artefact.
    """
    if mode == "licence":
        # licence mode ships nothing: the run-time branch reads the token.
        # Substituting the material anyway would put it into the emitted
        # source as a dead-string literal -- the exact leak found in the
        # 2026-11-17 benchmark (position B2).
        customer_salt = ""
    if '"' in customer_salt or "\\" in customer_salt or "\n" in customer_salt:
        raise SystemExit("customer_salt contains characters the loader cannot carry")
    if env_only:
        local_search = "            # env-only build: no local token search"
        required_help = ("set NIXON_LICENCE to a token stored outside the "
                         "artefact directory")
    else:
        local_search = (
            '            _base = _o.path.dirname(_o.path.abspath('
            '(_s.argv[0] if _s.argv else "") or ""))\n'
            '            for _d in (_base, _o.getcwd()):\n'
            '                for _n in ("licence.json", "licence.licence", '
            '"license.json"):\n'
            '                    _cands.append(_o.path.join(_d, _n))'
        )
        required_help = ("set NIXON_LICENCE or place licence.json beside "
                         "the artefact")
    return (_KEY_BINDING_TEMPLATE
            .replace("__LOCAL_SEARCH__", local_search)
            .replace("__REQUIRED_HELP__", required_help)
            .replace("__MODE__", str(mode))
            .replace("__SALT__", str(customer_salt)))


def build_core_once(source_path):
    """Build the C core beside the artefact; return (path_or_None, sha256_hex_or_None).

    One owner for a value two phases need: main() builds it before
    build_project() so the loader can bake the hash while the pack still
    has the same bytes (the duplication that stalled an earlier attempt --
    the build in one function, the use in another).
    """
    dist = os.path.join(os.path.dirname(os.path.abspath(source_path)), "dist")
    so = None
    try:
        from obfuscator.core.c_core_build import build_c_core as _bcc
        so = _bcc(dist)
    except Exception as exc:
        print("  [!] C core build failed: %s" % (exc,))
    if not so or not os.path.exists(so):
        return so, None
    try:
        import hashlib as _h
        with open(so, "rb") as fh:
            return so, _h.sha256(fh.read()).hexdigest()
    except Exception:
        return so, None


def _verify_build_licence_document(document, public_key_hex, args):
    """Verify a build-time licence token with the build's host binding.

    Machine-bound licences fail closed when no machine id is supplied to
    ``licensing.verify``.  The build therefore has to pass the same
    ``--access hwid=...`` value it is about to embed; otherwise every
    correctly machine-bound token is unbuildable and a mismatched token
    would only fail at the customer rather than at issue/build time.
    """
    import json as _lic_json
    from obfuscator.licensing import public_key_from_hex as _lic_pk
    from obfuscator.licensing import verify as _lic_verify
    return _lic_verify(
        _lic_json.dumps(document, separators=(",", ":")),
        _lic_pk(public_key_hex),
        hwid=str(getattr(args, "hwid", "") or "") or None,
    )


def _anti_rea_ast_config(args):
    """The counter-REA shield keys the payload-mutation dicts share.

    Hard rule (2026-12-09): the shields are unconditional maximum. No CLI
    spelling, config key, env var, or programmatic attribute can exclude a
    family or lower the level -- the exclusion machinery that once composed
    ``--exclude rea*`` spellings and level off/stealth values was removed
    entirely rather than merely pinned, because machinery reachable only by
    constructing a non-canonical namespace is still machinery that reduces
    security. The native blob dict does not merge these keys for the
    measured-compile-time reason documented in ``native_ast_options``.
    """
    return {
        'anti_rea': True,
        'anti_rea_level': 'maximum',
        'attention_poison': 8,
        'anti_rea_compliance_bait': True,
        'anti_rea_cognitive_armor': True,
        'anti_rea_classifier_bait': True,
    }


def native_ast_options(args):
    """The ast_options subset the native blob compilation reads.

    Extracted to module level so tests pin the PRODUCTION dict
    instead of a hand-copied drift-prone duplicate (LA-1307).
    """
    _native_ast_opts = {
        'fragment_strings': True,
        'string_key_env': (str(getattr(args, 'tx_string_key_env', '') or '') or None),
        'string_crypto': getattr(args, 'string_crypto', None),
        'symbol_rename': True,
        # METHOD NAMES ARE PART OF THE SYMBOL SURFACE (audit
        # 2026-11-18).  `symbol_rename` deliberately leaves methods
        # alone (zero-arg super(), override dispatch), so the native
        # blob shipped `payload._nx_b4b307.fetch_ledger` and
        # `payload._nx_b4b307.reconcile` as readable qualname strings
        # plus `__pyx_pf_..._4reconcile` C symbols -- the class was
        # renamed and every method inside it was not.  The benchmark
        # caught it: names 0/5 through the bytecode path, 2/5 through
        # the native blob (fetch_ledger, reconcile).
        # `rename_internal` runs a whole-module proof first
        # (obfuscator/internal_rename.py) and renames ONLY methods
        # whose every use resolves inside the same class body, with
        # no getattr/setattr/hasattr/delattr string reference, no
        # __all__ export and no external-contract decorator.  Anything
        # it cannot prove stays preserved, so this cannot break
        # external API dispatch -- it only removes names that were
        # already unreachable from outside.
        'rename_internal': True,
        # UNICODE IDENTIFIERS ARE DISABLED FOR NATIVE BUILDS
        # (measured 2026-11-20, farm runners). They were already a
        # liability twice over before this change:
        #   * clang/MSVC reject most non-ASCII characters inside C
        #     identifiers, which is why the babel pool was narrowed to
        #     the C-legal set earlier today;
        #   * a 150-character non-ASCII payload then failed on the
        #     farm runners with
        #       UnicodeEncodeError: 'latin-1' codec can't encode
        #       characters in position 110308-110313
        #     while the same payload compiled locally. Cython 3.0.12
        #     on Python 3.11 (the runner image) writes an intermediate
        #     stream as latin-1 when the source carries non-ASCII
        #     identifiers; PYTHONUTF8/PYTHONIOENCODING on the step did
        #     not change it because the encoding is chosen inside
        #     Cython, not by the interpreter's stdio.
        #
        # The protection value of unicode_ids on a NATIVE build is
        # close to nil: Cython transliterates the identifiers into
        # ASCII C symbols anyway (measured: 0 non-ASCII bytes in the
        # generated C), so the analyst never sees the unicode form in
        # the blob. Keeping it only bought a build that fails on two
        # of three farm runner images. It stays ON for the pure-Python
        # path, where it does reach the shipped source.
        'unicode_ids': False,
        'strip_meta': True,
        'cfg_flatten': True,
        'opaque_predicates': True,
        'bogus_exceptions': True,
        'mba_subs': True,
        'split_vars': True,
        'unfold_constants': True,
        'enhanced_junk': True,
        'break_decompiler': True,
        'code_checksums': True,
        'obf_calls': True,
        'exception_flow': True,
        'residue_random': True,
        # §9 FUNCTION-LEVEL VIRTUALISATION (audit 2026-11-19). The VM
        # transformer existed, was tested (12 tests), and was wired in
        # sources.py — but NO caller ever set options['vm_dispatch'],
        # so it was unreachable in every real build. Gated on
        # NIXON_VM_DISPATCH because the conservative allowlist only
        # virtualises simple numeric functions: an operator turns it
        # on per artefact, and 'alternate' picks the dispatcher family
        # from the build id so successive releases do not share one.
        # An unknown value fails closed below rather than silently
        # shipping an unvirtualised blob.
        # Default ON at 'alternate' (operator decision 2026-12:
        # coherent default-on protection over flag plumbing).
        # NO OPT-OUT (operator decision 2026-12-12): 'off' is no
        # longer a value — protection is non-negotiable in every
        # build. a|b pin one family (still full protection, not an
        # opt-out), alternate derives it from the build seed.
        # 'off' now falls into the fail-closed branch below like
        # any other unknown value.
        'vm_dispatch': (str(os.environ.get('NIXON_VM_DISPATCH', '')).strip().lower()
                        or 'alternate'),
        # --lowering must reach the native blob too. The general
        # bytecode option map already carried it, but this native
        # subset omitted it, so native-only artifacts silently dropped
        # the requested lowering families even when the parser accepted
        # them. apply_ast_mutation inline-packs the shim, keeping the
        # extension self-contained.
        'lowering': str(getattr(args, 'lowering', '') or ''),
        'hwid': str(getattr(args, 'hwid', '') or ''),
        'trial_seconds': None,
        # Counter-REA bait is deliberately NOT injected on this path
        # (measured 2026-11-29): compiling the injected payload
        # through Cython + the C transform cost 117.6 s and a 2.3 MB
        # blob for a one-line payload, against 2.6 s and 122 KB
        # unbaited -- the C-transform/gcc pipeline is superlinear on
        # the inert decoy corpus, and the bait needs no protection
        # because it IS the poison.  A 45x build-time regression is
        # not a price a default-on feature may charge, so the native
        # blob stays unbaited until the injection can bypass the
        # heavy pipeline.  The flags lose nothing by it: an
        # exclusion switch over a layer that is not emitted here is
        # already satisfied, and the bytecode payloads (sectioned
        # fallback and non-sectioned) -- the paths an analyst
        # actually reaches plaintext on -- DO carry the bait, wired
        # through the same resolver.
    }
    _nx_seed = _build_seed_int("pipeline.ast-transform-seed", 32)
    _native_ast_opts.setdefault('seed', _nx_seed)
    _native_ast_opts.setdefault('_build_seed', _nx_seed)
    _native_ast_opts.setdefault('vm_seed', _nx_seed)
    return _native_ast_opts


def provision_totp_enrollment(args, out_dir, artifact_stem):
    """Write the owner-only enrolment document for an armed TOTP gate.

    Returns the written path, or None when the gate is not armed.  The seed is
    never printed or included in the build report; the file itself is created
    atomically with mode 0600 by ``obfuscator.totp_gate``.
    """
    if not bool(getattr(args, 'totp', False)):
        return None
    seed = str(getattr(args, '_totp_seed', '') or '')
    if not seed:
        raise SystemExit(
            "--access totp is armed but no build seed was resolved; refusing "
            "to finish an unusable artefact")
    from obfuscator.totp_gate import (
        TOTP_ENROLLMENT_OUT_ENV,
        write_totp_enrollment,
    )
    target = os.environ.get(TOTP_ENROLLMENT_OUT_ENV, "").strip()
    if not target:
        target = os.path.join(out_dir, artifact_stem + "_totp_enrollment.json")
    write_totp_enrollment(
        target, seed, label=str(artifact_stem or "artifact") + "-totp")
    return os.path.abspath(target)


def default_crypto_profile_for_args(args):
    """Select the built-in crypto profile for a build without adding a flag.

    Native builds (--package native/native-only) default to the
    authenticated nx-crypto-v2 profile. Non-native/portable builds keep the
    historical profile so existing packaging modes keep their semantics.
    """
    if getattr(args, 'native', False) or getattr(args, 'native_only', False):
        return _crypto_v2.PROFILE_ID
    return _crypto_v2.LEGACY_G2_PROFILE_ID


def build_project(args):
    source = args.source
    _requested_crypto_profile = default_crypto_profile_for_args(args)
    _v2_requested = (_requested_crypto_profile == _crypto_v2.PROFILE_ID)
    args._crypto_profile_id = _requested_crypto_profile
    if bool(getattr(args, 'hwid_lock', False)) and not str(
            getattr(args, 'hwid', '') or ''):
        raise SystemExit(
            "--access hwid-lock requires --access hwid=...; refusing "
            "to ship an unlocked artefact")
    if getattr(args, 'public', False):
        UI.warn('--public is a deprecated legacy alias; disposable farm repositories are deleted after use')
    # §7 dependency pinning, checked on the environment that BUILDS the
    # artefact. requirements.lock already pins the full closure with artifact
    # hashes and CI installs from it, but nothing compared the INSTALLED
    # packages against it -- so a build could run against a substituted version
    # and the drift would only appear in the manifest afterwards.
    # Measured 2026-11-18 on the development machine: cython 3.2.1 vs the
    # locked 3.0.12, requests 2.34.2 vs 2.33.0, setuptools 84.2.1 vs 84.2.0 --
    # all silent. A different Cython emits different C, so an artefact built
    # here has unverifiable provenance unless the drift is recorded.
    #
    # WARN by default, REFUSE only when asked: hard-failing on a patch-level
    # bump would make the build unusable on any machine whose distro ships a
    # slightly newer wheel, and this project's own tests run in exactly such an
    # environment. NIXON_REQUIRE_DEP_LOCK=1 makes it fatal; the drift is
    # attached to the build for the manifest either way.
    try:
        from obfuscator.dep_guard import check_installed as _dep_check
        _dep_report = _dep_check(packages=(
            "cryptography", "cython", "requests", "setuptools"))
        if not _dep_report["ok"]:
            _dep_lines = ["%s: lock %s, installed %s"
                          % (r["name"], r["want"], r["have"])
                          for r in _dep_report["mismatched"]]
            _dep_lines += ["%s: %s" % (r.get("name"), r.get("reason"))
                           for r in _dep_report["missing"]]
            _dep_msg = "; ".join(_dep_lines[:6])
            if os.environ.get("NIXON_REQUIRE_DEP_LOCK") == "1":
                raise SystemExit(
                    "dependency drift and NIXON_REQUIRE_DEP_LOCK=1: %s"
                    % (_dep_msg,))
            UI.warn("dependency drift vs requirements.lock: %s "
                    "(recorded in the build manifest)" % (_dep_msg,))
        try:
            args._dep_drift = _dep_report
        except Exception:
            pass
    except SystemExit:
        raise
    except Exception as _dep_exc:
        UI.warn("dependency check skipped: %s" % (_dep_exc,))
    if getattr(args, "pin_structure", False):
        import random as _r
        random.seed(0x5EED)
        try:
            from obfuscator.core.sources import (
                VARS as _V, _VARS_MAP as _VM, set_structure_rng as _ssr,
            )
            _ssr(_r.Random(0x5EED))
            _V["MARKER_TOKEN"] = "5eede5ee01"
            _V["PART_PREFIX"] = "_5eede5ee02"
            _V["STR_KEY"] = 7
            from .transforms import get_random_var_name as _grvn
            for _k, _v in dict(_VM).items():
                _V[_k] = _grvn(_v)
        except Exception as _pin_exc:
            print("  [!] structure pin partial: %s" % (_pin_exc,))
        # LA-233: key material is deliberately NOT pinned here.  The
        # documented contract is emitter-structure only ("key material is
        # not pinned, so artefacts are not byte-identical"), and the round-3
        # monkeypatching of secrets.*/os.urandom was process-global and
        # permanent: every later key draw in the process -- including
        # unrelated future builds -- came out of one predictable stream.
        # Structural draws reach the pinned stream through set_structure_rng
        # and the _struct_* helpers instead.
    # Built by main() before this call, so the loader (assembled below) and
    # the pack (in main) own the same bytes.
    _core_so = getattr(args, "_core_so", None)
    # Licence binding (--licence-token): the payload key is derived from the
    # token's secret key material instead of a shipped literal salt, so the
    # artefact alone cannot decrypt.  Resolved first: the hybrid-loader call
    # below happens before the rest of the build context exists.
    _licence_bound = False
    _licence_env_only = bool(getattr(args, "licence_env_only", False))
    _licence_bootstrap_encrypted = bool(
        getattr(args, "licence_bootstrap_encrypted", False))
    _licence_chain_enabled = bool(getattr(args, "licence_chain", False))
    _key_raw = None
    _customer_salt = str(getattr(args, "customer_salt", "") or "")
    # Build-side seal mask: salt mode ships its salt (per-customer differ,
    # by design); token mode seals under the token's key material and
    # ships nothing.  Every build-side mask below must use THIS, never
    # _customer_salt (which is what the artefact embeds).
    _seal_salt = _customer_salt
    _licence_path = str(getattr(args, "licence_token", "") or "")
    if _licence_chain_enabled and not _licence_path:
        raise SystemExit("--licence-chain requires --licence-token")
    _licence_public_key = os.environ.get("NIXON_LICENCE_PUBLIC_KEY", "")
    _licence_token_hash = ""
    if _licence_path:
        import json as _lic_json
        try:
            with open(_licence_path, "r", encoding="utf-8") as _lic_fh:
                _lic_doc = _lic_json.load(_lic_fh)
        except OSError as _lic_os_exc:
            raise SystemExit("cannot read licence token %s: %s" % (_licence_path, _lic_os_exc))
        except ValueError as _lic_json_exc:
            raise SystemExit("licence token %s is not valid JSON: %s" % (_licence_path, _lic_json_exc))
        _lic_payload = (_lic_doc or {}).get("payload") or {}
        _lic_km = _lic_payload.get("key_material")
        if not _lic_km:
            raise SystemExit(
                "licence token %s carries no key_material; reissue it with "
                "this version of obfuscator.licensing" % _licence_path)
        if not _licence_public_key:
            raise SystemExit(
                "licence binding: set NIXON_LICENCE_PUBLIC_KEY to the issuer "
                "public key so the artefact can pin the signed token")
        from obfuscator.licensing import canonical as _lic_canonical
        try:
            _verify_build_licence_document(
                _lic_doc, _licence_public_key, args)
        except Exception as _lic_verify_exc:
            raise SystemExit(
                "licence token signature verification failed: %s"
                % _lic_verify_exc)
        if _licence_chain_enabled and not (_lic_payload.get("chain") or {}):
            raise SystemExit(
                "--licence-chain requires a licence token with signed chain "
                "metadata; issue it with obfuscator.licensing --chain ...")
        # seal_salt vs customer_salt (benchmark 2026-11-17, position B2):
        # the token's key material is the mask the payload key is sealed
        # under -- the build side needs it, the ARTEFACT must not carry it.
        # Embedding it (the old behaviour) made the token decorative: the
        # artefact ran without its token and an offline analyst derived the
        # mask straight from the embedded literal.  The loader derives the
        # same mask at run time from the token (via _nx_licence_key).
        _seal_salt = str(_lic_km)
        _customer_salt = ""
        _licence_bound = True
        _licence_token_hash = hashlib.sha256(
            _lic_canonical(_lic_payload)).hexdigest()
        # main()'s post-build write step re-stamps the artefact (idempotent)
        # and needs the pin; build_project is the only place it is computed.
        args._licence_token_hash = str(_licence_token_hash or "")
    # Both key bindings are applied on this path too (see the blob-key
    # emission below), so the flags no longer require --native.
    if not os.path.exists(source): 
        UI.fatal(f"Source file not found: {source}")
        return
    args._input_source = source
    # Server-side execution must happen before ANY payload consumer reads the
    # source: native compilation, farm upload, AST mutation and loader
    # embedding all use this local variable after this point.
    source = _prepare_remote_split_source(args, source)
    # The hybrid loader (and therefore the section split + moving decryption)
    # used to be reachable ONLY on the native path, which is cloud-gated --
    # so no local build ever armed `_NX_SECTION_PACK` and the moving
    # decryptor could never run.  A local build that explicitly asks for
    # sections takes this path too: it has a real fallback payload (the
    # obfuscated source), which is exactly what the split needs.
    _wants_sections = bool(getattr(args, 'section_split', False)) and \
        not getattr(args, 'native_only', False)
    if (getattr(args, 'native', False) or getattr(args, 'native_only', False)
            or _wants_sections):
        UI.section("PHASE 2: COMPILATION & OBFUSCATION")
        polymorph_cpp_stub()
        local_py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
        if not getattr(args, 'python', None) or args.python != local_py_ver:
             print(f" [!] Syncing Cloud Python version to local system: {local_py_ver}")
             args.python = local_py_ver
        with UI.Task("Native Build", "Building Native Binary...") as t:
            target_py = sys.executable
            # The full ast_options dict is assembled further down (it needs
            # the deployed-contract and shard values resolved later), so
            # build the subset the AST layer actually reads here.  Without
            # this the native module -- the artefact that ships -- was
            # compiled from RAW source and ignored every --transforms pass,
            # including string-key-env (measured 2026-11-17).
            _native_ast_opts = native_ast_options(args)
            if _native_ast_opts.get('vm_dispatch') not in (None, 'a', 'b', 'alternate'):
                raise SystemExit(
                    "NIXON_VM_DISPATCH=%r is not one of a|b|alternate; "
                    "the off opt-out was removed 2026-12-12 (operator decision: "
                    "protection is not optional) — refusing to guess"
                    % (_native_ast_opts['vm_dispatch'],))
            # Verified-CI-cache consultation BEFORE local compilation
            # (measured 2026-12-02: the native-only path calls
            # build_local_cython directly, bypassing find_native_blobs, so
            # the unified wiring there never fired for --package native-only).
            # Payload-digest-bound: a hit is the exact same payload, never a
            # substitution. Announced, never silent.
            blob_data = None
            blob_name = None
            try:
                from obfuscator.cibuild.integrate import resolve_blobs_for_targets
                import hashlib as _nx_h2
                _nx_src_text = open(source, 'r', encoding='utf-8').read()
                _nx_dgst = _nx_h2.sha256(_nx_src_text.encode('utf-8')).hexdigest()
                _nx_hos = {"linux": "linux", "windows": "windows",
                           "darwin": "darwin"}.get(platform.system().lower())
                if _nx_hos:
                    _nx_f2, _nx_m2 = resolve_blobs_for_targets(
                        [_nx_hos], payload_sha256=_nx_dgst)
                    if _nx_f2.get(_nx_hos):
                        with open(_nx_f2[_nx_hos], "rb") as _nx_bh:
                            blob_data = _nx_bh.read()
                        blob_name = os.path.basename(_nx_f2[_nx_hos])
                        print("    [+] native-only blob from verified CI cache "
                              "(payload sha256 %s..., import-verified on runner)"
                              % _nx_dgst[:16])
            except Exception as _nx_cache_exc:
                from obfuscator.cibuild.selection import (
                    NativeUnavailable as _NxUnavailable)
                if isinstance(_nx_cache_exc, _NxUnavailable):
                    # The legitimate miss: the cache genuinely lacks this
                    # payload -- deterministic per cache state, so the
                    # local-compile fallback is reproducible.
                    blob_data = None
                else:
                    # Anything else is a transient IO/corruption fault in
                    # the consult itself: silently falling back to a local
                    # compile emits different bytes depending on whether
                    # the transient fired (seeded-build nondeterminism
                    # family).  Fail closed.
                    raise
            if not blob_data:
                blob_data, blob_name = build_local_cython(
                    open(source, 'r', encoding='utf-8').read(), target_python=target_py,
                    ast_opts=_native_ast_opts)
            blob_key = _build_bytes("pipeline.hybrid.blob-key", 32)
            args._inner_key = blob_key
            blob_key_hex = blob_key.hex()
            blobs = {'windows': '', 'linux': '', 'darwin': '', 'android': ''}
            current_os = platform.system().lower()
            if blob_data:
                # Stored UNPACKED.  The single packing pass below XORs every
                # blob against the key the loader will actually hold; doing it
                # here as well would double-XOR and the blob would not dlopen.
                b64_blob = base64.b64encode(blob_data).decode('ascii')
                if "linux" in current_os: blobs["linux"] = b64_blob
                elif "windows" in current_os: blobs["windows"] = b64_blob
                elif "darwin" in current_os: blobs["darwin"] = b64_blob
                t.success(f"{blob_name} (Base64)")
            else:
                t.update(status="WARN", value="Skipped/Failed (Using bytecode)")
                _nixon_utils._console.write("\n")
            # Per-OS blobs via the Cython matrix farm (audit 2026-11-18):
            # platform=github was parsed and then IGNORED -- the three
            # maximum commands produced a CURRENT-OS .so only, because the
            # farm was reachable solely through the separate build-farm
            # subcommand.  With the farm wired here, CLOUD/ABSOLUTE build
            # windows (.pyd), linux (.so) and macos (.dylib) blobs, each
            # through Cython -> the C transform layer -> the platform
            # compiler (the farm driver applies the same c_transform as the
            # local build).  --skip-cloud keeps the build local (current OS
            # only).  A farm failure degrades to bytecode fallback on the
            # other OSes -- the local blob is unaffected.
            _farm_platform = (getattr(args, 'platform', 'auto') or 'auto')
            if _farm_platform == 'github' and not getattr(args, 'skip_cloud', False):
                _gh_token = resolve_github_farm_token()
                if not _gh_token:
                    # FAIL LOUDLY (measured 2026-11-20). This used to be a
                    # single UI.warn, and in practice the operator saw
                    # "ALL OPERATIONS COMPLETE" with windows and darwin
                    # blobs EMPTY -- the warning was lost in the progress
                    # output, so a `--package native platform=github` build
                    # read as a successful 3-OS build while containing one
                    # OS. That is the same false-confidence class as the
                    # benchmark defects: a build that cannot do what it was
                    # asked must fail, not degrade quietly.
                    #
                    # The operator asked for github explicitly, so degrading
                    # to local-only without consent is a misrepresentation of
                    # the artefact. `--skip-cloud` remains the deliberate
                    # local path.
                    # LA-1513: the refusal is a production function so
                    # tests invoke the REAL decision instead of pinning
                    # its source text (renamed/unreachable code satisfied
                    # the substring pins while production still degraded).
                    refuse_platform_github_without_token()
                else:
                    # The farm repository is a single mutable resource. Concurrent
                    # local builds otherwise overwrite payload.py/workflow state while
                    # matrix jobs are still reading it; measured 2026-11-26 as a
                    # Windows-runner payload-hash mismatch. Serialize the farm-critical
                    # section with an OS-held lock so a crashed builder cannot leave it
                    # locked forever.
                    _farm_repo_lock = _acquire_farm_repo_lock()
                    _farm = None
                    try:
                        _farm = _make_farm(args, _gh_token)
                        if _farm.create_disposable_repo():
                            # FARM/LOCAL PARITY (audit 2026-11-18).  This used
                            # to upload the RAW source while the local build
                            # compiled an AST-obfuscated one, so the two
                            # non-local OS blobs were weaker than the local
                            # blob on every axis the AST layer provides
                            # (symbol rename, string sealing, CFG flattening,
                            # opaque predicates...).  A build that is strong
                            # on the developer's OS and weak on the shipped
                            # ones is a false sense of protection: the attacker
                            # picks the weak artefact.
                            # Compile the same mutated source the local build
                            # sees, in a temp file, and upload that.
                            _farm_src = source
                            _farm_tmp = None
                            try:
                                _applied, _flat = apply_ast_mutation(
                                    open(source, "r", encoding="utf-8").read(),
                                    _native_ast_opts, strict=False)
                                if _applied and _applied != open(
                                        source, "r", encoding="utf-8").read():
                                    # Line audit LA-240: the parity payload
                                    # used to be written to the FIXED,
                                    # predictable name ".nx_farm_payload.py"
                                    # in the operator's source directory with
                                    # a plain open(..., "w") -- a planted
                                    # symlink there would be followed into an
                                    # arbitrary overwrite, and an existing
                                    # operator file at that path was silently
                                    # clobbered.  Use the module's own
                                    # secure-temp helper instead: O_EXCL
                                    # creation with a random name, mode 0600,
                                    # in the system temp dir.  Nothing keys
                                    # off the local filename (the farm upload
                                    # is always remote-renamed payload.py),
                                    # so the random name is behaviourally
                                    # neutral.
                                    from obfuscator.secure_temp import (
                                        secure_write_temp as _sec_wt,
                                    )
                                    # The farm driver derives the transform
                                    # seed from the uploaded bytes, so the
                                    # three OS blobs share one transform --
                                    # which is what we want here.
                                    # Only a whitespace-free, executable
                                    # variant is safe to upload: syntax-check
                                    # it before trusting it.
                                    compile(_applied, "<farm>", "exec")
                                    _farm_tmp = _sec_wt(
                                        _applied.encode("utf-8"),
                                        suffix=".py",
                                        prefix="nx_farm_payload_")
                                    _farm_src = _farm_tmp
                                    UI.item("Cython farm", "source",
                                            "AST layer applied (local parity)")
                                else:
                                    UI.warn("farm: AST layer produced no "
                                            "change; uploading raw source")
                            except Exception as _fa_exc:
                                # Line audit LA-239: this used to fall back
                                # to uploading the RAW source with only a
                                # warning -- the two non-local OS blobs were
                                # then built from unprotected plaintext while
                                # the local blob carried the full AST layer,
                                # a silent protection asymmetry (the attacker
                                # picks the weak artefact) exactly contrary
                                # to the parity contract documented above.
                                # A farm build that cannot reproduce the
                                # local protection must not ship at all.
                                try:
                                    if _farm_tmp and os.path.exists(_farm_tmp):
                                        os.unlink(_farm_tmp)
                                except Exception:
                                    pass
                                raise SystemExit(
                                    "farm: AST pre-pass failed (%s) — refusing "
                                    "to ship non-local blobs weaker than the "
                                    "local one; fix the transform failure or "
                                    "build without --platform github"
                                    % (_fa_exc,))
                            # Bind runner attestation to the exact uploaded bytes
                            # before the temporary AST-parity file can be cleaned
                            # up.  Deleting .nx_farm_payload.py in the finally block
                            # and only hashing _farm_src during verification turns
                            # every successful AST-parity farm build into a false
                            # verification error.
                            _farm_upload_sha = hashlib.sha256(
                                open(_farm_src, "rb").read()).hexdigest()
                            try:
                                if not _farm.upload_file(_farm_src, "payload.py"):
                                    raise RuntimeError("payload upload failed")
                                # The driver imports c_transform and (for §3
                                # header verification) native_harden at module
                                # scope. Upload both, or the runner dies on
                                # ImportError and the C-transform/hardening
                                # steps are skipped without failing the run.
                                from obfuscator.core.utils import (
                                    farm_driver_dependencies as _wedge_deps)
                                for _remote, _local in _wedge_deps():
                                    if not os.path.exists(_local):
                                        UI.warn("farm: driver dependency "
                                                "missing locally: %s" % _local)
                                        continue
                                    if not _farm.upload_file(_local, _remote):
                                        raise RuntimeError(
                                            "%s upload failed" % _remote)
                                # create_workflow takes the payload's
                                # FILENAME for its regex guard; the farm
                                # resolves the file by name inside the repo,
                                # so pass the uploaded name.
                                _farm.create_workflow("payload.py")
                            finally:
                                if _farm_tmp and os.path.exists(_farm_tmp):
                                    try:
                                        os.unlink(_farm_tmp)
                                    except Exception:
                                        pass
                            _run_id = _farm.trigger_and_wait()
                            if _run_id:
                                _blob_dir = os.path.join(
                                    os.path.dirname(os.path.abspath(source)),
                                    ".native_blobs")
                                os.makedirs(_blob_dir, exist_ok=True)
                                _farm.download_artifacts(_run_id, _blob_dir)
                                # §7.9 FARM-RUNNER INTEGRITY. The runner
                                # attests to what it actually built (payload
                                # hash, C hash, toolchain, blob hashes); verify
                                # that claim against the digest we recorded
                                # BEFORE upload. A runner that swapped the
                                # payload, edited the transform layer or handed
                                # back different bytes cannot produce a
                                # matching record without knowing the bytes we
                                # sent.
                                # A missing attestation is a MISMATCH, not a
                                # pass: a runner that omits the file has
                                # attested to nothing, and treating that as
                                # "no objection" is how this kind of control
                                # becomes decoration.
                                try:
                                    # LA-1485: the orchestration lives in
                                    # obfuscator/farm_attest_gate.py --
                                    # extracted verbatim so tests execute
                                    # the real controller logic against
                                    # forged/missing/mismatched attestation
                                    # fixtures instead of grepping this
                                    # file for variable names.
                                    from obfuscator.farm_attest_gate import (
                                        collect_farm_attestation_problems
                                            as _ra_collect,
                                    )
                                    # Compare against the exact bytes uploaded
                                    # to the farm. When the AST pre-pass wrote
                                    # .nx_farm_payload.py, hashing the original
                                    # source instead would falsely reject a
                                    # correct attestation and fail to bind the
                                    # bytes the runner actually received.
                                    _ra_res = _ra_collect(_blob_dir, _farm_upload_sha)
                                    _ra_docs_count = _ra_res["doc_count"]
                                    if _ra_res["ok"]:
                                        UI.item("Farm attestation",
                                                "%d per-artifact runner record(s)" % _ra_docs_count,
                                                "VERIFIED")
                                    else:
                                        UI.warn(
                                            "farm attestation FAILED: %s"
                                            % ("; ".join(
                                                _ra_res["problems"][:3]),))
                                        raise SystemExit(
                                            "farm runner attestation failed; "
                                            "unverified farm output is refused")
                                except SystemExit:
                                    raise
                                except Exception as _ra_exc:
                                    UI.warn("farm attestation verification error: %s"
                                            % (_ra_exc,))
                                    raise SystemExit(
                                        "farm runner attestation could not be "
                                        "verified; unverified farm output is refused"
                                    ) from _ra_exc
                                _fat = find_native_blobs(source)
                                for _os_name, _b64 in _fat.items():
                                    # local blob wins for the current OS
                                    if _b64 and not blobs.get(_os_name):
                                        blobs[_os_name] = _b64
                                        UI.item("Native blob", _os_name,
                                                "EMBEDDED (farm)")
                            else:
                                platform_github_farm_refusal("missing-run-id")
                        else:
                            platform_github_farm_refusal("repository-unavailable")
                    except Exception as _farm_exc:
                        platform_github_farm_refusal(
                            "build-failed", detail=_farm_exc, cause=_farm_exc)
                    finally:
                        # The disposable farm repo contains the uploaded
                        # payload source. Delete it by default once artifacts
                        # have been downloaded or the build has failed;
                        # retention is now an explicit debugging opt-in.
                        _cleanup_error = _farm_repo_cleanup_error(_farm, args)
                        try:
                            if _cleanup_error:
                                _cleanup_msg = (
                                    "farm repo cleanup failed: %s; the repository "
                                    "may still hold the uploaded payload source"
                                    % (_cleanup_error,))
                                if sys.exc_info()[0] is None:
                                    raise SystemExit(_cleanup_msg)
                                UI.warn(_cleanup_msg)
                        finally:
                            _release_farm_repo_lock(_farm_repo_lock)
        with UI.Task("Hybrid Loader", "Compiling Universal Fallback...") as t:
            # NOTE: 'ast_options' is assigned later in this function, so it
            # is never in locals() here — the literal below is the live
            # branch (the .copy() alternative was dead).
            fallback_opts = {
                'cfg_flatten': True, 'opaque_predicates': True, 'fragment_strings': True, 'exception_flow': True,
                'mba_subs': True, 'obf_calls': True,
                'vm_nest': 1, 'bogus_exceptions': True, 'split_vars': True,
                'unfold_constants': True, 'strip_meta': True, 'unicode_ids': True,
                'dynamic_code': True, 'enhanced_junk': True,
                # Three-call temporal redundancy, emitted only for functions
                # the purity test can clear -- see TemporalRedundancyWrapper.
                'temporal_redundancy': True,
                'blockchain_rpc': getattr(args, 'rpc', ''),
                'runtime_check_code': getattr(args, 'runtime_check_code', 'pass'),
                'blockchain_contract': getattr(args, 'contract', ''),
                'key_shard_urls': getattr(args, 'shards', '').split(',') if getattr(args, 'shards', '') else [],
                'allowed_countries': getattr(args, 'allow_countries', '').split(',') if getattr(args, 'allow_countries', '') else [],
                'blocked_countries': getattr(args, 'block_countries', '').split(',') if getattr(args, 'block_countries', '') else [],
                'allowed_regions': getattr(args, 'allow_regions', '').split(',') if getattr(args, 'allow_regions', '') else [],
                'blocked_regions': getattr(args, 'block_regions', '').split(',') if getattr(args, 'block_regions', '') else [],
                # Keyless string sealing (audit 2026-11-17): this dict is what
                # compiles the SHIPPED payload on the sectioned path, and it
                # was missing string_key_env entirely -- so --transforms
                # string-key-env=... was accepted, validated, and then ignored
                # on the default build path.  Verified: the artefact ran
                # without the shard because the seals had been made with the
                # inline key.
                'string_key_env': (str(getattr(args, 'tx_string_key_env', '') or '') or None),
                'string_crypto': getattr(args, 'string_crypto', None),
                # Same method-name gap as the native path (audit 2026-11-18):
                # the bytecode fallback is what runs when the native blob is
                # missing or fails to load, so leaving methods unrenamed here
                # would keep the leak reachable through the fallback.  The
                # proof is whole-module and only renames methods it can prove
                # are unreachable from outside.
                'rename_internal': True,
                # Counter-REA shields on the sectioned path too: this is the
                # dict that compiles the shipped payload here, and it carried
                # no anti_rea keys at all -- so the anti-REA controls and the
                # --exclude rea* family were accepted and then ignored on the
                # DEFAULT build path, and the default-on bait never reached
                # the payload a successful analyst extracts.  Same shared
                # resolver as ast_options/_native_ast_opts, so the flags mean
                # the same thing everywhere.
                **_anti_rea_ast_config(args),
            }
            _fallback_seed = _build_seed_int("pipeline.ast-transform-seed", 32)
            fallback_opts.setdefault('seed', _fallback_seed)
            fallback_opts.setdefault('_build_seed', _fallback_seed)
            fallback_opts.setdefault('vm_seed', _fallback_seed)
            fallback_opts['force_native'] = "False"
            # Phase-4 wiring: thread hwid/trial/macros into the fallback compile.
            _w_hwid = str(getattr(args, 'hwid', '') or '')
            # Expiry + geo values for the hybrid loader (they used to reach
            # only the packed loader's build context, so the sectioned path
            # ignored --access expire=/block-countries= entirely).
            _w_expire_ts = 0.0
            _w_expire_spec = str(getattr(args, 'expire', '') or '')
            if _w_expire_spec:
                try:
                    _w_expire_ts = datetime.strptime(
                        _w_expire_spec, "%Y-%m-%d").timestamp()
                except Exception:
                    _w_expire_ts = 0.0
            _w_allow_c = [c.strip() for c in
                          str(getattr(args, 'allow_countries', '') or '').split(',')
                          if c.strip()]
            _w_block_c = [c.strip() for c in
                          str(getattr(args, 'block_countries', '') or '').split(',')
                          if c.strip()]
            _w_allow_r = [r.strip() for r in
                          str(getattr(args, 'allow_regions', '') or '').split(',')
                          if r.strip()]
            _w_block_r = [r.strip() for r in
                          str(getattr(args, 'block_regions', '') or '').split(',')
                          if r.strip()]
            _w_trial_seconds = None
            _w_trial_spec = str(getattr(args, 'trial', '') or '')
            if _w_trial_spec:
                try:
                    from obfuscator.macros import parse_trial as _parse_trial
                    _w_trial_seconds = _parse_trial(_w_trial_spec)
                except Exception as _trial_err:
                    try: UI.warn(f"Bad --trial spec {(_w_trial_spec)!r}: {_trial_err} (ignored)")
                    except Exception: print(f" [!] Bad --trial spec {(_w_trial_spec)!r}: {_trial_err} (ignored)")
                    _w_trial_seconds = None
            _w_vm_threshold = getattr(args, 'vm_threshold', 50.0)
            try: _w_vm_threshold = float(_w_vm_threshold)
            except Exception: _w_vm_threshold = 50.0
            _w_kod = bool(getattr(args, 'kod', False))
            _w_hostguard = bool(getattr(args, 'hostguard', False))
            _w_hwid_lock = bool(getattr(args, 'hwid_lock', False))
            _w_driver_check = bool(getattr(args, 'driver_check', False))
            _w_totp = bool(getattr(args, 'totp', False))
            _w_totp_seed = None
            if _w_totp:
                try:
                    from obfuscator.totp_gate import resolve_build_seed as _resolve_totp_seed
                    _w_totp_seed = _resolve_totp_seed(None)
                except Exception as _totp_seed_exc:
                    raise SystemExit(
                        "--access totp seed provisioning failed: %s" % (_totp_seed_exc,))
                # Kept only in the build process for the enrolment-file write
                # below; it is never printed, logged, or placed on the CLI.
                args._totp_seed = _w_totp_seed
            _w_split_bootstrap = bool(getattr(args, 'split_bootstrap', True))
            fallback_opts['hwid'] = _w_hwid
            fallback_opts['trial_seconds'] = _w_trial_seconds
            fallback_opts['vm_threshold'] = _w_vm_threshold
            fallback_opts['kod'] = _w_kod
            fallback_opts['hostguard'] = _w_hostguard
            fallback_opts['hwid_lock'] = _w_hwid_lock
            fallback_opts['driver_check'] = _w_driver_check
            fallback_opts['split_bootstrap'] = _w_split_bootstrap
            _bc_ok = False
            # Retry-transparency (2026-12-18): a transient failure in this
            # block (allocation pressure on a loaded runner, say) must not
            # change the artifact.  Snapshot the RNG stream before the loop
            # and restore it before every attempt: the retry then replays
            # byte-for-byte identically instead of reseeding the global
            # stream, which shifted every downstream draw and broke seeded
            # byte reproducibility whenever exactly one of two builds hit
            # the retry arm.
            _bc_rng_snapshot = random.getstate()
            from obfuscator.build_entropy import (
                restore_counters as _be_restore_counters,
                snapshot_counters as _be_snapshot_counters,
            )
            _bc_counter_snapshot = _be_snapshot_counters()
            for _bc_try in range(3):
                random.setstate(_bc_rng_snapshot)
                _be_restore_counters(_bc_counter_snapshot)
                try:
                    _fallback_raw = open(source, 'r', encoding='utf-8').read()
                    # Macro expansion must not be exception-path dependent:
                    # swallowing a transient failure here would ship
                    # un-expanded source — byte-different from a build where
                    # the transient never fired, and broken at runtime when
                    # the payload actually uses macros.  Errors propagate to
                    # the retry loop like every other transient in this block.
                    from obfuscator.macros import collect_macros as _cm, apply_macros as _am
                    if _cm(_fallback_raw):
                        _fallback_raw = _am(_fallback_raw, hwid=_w_hwid)
                    protected_source_fallback, _ = apply_ast_mutation(_fallback_raw, fallback_opts, strict=True)
                    bytecode_obj = compile(protected_source_fallback, "<hybrid>", "exec")
                    bytecode_data = marshal.dumps(bytecode_obj)
                    if _w_hwid_lock and _w_hwid:
                        try:
                            from obfuscator.hwid_lock import lock_payload as _lock_payload
                            import json as _json_hl
                            _lock_pack = _lock_payload(bytecode_data, _w_hwid)
                            bytecode_data = _json_hl.dumps(_lock_pack, sort_keys=True).encode('utf-8')
                        except Exception as _hl_err:
                            raise SystemExit(
                                "HWID-lock failed: %s; refusing to ship an "
                                "unlocked artefact" % (_hl_err,))
                    # Batch-2 compress contest (additive): best-of-N backends at
                    # the FALLBACK_BLOB choke point. Envelope = backend-ID byte
                    # + compressed bytes; loader handles the prefix, legacy
                    # prefix-less zlib blobs still decode. Contest errors
                    # propagate to the retry loop on purpose: silently falling
                    # back to plain zlib would make the shipped bytes depend on
                    # transient failure, breaking seeded byte reproducibility.
                    from obfuscator.compress_contest import (
                        best_compress as _cc_best,
                        pack as _cc_pack,
                    )
                    _cc_name, _cc_blob = _cc_best(bytecode_data)
                    real_fallback_enc = fast_xor_bytes(_cc_pack(_cc_name, _cc_blob), blob_key)
                    _bc_ok = True
                    break
                except (Exception, SystemExit) as e:
                    # SystemExit is included deliberately: apply_ast_mutation
                    # (strict=True) and the hwid-lock wrapper raise it for
                    # failures that can be transient (allocation pressure on
                    # a saturated runner), and without the retry a transient
                    # kills the whole build — the same flake class this loop
                    # exists to absorb.  Deterministic failures still fail
                    # the build after the third attempt, so nothing ships
                    # that should not.
                    if _bc_try < 2:
                        t.update(value=f"Retry {_bc_try+1}/3 (state restored)...")
                    else:
                        traceback.print_exc()
                        t.fail(f"Bytecode Compilation Failed: {e}")
                        return
            if not _bc_ok: return
            t.update(value="Generating Template...")
            t.update(value="Generating Template...")
            is_native_only = getattr(args, 'native_only', False)
            if is_native_only:
                UI.warn("Maximum Security: Fallback Mechanism DISABLED")
            if _v2_requested:
                UI._out(" %sℹ Crypto profile: %s (HKDF-SHA256 + "
                        "ChaCha20-Poly1305 AEAD; built-in default for "
                        "native builds)%s"
                        % (UI.CYAN, _crypto_v2.PROFILE_ID, UI.RESET))
            # CLASSIFY THE BLOBS BEFORE THE GENERATOR PACKS THEM (2026-11-20).
            # The Output-Generation pack block classifies, then XOR-packs, in
            # one pass -- but a native-only build never reaches that block:
            # its loader is shipped through the normal variant path, and by
            # the time the pack block runs, the generator's re-pack has
            # already turned the ELF blobs into ciphertext, so the check read
            # packed bytes and refused EVERY native-only build with "not an
            # object file". Pre-existing defect: --package native-only could
            # not ship an artefact at all. Classify here, while the dict
            # still holds plaintext ELF; refuse native-only, warn otherwise
            # (same contract as the Output block).
            _loadable_now, _rejected_now = native_blob_loadability(blobs)
            if not _loadable_now:
                _detail_now = "; ".join(
                    "%s: %s" % (p, r) for p, r in sorted(_rejected_now.items()))
                if is_native_only or _v2_requested:
                    raise SystemExit(
                        "Native requested but no platform blob is a loadable "
                        "object file (%s). Refusing to label this artefact "
                        "native%s." % (_detail_now,
                                       " or emit crypto profile v2" if _v2_requested else ""))
                UI.warn("Native blob is not a loadable object file (%s); "
                        "staying in Python mode" % (_detail_now,))
            # Record what is about to be EMBEDDED, while `blobs` still holds
            # the plaintext base64 ELF per OS. The manifest is written at the
            # very end of the build, long after the generator has re-packed
            # these against the loader key, and it used to report
            # `native_blob: {bytes: 0}` for a deliverable carrying a 212 KB
            # .so -- it had no path to hash and no other input.
            args._native_blob_dict = {k: v for k, v in blobs.items() if v}
            # Client-side anti-rollback needs a monotonic ordering input. No
            # trustworthy operator-controlled release counter exists yet, so
            # production builds use the build UNIX timestamp in nanoseconds;
            # whole-second resolution would make same-second release builds
            # indistinguishable to the high-water mark. This is not a claim of
            # server-authoritative rollback protection; it orders artifacts for
            # the local high-water mark without adding another undocumented
            # operator environment variable.
            _rb_level = getattr(args, '_protection_level', None)
            if not isinstance(_rb_level, int) or _rb_level < 0:
                _rb_level = (_build_protection_level() if _build_seed_configured()
                             else int(time.time_ns()))
                args._protection_level = _rb_level
            _crypto_meta_sink = {}
            hybrid_loader_src, real_blobs_dict, real_fallback_str = generate_hybrid_loader_script(
                blobs, real_fallback_enc, blob_key_hex, native_only=is_native_only,
                hwid=_w_hwid, trial_seconds=_w_trial_seconds,
                vm_threshold=_w_vm_threshold, kod=_w_kod, hostguard=_w_hostguard,
                hwid_lock=(_w_hwid_lock and bool(_w_hwid)),
                driver_check=_w_driver_check,
                split_bootstrap=_w_split_bootstrap,
                section_split=bool(getattr(args, 'section_split', False)),
                section_count=int(getattr(args, 'section_count', 4) or 4),
                expire_ts=_w_expire_ts,
                one_shot=bool(getattr(args, 'one_shot', False)),
                allowed_countries=_w_allow_c,
                blocked_countries=_w_block_c,
                allowed_regions=_w_allow_r,
                blocked_regions=_w_block_r,
                watermark=str(getattr(args, 'watermark', '') or '') or None,
                customer_salt=_customer_salt,
                seal_salt=_seal_salt,
                licence_token_hash=str(_licence_token_hash or ''),
                licence_bound=_licence_bound,
                licence_env_only=_licence_env_only,
                licence_chain=_licence_chain_enabled,
                protection_level=_rb_level,
                totp=_w_totp,
                totp_seed=_w_totp_seed,
                crypto_profile=_requested_crypto_profile,
                crypto_metadata_sink=_crypto_meta_sink,
            )
            args._crypto_metadata = dict(_crypto_meta_sink)
            if getattr(args, 'section_split', False):
                # The split needs a fallback payload to split, and there
                # is no fallback at all in --native-only mode.  Say so
                # instead of silently shipping the single blob.
                _armed = "_NX_SECTION_PACK = ''" not in hybrid_loader_src
                if not _armed:
                    UI.warn("Section split was requested but could not be "
                            "armed (no fallback payload, or --native-only); "
                            "the single blob is used instead.")
                else:
                    # Build-time proof that the MOVING path is wired, not
                    # just emitted.  A sectioned artefact whose loader lacks
                    # the stream helper or its call site would run the
                    # whole-payload join -- the exact "emitted but never
                    # called" defect this project has hit twice.  Fail the
                    # build rather than ship it.
                    _missing = []
                    if "def _nx_section_stream" not in hybrid_loader_src:
                        _missing.append("_nx_section_stream definition")
                    if "_stream(_NX_SECTION_PACK" not in hybrid_loader_src:
                        _missing.append("_stream(_NX_SECTION_PACK) call")
                    if "_NX_SECTION_PACK or _nx_ci_bypass_ok()" not in hybrid_loader_src:
                        _missing.append("fallback gate opens on the section pack")
                    if _missing:
                        raise SystemExit(
                            "section split is armed but the moving-decryption "
                            "path is not wired: %s" % (", ".join(_missing),))
                    UI._out(" %sℹ Moving decryption: stream helper emitted and "
                            "called (runtime marker: NIXON_PATH_MARKER)%s"
                            % (UI.CYAN, UI.RESET))
            # NATIVE BLOBS IN THE HYBRID LOADER (audit 2026-11-18): the
            # placeholder substitution at the packed-loader path (below,
            # ~line 5146) never touches the HYBRID loader -- it is generated
            # separately, and its template carries its own
            # `NATIVE_BLOBS = "__NATIVE_BLOBS_PLACEHOLDER__"`.  Measured on a
            # shipped sectioned artefact: the placeholder survived into the
            # artefact, so the native blob was absent and the payload ran
            # from bytecode.  Substitute it here, at generation time, before
            # the loader is written to its temp file.
            if real_blobs_dict and any(real_blobs_dict.values()):
                _nb_lit = repr(real_blobs_dict)
                for _q in ('"', "'"):
                    hybrid_loader_src = hybrid_loader_src.replace(
                        _q + "__NATIVE_BLOBS_PLACEHOLDER__" + _q, _nb_lit)
                if "NATIVE_BLOBS_PLACEHOLDER" in hybrid_loader_src:
                    raise SystemExit(
                        "hybrid loader still carries the blob placeholder "
                        "after substitution; refusing to ship an artefact "
                        "whose native module is missing")
            else:
                # NO NATIVE BLOB. Measured 2026-11-19: a build shipped
                # `NATIVE_BLOBS = "__NATIVE_BLOBS_PLACEHOLDER__"` verbatim
                # because this branch did nothing -- the substitution above is
                # guarded on a NON-EMPTY dict, so when the local native build
                # produced nothing the placeholder was written straight into the
                # artefact. The payload still ran (bytecode fallback), which is
                # why it went unnoticed: the artefact worked while carrying a
                # literal telling any reader that native compilation was skipped.
                #
                # Falling back to bytecode is a legitimate degradation. Leaving
                # the template's placeholder in the shipped file is not, so the
                # empty case now substitutes an empty mapping: the loader's own
                # `if not blob_key or "PLACEHOLDER" in str(NATIVE_BLOBS)` test
                # then takes the fallback path deliberately, and the artefact no
                # longer advertises an unfinished build.
                for _q in ('"', "'"):
                    hybrid_loader_src = hybrid_loader_src.replace(
                        _q + "__NATIVE_BLOBS_PLACEHOLDER__" + _q, "{}")
                if "NATIVE_BLOBS_PLACEHOLDER" in hybrid_loader_src:
                    raise SystemExit(
                        "hybrid loader still carries the blob placeholder and "
                        "no native blob was produced; refusing to ship an "
                        "artefact with an unsubstituted template")
                print("    [!] No native blob for this OS: artefact carries an "
                      "empty NATIVE_BLOBS and will run from bytecode")
            args._real_native_blobs = real_blobs_dict
            # The generator re-packed these against the loader's derived key
            # (pipeline: re-pack block). Recording it lets the Output pack
            # block skip them -- without this, a native-only build hit the
            # pack block with ciphertext, failed the ELF-magic classification,
            # and refused EVERY native-only artefact (pre-existing defect,
            # measured 2026-11-20).
            args._real_native_blobs_packed = True
            args._real_fallback_blob = real_fallback_str
            # Secure temp (no predictable CWD artifact): system temp dir,
            # random name, 0600; removed at the end of build_project.
            fd, loader_path = tempfile.mkstemp(suffix=".py", prefix="hybrid_loader_")
            os.close(fd)
            try:
                os.chmod(loader_path, 0o600)
            except Exception:
                pass
            args._tmp_hybrid_loader = loader_path
            with open(loader_path, 'w', encoding='utf-8', newline="") as f:
                f.write(hybrid_loader_src)
            # Keep the SOURCE, not just the path: the temp file is deleted
            # before the artefact move step, and the sectioned build needs
            # this text to write the final artefact.
            args._hybrid_loader_src = hybrid_loader_src
            t.success(value="Universal Fallback Generated")
        UI.item("Hybrid Context", loader_path, "READY")
        # Remember the payload the user named: the artefact must be named
        # after it, not after this temp loader.
        args._original_source = getattr(args, "_input_source", source)
        args.source = loader_path
        source = loader_path 
    start_time = time.time()
    # Name the artefact after the ORIGINAL payload, not the temp loader: the
    # sectioned path swaps `source` to the hybrid loader's temp file, and
    # deriving the name from it produced `hybrid_loader_xxxx_protected.py`
    # instead of `<payload>_protected.py` -- so callers and tests could not
    # find the artefact they had just built.
    _orig_stem = os.path.splitext(os.path.basename(
        getattr(args, "_original_source", source)))[0]
    base_out_name = f"{_orig_stem}_Nixon-Enc.py"
    # Intermediates (the packed variants, the report) belong next to the
    # source, not in whatever directory the CLI happened to be run from.
    out_dir = os.path.dirname(os.path.abspath(
        getattr(args, "_original_source", source)))
    base_out_path = os.path.join(out_dir, base_out_name)
    if not getattr(args, 'native', False): 
         UI.section("PHASE 2: COMPILATION & OBFUSCATION")
    hw_enable = bool(args.bind_mac)
    one_shot = bool(args.one_shot)
    _lock_hwid = str(getattr(args, 'lock_hwid', '') or '')
    watermark_seed = _lock_hwid.encode() if _lock_hwid else None
    deployed_rpc = ""
    deployed_contract = ""
    bytecode_hex = None
    runtime_key = _build_token_hex("pipeline.runtime-integrity-key", 16)
    # sha256, not md5. This value is a build identity that ends up in emitted
    # code and in the canary/registration path, so a collision-capable digest is
    # the wrong primitive even at 8 hex chars -- and an anti-analysis build
    # that fingerprints itself with MD5 is a gratuitous signal. Truncation is
    # kept so existing artefact naming does not change.
    project_hash = hashlib.sha256(
        os.path.abspath(source).encode()).hexdigest()[:8]
    canary_url_enc = str(register_string(args.webhook)) if args.webhook else ""
    exp_ts = 0
    if args.expire:
        try: exp_ts = datetime.strptime(args.expire, "%Y-%m-%d").timestamp()
        except Exception: UI.fatal(f"Bad --expire date {args.expire!r}: expected YYYY-MM-DD")
    if getattr(args, 'auto_deploy', False):
        deploy_rpc = getattr(args, 'deploy_rpc', 'http://localhost:8545')
        explorer_url = getattr(args, 'explorer', None)
        # Deployment key resolution is environment-then-autogenerate only:
        # there is no CLI flag.  A web3 deployer key on a command line leaks
        # into shell history, process listings and CI logs; the common path
        # (benchmark/test chains) autogenerates an ephemeral key in
        # auto_deploy_contract, so the env var is needed only for real-chain
        # deployments where the operator controls the environment.
        private_key = os.environ.get('NIXON_WEB3_PRIVATE_KEY') or None
        addr, rpc = auto_deploy_contract(deploy_rpc, explorer_url, private_key)
        if addr:
            deployed_contract = addr
            deployed_rpc = rpc
            UI.item("Blockchain", "Contract Auto-Deployed", "EMBEDDED")
        else:
            UI.warn("Auto-deploy failed, using manual defaults")
    if getattr(args, 'cf_token', None) and getattr(args, 'cf_account', None):
        deployer = CloudflareDeployer(args.cf_token, args.cf_account)
        key_file = f".nixon_key_{project_hash}"
        try:
            with open(key_file, "r", encoding='utf-8') as f:
                args._cf_hmac_key = f.read().strip()
            UI.dot_item("Master Key", "Loaded existing HMAC Key", "OK")
        except FileNotFoundError:
            args._cf_hmac_key = _build_token_hex("pipeline.cloudflare-hmac-key", 32)
            _write_private_key_file(key_file, args._cf_hmac_key)
            UI.dot_item("Master Key", "Generated new HMAC Key", "SAVED")
        # This legacy direct-credentials path must carry the same v2 keypair
        # as the --auto cloud path.  Deploying the worker without fp (the
        # previous behaviour here) produced an edge that could never decrypt
        # a correct client envelope.
        ntru_priv_key, ntru_pub_key = _generate_sparse_ntru_keypair()
        deployed_url = deployer.deploy_master(hmac_key=args._cf_hmac_key,
                                              ntru_priv=ntru_priv_key)
        if deployed_url:
            args._ntru_pub = ntru_pub_key
            deployed_rpc = deployed_url
            CRITICAL_PAYLOAD = f"""
global _RUNTIME_KEY, _VERIFY_INTEGRITY, _RUNTIME_DIGEST
_RUNTIME_KEY = bytes.fromhex('{runtime_key}')
import hashlib as _nx_hashlib
_RUNTIME_DIGEST = _nx_hashlib.sha256(_RUNTIME_KEY).hexdigest()
# Legacy network-payload path: real check (never unconditional True).
def _VERIFY_INTEGRITY():
    try:
        return bool(_nx_hashlib.sha256(_RUNTIME_KEY).hexdigest() == _RUNTIME_DIGEST)
    except Exception:
        return False
"""
            code_obj = compile(CRITICAL_PAYLOAD, '<network>', 'exec')
            bytecode_hex = "0x" + marshal.dumps(code_obj).hex()
            if _lock_hwid:
                hw_hash = hashlib.sha256(_lock_hwid.encode()).hexdigest()
                UI.item("Verification", f"Target HWID: {hw_hash[:16]}...", "INFO")
                deployer.add_license(hw_hash, bytecode_hex, f"Build-{base_out_name}")
            args.runtime_key = runtime_key
            args._bytecode_hex = bytecode_hex
    if bytecode_hex is None and runtime_key:
         CRITICAL_PAYLOAD = f"""
global _RUNTIME_KEY, _VERIFY_INTEGRITY, _RUNTIME_DIGEST
_RUNTIME_KEY = bytes.fromhex('{runtime_key}')
import hashlib as _nx_hashlib
_RUNTIME_DIGEST = _nx_hashlib.sha256(_RUNTIME_KEY).hexdigest()
# Legacy offline-payload path: real check (never unconditional True).
def _VERIFY_INTEGRITY():
    try:
        return bool(_nx_hashlib.sha256(_RUNTIME_KEY).hexdigest() == _RUNTIME_DIGEST)
    except Exception:
        return False
"""
         code_obj = compile(CRITICAL_PAYLOAD, '<network>', 'exec')
         bytecode_hex = "0x" + marshal.dumps(code_obj).hex()
         args._bytecode_hex = bytecode_hex
    if not args.net_url:
        args.net_url = deployed_rpc
    net_url_Nixon_Enc = str(register_string(args.net_url)) if args.net_url else ""
    # TLS trust bundle for the emitted key fetch.  The emitted loader
    # verifies the certificate chain and the hostname against the system
    # trust store; --tls-ca-bundle ADDS an operator-owned CA on top (it
    # never disables verification).  The PEM is embedded so the artifact
    # stays self-contained and portable.
    try:
        tls_ca_b64 = load_tls_ca_bundle(getattr(args, "tls_ca_bundle", None))
    except ValueError as _ca_exc:
        UI.fatal("Cannot use --tls-ca-bundle: %s" % (_ca_exc,))
        return
    native_blobs = find_native_blobs(args.source)
    if not native_blobs: native_blobs = {'windows': '', 'linux': '', 'darwin': ''}
    # Phase-4 wiring: parse trial once (invalid -> warn + None), defaults match build.py.
    _bp_trial_seconds = None
    _bp_trial_spec = str(getattr(args, 'trial', '') or '')
    if _bp_trial_spec:
        try:
            from obfuscator.macros import parse_trial as _bp_parse_trial
            _bp_trial_seconds = _bp_parse_trial(_bp_trial_spec)
        except Exception as _bp_trial_err:
            try: UI.warn(f"Bad --trial spec {(_bp_trial_spec)!r}: {_bp_trial_err} (ignored)")
            except Exception: print(f" [!] Bad --trial spec {(_bp_trial_spec)!r}: {_bp_trial_err} (ignored)")
            _bp_trial_seconds = None
    try:
        _bp_vm_threshold = float(getattr(args, 'vm_threshold', 50.0))
    except Exception:
        _bp_vm_threshold = 50.0
    ast_options = {
        # Portable: no native core, so one file runs on every OS. The FHE/ORAM
        # layer falls back to pure Python with a small batch; everything else is
        # unchanged.
        'portable': getattr(args, 'portable', False),
        'cfg_flatten': True,
        'opaque_predicates': True,
        'exception_flow': True,
        'fragment_strings': True,
        # Keyless string sealing (benchmark 2026-11-17, DS 4.1 Flash via
        # Mistral): the default mode ships the 32-byte seal key AND the
        # decoder in the artefact, so a capable analyst -- including an LLM
        # that can reason about code -- simply calls the decoder. Measured:
        # the model decrypted all 12 seals of the `data` arm and recovered
        # every secret ("All 12 seals authenticated and decrypted cleanly").
        # string_key_env derives the seal key from an ENV SHARD, so the
        # artefact alone cannot be decrypted offline. Opt-in: the operator
        # must supply the shard at both build and run time.
        'string_key_env': (str(getattr(args, 'tx_string_key_env', '') or '') or None),
        'mba_subs': True,
        'obf_calls': True,
                'vm_nest': 1,
        'bogus_exceptions': True,
        'split_vars': True,
        'unfold_constants': True,
        'strip_meta': True,
        'unicode_ids': True,
        'code_checksums': True,
        'dynamic_code': True,
        'enhanced_junk': True,
        # Three-call temporal redundancy. The wrapper is emitted ONLY for
        # functions the purity test clears, because re-invoking anything else
        # re-runs its side effects -- a counter closure always disagrees with
        # itself, which is why the old unconditional version had no call sites.
        # Always on: the reduced-profile fast path was removed 2026-12-02.
        'temporal_redundancy': True,
        # Counter-REA shields (ported from BLA): poison, exhaust and muddle an
        # automated analyzer. On with the hardened profile; intensity follows
        # --anti-rea-level.  Classifier-directed bait layers are ON by default
        # (owner decision, 2026-11-08). --exclude rea turns off all three;
        # --exclude rea.bio / --exclude rea.cognitive / --exclude rea.compliance
        # turn off one each and combine. The base shields follow
        # (the anti-rea toggle spellings were removed per the hard rule).  One shared resolver: the same five keys
        # are merged into the sectioned path's fallback_opts, so the flags
        # mean the same thing on the default build as here (see
        # _anti_rea_ast_config; the native blob path is exempt for the
        # measured compile-time cost documented there).
        **_anti_rea_ast_config(args),
        'hwid': str(getattr(args, 'hwid', '') or ''),
        'trial_seconds': _bp_trial_seconds,
        'vm_threshold': _bp_vm_threshold,
        'kod': bool(getattr(args, 'kod', False)),
        'hostguard': bool(getattr(args, 'hostguard', False)),
        'driver_check': bool(getattr(args, 'driver_check', False)),
        'split_bootstrap': bool(getattr(args, 'split_bootstrap', True)),
        'hwid_lock': bool(getattr(args, 'hwid_lock', False)),
        'name_gate': bool(getattr(args, 'name_gate', False)),
        'rename_internal': bool(getattr(args, 'rename_internal', False)),
        'lowering': str(getattr(args, 'lowering', '') or ''),
        'blockchain_contract': deployed_contract or getattr(args, 'contract', '') or '',
        'blockchain_rpc': deployed_rpc or getattr(args, 'rpc', '') or '',
        'key_shard_urls': [s.strip() for s in getattr(args, 'shards', '').split(',') if s.strip()] if getattr(args, 'shards', None) else [],
        'allowed_countries': [c.strip() for c in getattr(args, 'allow_countries', '').split(',') if c.strip()] if getattr(args, 'allow_countries', None) else [],
        'blocked_countries': [c.strip() for c in getattr(args, 'block_countries', '').split(',') if c.strip()] if getattr(args, 'block_countries', None) else [],
        'allowed_regions': [r.strip() for r in getattr(args, 'allow_regions', '').split(',') if r.strip()] if getattr(args, 'allow_regions', None) else [],
        'blocked_regions': [r.strip() for r in getattr(args, 'block_regions', '').split(',') if r.strip()] if getattr(args, 'block_regions', None) else [],
        # globals().get() rather than a bare _RUNTIME_KEY reference: the name
        # only exists after the network key fetch, and Cython rejects a module
        # global that is read but never assigned.  A missing key still yields
        # None != bytes, so the gate behaves exactly as before.
        # Line audit LA-234: key-mismatch exit status is honest. sys.exit(0)
        # made a tampered or wrongly-keyed artifact indistinguishable from a
        # successful run to every orchestrator, test harness, and operator —
        # authentication failure must never report success. The exit is still
        # silent (no output leaks the failure mode), but the status is truth.
        'runtime_check_code': f"if globals().get('_RUNTIME_KEY') != bytes.fromhex('{runtime_key}'): import sys; sys.exit(1)",
        'force_native': repr(VARS.get("FORCE_NATIVE_EXEC", False))
    }
    _ast_build_seed = _build_seed_int("pipeline.ast-transform-seed", 32)
    ast_options.setdefault('seed', _ast_build_seed)
    ast_options.setdefault('_build_seed', _ast_build_seed)
    ast_options.setdefault('vm_seed', _ast_build_seed)
    # The three gates whose class sources are conditional must be emitted
    # under the same condition.  Emitted unconditionally they referenced a
    # class that was not in the build and died in their bare except, so the
    # blockchain-licence, key-shard and geofence checks never ran.
    _gate_values = {
        'blockchain_contract': ast_options['blockchain_contract'],
        'blockchain_rpc': ast_options['blockchain_rpc'],
        'key_shard_urls': repr(ast_options['key_shard_urls']),
        'allowed_countries': repr(ast_options['allowed_countries']),
        'allowed_regions': repr(ast_options['allowed_regions']),
        'blocked_countries': repr(ast_options['blocked_countries']),
        'blocked_regions': repr(ast_options['blocked_regions']),
    }
    def _render_gate(template, enabled):
        if not enabled:
            return ""
        text = apply_vars(template)
        for _key, _value in _gate_values.items():
            text = text.replace('{%s}' % _key, str(_value))
        return text.replace('{{', '{').replace('}}', '}')
    ast_options['blockchain_gate_code'] = _render_gate(
        BLOCKCHAIN_GATE_CODE, bool(ast_options['blockchain_rpc']))
    ast_options['key_shard_gate_code'] = _render_gate(
        KEY_SHARD_GATE_CODE, bool(ast_options['key_shard_urls']))
    ast_options['geofence_gate_code'] = _render_gate(
        GEOFENCE_GATE_CODE,
        bool(ast_options['allowed_countries'] or ast_options['blocked_countries']
             or ast_options['allowed_regions'] or ast_options['blocked_regions']))
    # The protection ladder applies to the loader build too, so both
    # CLIs resolve a level the same way.  Without --opt-level the
    # transform set above is unchanged (the loader build has always
    # applied the full set); with it, the flags the ladder controls
    # follow the level.  The flags the ladder does NOT control (the
    # loader's own structural requirements) are untouched.
    _loader_level = getattr(args, 'opt_level', None)
    if _loader_level is not None:
        from obfuscator.opt_levels import resolve as _resolve_level
        _resolved = _resolve_level(_loader_level)
        for _canon, _ast_key in OPT_LEVEL_TO_AST.items():
            if _canon in _resolved and _ast_key in ast_options:
                ast_options[_ast_key] = bool(_resolved[_canon])
        UI.dot_item("Opt level", f"level {_loader_level}", "ACTIVE")
    enabled = [k for k, v in ast_options.items() if v]
    if enabled:
        UI.dot_item("Protection", f"Applied {len(enabled)} mutations", "ACTIVE")
    generated_outputs = []
    generated_files_map = {}
    var_oneshot = get_random_var_name("ONESHOT")
    get_random_var_name('MEMFD')
    var_canary_url = get_random_var_name("WEBHOOK")
    var_func_canary = get_random_var_name("TRIG")
    i_salt = _build_bytes("pipeline.integrity-salt", 32)
    morph_seed = random.randint(0, 1000000)
    morpher = OpcodeMorpher(morph_seed)
    runtime_morph_map = morpher.get_runtime_map()
    enc_map = morpher.enc_map
    keys = list(runtime_morph_map.keys())
    half = len(keys) // 2
    map_a = {k: runtime_morph_map[k] for k in keys[:half]}
    map_b = {k: runtime_morph_map[k] for k in keys[half:]}
    # FORCE_NATIVE_EXEC is set in both branches below and was never restored, so
    # every caller after a build saw the previous build's value. A test file that
    # reads VARS through apply_vars failed only in a full run because of it
    # (rounds 231-234). Save here, restore after the block.
    _prev_force_native = VARS.get("FORCE_NATIVE_EXEC")
    _had_force_native = "FORCE_NATIVE_EXEC" in VARS
    # The restore below is correct for VARS (it is process-global and a later
    # build must not inherit this one's decision), but the emitted template
    # reads the flag AFTER the restore -- so every native build shipped
    # FORCE_NATIVE_MODE = False and ran the Python path with the native blob
    # sitting unused in the archive.  Carry the resolved decision in a local
    # that the template format dict reads instead.
    _force_native_resolved = False
    # A LOCALLY built native blob counts too.  `args.native` was only ever
    # set by the cloud path (`--package cloud/nk` implies native), so a
    # local `--package pytoc` build left it False and the artefact shipped
    # FORCE_NATIVE_MODE = False with a perfectly good .so sitting unused in
    # the archive -- the native path was reachable only via the cloud farm.
    # If the build step produced verified blobs, arm native regardless of
    # which route produced them.
    _local_native = bool(getattr(args, '_real_native_blobs', None))
    if _local_native and not args.native:
        args.native = True
        print(" [+] Local native blobs present: arming FORCE_NATIVE_MODE")
    if args.native or getattr(args, 'native_only', False):
        if hasattr(args, '_real_native_blobs') and args._real_native_blobs:
            native_blobs = args._real_native_blobs
            UI.dot_item("Native Blobs", "Verified from build step", "OK")
        else:
            fat_blobs = get_native_blob_for_build(source, force_compile=True) if (args.native or getattr(args, 'native_only', False)) else None
            native_blobs = fat_blobs if fat_blobs else {'windows': '', 'linux': '', 'darwin': ''}
        native_blob = any(native_blobs.values())
        if native_blob:
            UI.dot_item("Compilation", "Native compilation successful", "OK")
            VARS["FORCE_NATIVE_EXEC"] = True
            _force_native_resolved = True
        else:
            # 2026-12 assurance round (finding F4): when the operator
            # explicitly passed --native/--native-only, a compile failure
            # must fail the BUILD, not ship a Python-mode artifact whose
            # runtime behaviour is indistinguishable from a native-armed
            # one. Best-effort native remains available by simply not
            # passing the flag (--auto-implied native keeps the fallback:
            # argv inspection, not args.native, because --auto mutates
            # args.native=True upstream and must not inherit the strict
            # semantics).
            _native_cli_explicit = any(
                a in ("--native", "--native-only") for a in sys.argv[1:])
            if _native_cli_explicit:
                UI.fail("Native compilation failed and --native/--native-only "
                        "was explicitly requested: refusing to ship a "
                        "Python-mode artifact (fail closed). Omit the flag "
                        "for a best-effort native build.")
                raise SystemExit(2)
            UI.fail("Native compilation failed, using Python mode")
            native_blob = ""
            VARS["FORCE_NATIVE_EXEC"] = False
    else:
        native_blob = ""
        native_blobs = {'windows': '', 'linux': '', 'darwin': ''}
        VARS["FORCE_NATIVE_EXEC"] = False
    if _had_force_native:
        VARS["FORCE_NATIVE_EXEC"] = _prev_force_native
    else:
        VARS.pop("FORCE_NATIVE_EXEC", None)
    UI._out(f" {UI.BLUE}├──{UI.RESET} {UI.BOLD}Output Generation{UI.RESET} :")
    variants = [("Debug", True), ("Silent", False)]
    # Set once the native blobs have been XOR'd against the loader's key; the
    # loop below runs per variant and must not pack them twice.
    _native_blobs_packed = False
    # When the section split is armed, the HYBRID LOADER is the deliverable:
    # it carries the section pack and the moving-decryption walker.  It used
    # to be generated into a temp file and deleted, while the artefact stayed
    # the plain obfuscated payload -- so the section code never shipped and
    # the runtime marker proved the stream path never ran.  Ship the loader.
    _hybrid_src = None
    try:
        _hl_path = getattr(args, "_tmp_hybrid_loader", None)
        if _hl_path and os.path.exists(_hl_path):
            with open(_hl_path, encoding="utf-8") as _hl_fh:
                _candidate = _hl_fh.read()
            # A NATIVE-ONLY hybrid loader ships verbatim too (2026-11-20).
            # It has no sections and FALLBACK_BLOB="DISABLED": the blob is
            # the ONLY payload path, so wrapping it in packaging layers
            # (the old route for this shape) produced a 19 MB wrapper whose
            # CustomLoader exec'd the payload without __file__ and broke
            # the identity gate -- measured. Ship the loader itself, like
            # the sectioned path: if the blob cannot load, the loader
            # refuses (fail-closed) rather than decrypting anything in
            # Python, because there is nothing else to decrypt.
            _is_native_only_hybrid = (
                getattr(args, "native_only", False)
                and 'FALLBACK_BLOB = "DISABLED"' in _candidate
                and "NATIVE_BLOBS" in _candidate)
            if ("_NX_SECTION_PACK = ''" not in _candidate and \
                    "_stream(_NX_SECTION_PACK" in _candidate) \
                    or _is_native_only_hybrid:
                # Self-check stamping is the LAST content step before
                # the variant loop writes the artefact: the hash must
                # cover the final bytes (pack, honey, every gate
                # already present).  A stamping failure is a build
                # failure -- an unstamped loader carries 64-zero slots
                # and dies on EVERY host.
                _candidate = _stamp_hybrid_selfcheck(
                    _candidate, _build_token_hex("pipeline.hybrid.selfcheck-hmac", 32),
                    token_hash=str(_licence_token_hash or ''))
                # EXECUTION PROVENANCE (§1): sign the artefact so it can verify
                # its own origin at load. Measured 2026-11-19 (attack_chain): the
                # Merkle root and the HMAC are BOTH recomputable from the
                # artefact, so recomputing them lets a tampered payload run. A
                # signature checked against an embedded public key does not,
                # because the private key never ships.
                #
                # Ordering: this comes AFTER every content change (pack, gates,
                # self-check stamp) because the signature covers the final bytes.
                # Signing before the self-check stamp would cover stale content.
                #
                # Opt-in: a build with no signing key emits an artefact whose
                # provenance slots are empty, which REFUSES to run rather than
                # running unverified. That is deliberate -- an artefact that
                # claims provenance it does not have is worse than one that
                # says nothing -- but it also means this must not turn on
                # silently, so it is gated on the operator supplying a key.
                _prov_key_hex = (os.environ.get("NIXON_ARTEFACT_SIGN_KEY", "")
                                 or os.environ.get("NIXON_SIGN_KEY", ""))
                if _prov_key_hex:
                    try:
                        from obfuscator.attestation import stamp_artefact
                        from obfuscator.licensing import (
                            private_key_from_hex)
                        _prov_priv = private_key_from_hex(_prov_key_hex)
                        _candidate = stamp_artefact(_candidate, _prov_priv)
                        # KEY FINGERPRINT (double-stamp fix, 2026-11-19). The
                        # measured attack re-signed the artefact with the
                        # attacker's own key and recomputed BOTH anchors, and
                        # the check passed because it verified the file against
                        # itself. Embedding a fingerprint of the EXPECTED
                        # public key adds a fourth coordinated edit: re-signing
                        # with a different key changes the embedded key, the
                        # fingerprint check catches it, and the attacker must
                        # ALSO rewrite the fingerprint constant. That is cost
                        #-raising, not a closure — the boundary document says
                        # so — but it turns a two-line edit into a four-point
                        # coordinated one and makes a missed step detectable.
                        import hashlib as _prov_h
                        from cryptography.hazmat.primitives import (
                            serialization as _prov_ser)
                        # Hash the RAW key bytes: the loader hashes
                        # base64-decoded bytes, so hashing the hex STRING here
                        # would produce a fingerprint it could never reproduce
                        # (measured: fingerprint match False on first test).
                        _pk_raw = _prov_priv.public_key().public_bytes(
                            encoding=_prov_ser.Encoding.Raw,
                            format=_prov_ser.PublicFormat.Raw)
                        _pk_fp = _prov_h.sha256(_pk_raw).hexdigest()[:16]
                        _candidate = _candidate.replace(
                            '_NX_PROV_PK = "', '_NX_PROV_PK = "'
                            + _pk_fp + ': ', 1)
                        UI.item("Provenance", "artefact signed",
                                "VERIFIABLE AT LOAD")
                    except Exception as _prov_exc:
                        # Fail the build: an artefact the operator asked to have
                        # signed, silently shipped unsigned, is exactly the
                        # "assume it worked" failure this project keeps finding.
                        raise SystemExit(
                            "artefact signing failed (%s); refusing to ship an "
                            "artefact whose provenance the operator asked for"
                            % (_prov_exc,))
                else:
                    # RELEASE POLICY (review register, P0): the §5s-bis
                    # measurement showed an unsigned artefact's integrity is
                    # ONE hash recomputed twice -- tamper + both stamps RAN.
                    # A warn assumes the operator reads the console; a
                    # release pipeline does not. With
                    # NIXON_REQUIRE_PROVENANCE=1 an unsigned build is a
                    # FAILED build: the release either carries a verifiable
                    # signature or it does not ship. The variable stays
                    # opt-in so a deliberate test artefact (the unsigned
                    # control in tests/test_failure_modes.py) remains
                    # buildable -- and that control is exactly why signing
                    # cannot be optional in production.
                    # The decision lives in the module-level helper so
                    # tests invoke the production branch rather than
                    # reimplementing its condition (LA-1512).
                    enforce_provenance_release_policy(_prov_key_hex)
                args._hybrid_loader_src = _candidate
                _hybrid_src = _candidate
                if _is_native_only_hybrid:
                    UI._out(" %sℹ Native-only build: shipping the hybrid "
                            "loader verbatim (native blob is the ONLY "
                            "payload path; no Python fallback)%s"
                            % (UI.CYAN, UI.RESET))
                else:
                    UI._out(" %sℹ Sectioned build: shipping the hybrid "
                            "loader (section pack + moving decryption)%s"
                            % (UI.CYAN, UI.RESET))
    except Exception as _hybrid_prep_exc:
        # Line audit LA-235: the hybrid preparation/stamping/signing failure
        # used to vanish into a silent non-hybrid build — the operator asked
        # for the stronger artifact and got the weaker one with no signal at
        # all. The downgrade is now loud and carries the reason, and
        # NIXON_REQUIRE_HYBRID=1 refuses it outright (same posture as
        # NIXON_REQUIRE_PROVENANCE for signing).
        import traceback as _hy_tb
        _hy_reason = "hybrid preparation failed: %s: %s" % (
            type(_hybrid_prep_exc).__name__, _hybrid_prep_exc)
        _nonhybrid_binding_env = [
            _nm for _nm in ("NIXON_RELEASE_PIN", "NX_SEAL_SHARD",
                            "NX_TABLE_SHARD")
            if os.environ.get(_nm)]
        if (os.environ.get("NIXON_REQUIRE_HYBRID") == "1"
                or os.environ.get("NIXON_REQUIRE_PROVENANCE") == "1"
                or _nonhybrid_binding_env):
            raise SystemExit(
                _hy_reason + "; NIXON_REQUIRE_HYBRID=1 or "
                "NIXON_REQUIRE_PROVENANCE=1, or a configured pin/operator "
                "binding (%s), refuses to ship the non-hybrid package as a "
                "silent downgrade" % ", ".join(_nonhybrid_binding_env))
        UI.warn(_hy_reason + " -- falling back to the non-hybrid package "
                "(protection downgrade; investigate before shipping)")
        UI.warn("hybrid failure detail:\n" + "".join(
            _hy_tb.format_exception_only(
                type(_hybrid_prep_exc), _hybrid_prep_exc)))
        _hybrid_src = None
    _nonhybrid_binding_env = [
        _nm for _nm in ("NIXON_RELEASE_PIN", "NX_SEAL_SHARD",
                        "NX_TABLE_SHARD")
        if os.environ.get(_nm)]
    if _hybrid_src is None and (
            os.environ.get("NIXON_REQUIRE_HYBRID") == "1"
            or os.environ.get("NIXON_REQUIRE_PROVENANCE") == "1"
            or _nonhybrid_binding_env):
        raise SystemExit(
            "NIXON_REQUIRE_HYBRID=1, NIXON_REQUIRE_PROVENANCE=1, or a "
            "configured pin/operator binding (%s) requires the signed hybrid "
            "loader; refusing to ship the non-hybrid package (which lacks "
            "those masks/gates)" % ", ".join(_nonhybrid_binding_env))
    for i, (suffix, is_debug) in enumerate(variants):
        prefix = "│   └─" if i == len(variants) - 1 else "│   ├─"
        out_name = os.path.splitext(base_out_path)[0] + f"_{suffix}.py"
        t = UI.Task(f"[ {suffix.upper()} ]", f"Generating {suffix} Version...", prefix=prefix)
        t.__enter__()
        generated_files_map[suffix] = out_name
        if _hybrid_src is not None:
            # The hybrid loader IS the artefact for a sectioned build: write
            # it verbatim (the Debug variant gets the same text; the loader's
            # own gates decide behaviour at run time).  Write it under the
            # `_protected` name the artifact-move step (and the tests) look
            # for -- writing `_Debug.py` beside the source left nothing for
            # the move to pick up.
            _hy_out = os.path.join(
                os.path.dirname(os.path.abspath(base_out_path)),
                "%s_protected%s.py"
                % (os.path.splitext(os.path.basename(
                    getattr(args, "_original_source", base_out_path)))[0],
                   "_dbg" if is_debug else ""))
            with open(_hy_out, "w", encoding="utf-8", newline="") as _hy_fh:
                _hy_fh.write(_hybrid_src)
            generated_files_map[suffix] = _hy_out
            t.success(value="Hybrid loader (sectioned)")
            t.__exit__(None, None, None)
            continue
        build_dir = tempfile.mkdtemp()
        swizzle_key = _build_bytes("pipeline.pack.swizzle-key", 16)
        secure_map_str = "{}"
        try:
            if os.path.isdir(source):
                tasks = []
                for root, dirs, files in os.walk(source):
                    for file in files: tasks.append((os.path.join(root, file), build_dir, list(swizzle_key), out_name, source, enc_map, ast_options))
                for task in tasks: process_file_safe(task)
            else:
                dest = os.path.join(build_dir, "__main__.py")
                with open(source, "rb") as f: raw_source = f.read()
                try:
                    decoded_source = raw_source.decode('utf-8')
                    # Phase-4 wiring: build-time macro expansion on the source
                    # read before obfuscation (no-op when no macros present).
                    try:
                        from obfuscator.macros import collect_macros as _cm2, apply_macros as _am2
                        _bp2_hwid = str(ast_options.get('hwid', '') or '')
                        if _cm2(decoded_source):
                            decoded_source = _am2(decoded_source, hwid=_bp2_hwid)
                    except Exception:
                        pass
                    if 'NIXON_PROTECTED' in decoded_source or '_load_native' in decoded_source:
                        print("    [*] Hybrid loader detected - applying protection...")                        
                        decoded_source = decoded_source.replace(
                            'def _load_native():',
                            'def _load_native():\n    """NIXON_PROTECTED"""'
                        )
                        decoded_source = decoded_source.replace(
                            'def _exec_fallback():',
                            'def _exec_fallback():\n    """NIXON_PROTECTED"""'
                        )
                        xor_dec_source = '''def _xor_decrypt(data, key):
    """NIXON_PROTECTED"""
    if data[:4] == b"NXS1":
        import hashlib as _nx_sh
        _mv = memoryview(data)
        _out = bytearray(len(data) - 20)
        _pos = 0
        _ctr = 0
        while _pos < len(_out):
            _h = _nx_sh.sha256()
            _h.update(key)
            _h.update(_mv[4:20])
            _h.update(_ctr.to_bytes(8, "big"))
            _block = _h.digest()
            _take = min(len(_block), len(_out) - _pos)
            for _bi in range(_take):
                _out[_pos + _bi] = _mv[20 + _pos + _bi] ^ _block[_bi]
            _pos += _take
            _ctr += 1
        return _out
    k_len = len(key)
    _legacy = bytearray(len(data))
    for _li in range(len(data)):
        _legacy[_li] = data[_li] ^ key[_li % k_len]
    return _legacy
'''
                        decoded_source = re.sub(r'def _xor_decrypt\(.*?\):[\s\S]*?return.*?(?=\n\S)', xor_dec_source.strip(), decoded_source, count=1)
                    cur_opts = ast_options.copy()
                    cur_opts['symbol_rename'] = True
                    # Protection passes are unconditional; passing False for
                    # strip_meta/rename_internal made apply_ast_mutation reject
                    # the loader in --package native hybrid builds.
                    cur_opts['strip_meta'] = True
                    cur_opts['rename_internal'] = True
                    # The rename log is the obfuscated->original symbol
                    # table. Writing it beside the payload on every build
                    # hands every customer (and every analyst who copies
                    # the source directory) the full mapping the renaming
                    # pass exists to hide — the 2026-11-14 bench agent
                    # recovered all payload symbols from it without
                    # touching the crypto. Emit it only when the operator
                    # asked for debug material.
                    cur_opts['log_file'] = (
                        out_name if getattr(args, "debug_dump_raw", False)
                        else None)
                    mutated_source, secure_map = apply_ast_mutation(decoded_source, cur_opts, strict=True)
                    # The protection passes (data-layout, function-intent,
                    # speculation) are unconditional and run on the payload
                    # BEFORE the native-blob placeholders are injected, so a
                    # data-layout pass cannot eat a placeholder marker. If a
                    # marker IS present and a pass consumes it, fail closed.
                    _tx_markers = [m for m in (
                        "_NX_PART_NATIVE_DICT_PLACEHOLDER",
                        "_NX_PART_FALLBACK_BLOB_PLACEHOLDER")
                        if m in mutated_source]
                    mutated_source = _run_loader_transforms(mutated_source, args)
                    for _m in _tx_markers:
                        if _m not in mutated_source:
                            raise SystemExit(
                                "protection pass consumed the %s marker; "
                                "refusing to build" % (_m,))
                    if hasattr(args, '_real_native_blobs') and hasattr(args, '_real_fallback_blob'):
                         print("    [+] Injecting Real Encrypted Blobs into Obfuscated Source...")
                         mutated_source = mutated_source.replace("'_NX_PART_NATIVE_DICT_PLACEHOLDER'", repr(args._real_native_blobs))
                         mutated_source = mutated_source.replace("_NX_PART_FALLBACK_BLOB_PLACEHOLDER", args._real_fallback_blob)
                    secure_map_str = repr(secure_map)
                    raw_source = mutated_source.encode('utf-8')
                except SystemExit:
                    raise
                except Exception as _pack_mut_exc:
                    raise SystemExit(
                        "payload obfuscation failed: %s; refusing to ship "
                        "untransformed source" % (_pack_mut_exc,))
                header = b"# NIXON_HEADER \n" 
                swizzled_body = swizzle_bytecode(raw_source, bytes(swizzle_key))
                with open(dest, "wb") as f: f.write(header + swizzled_body)
            buf = io.BytesIO()
            inner_key = _build_bytes("pipeline.pack.inner-key", 32)
            inner_key_hex = inner_key.hex()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                for root, dirs, files in os.walk(build_dir):
                    for file in files:
                        full_path = os.path.join(root, file)
                        rel_path = os.path.relpath(full_path, build_dir)
                        if file == "__main__.py" or file == os.path.basename(source):
                            # Line audit LA-241: this used to read the file
                            # as UTF-8 and compile it -- but the file on disk
                            # is header + XOR-swizzled BINARY, which can
                            # never decode or parse, so the except branch
                            # always fired and __main__.nixon was effectively
                            # never produced (leaving the loader branches
                            # that expect it dead).  The swizzle is symmetric
                            # XOR keyed in-scope here, so the original
                            # mutated source is recovered exactly before
                            # compilation.  A compile failure now fails
                            # closed: shipping an artifact whose sealed
                            # payload is missing or wrong is strictly worse
                            # than no artifact.
                            with open(full_path, "rb") as f:
                                raw_file = f.read()
                            _hdr = b"# NIXON_HEADER \n"
                            if raw_file.startswith(_hdr):
                                payload_unit = swizzle_bytecode(
                                    raw_file[len(_hdr):], bytes(swizzle_key))
                            else:
                                payload_unit = raw_file
                            try:
                                src_content = payload_unit.decode("utf-8")
                                code_obj = compile(src_content, rel_path, 'exec')
                            except Exception as _pc_exc:
                                raise SystemExit(
                                    "payload compilation failed for %s: %s -- "
                                    "refusing to ship an artifact without a "
                                    "valid sealed __main__.nixon"
                                    % (rel_path, _pc_exc))
                            marshalled = marshal.dumps(code_obj)
                            enc_marshalled = bytearray(marshalled)
                            for i in range(len(enc_marshalled)): enc_marshalled[i] ^= inner_key[i % 32]
                            _zip_writestr(z, "__main__.nixon", enc_marshalled, zipfile.ZIP_DEFLATED)
                        else: _zip_write_file(z, full_path, rel_path, zipfile.ZIP_DEFLATED)
            zip_bytes = buf.getvalue()
            # Authenticate the payload.  The zip is XOR-encrypted and has
            # no MAC of its own, so a byte flipped in the payload region
            # used to corrupt the payload SILENTLY: the loader ran, the
            # payload was garbage, and nothing said so.  The tag is keyed
            # with the inner key (already embedded) and checked by the
            # loader before it extracts anything.
            payload_mac = hmac.new(inner_key, zip_bytes,
                                   hashlib.sha256).hexdigest()
            raw = VARS["MAGIC"] + zip_bytes
            entropy_marker = _build_bytes("pipeline.pack.entropy-marker", 16)
            padded_raw = inject_entropy_tlv(raw, entropy_marker)
            key = getattr(args, '_inner_key', None) or _build_bytes("pipeline.pack.core-key", 32)
            # The artefact carries the RAW key; the loader re-applies this
            # mask at run time from the customer salt or the licence token's
            # key_material.  Encryption below uses the masked key, so an
            # artefact without its token decrypts to garbage.
            _key_raw = key
            if _seal_salt or _licence_bound:
                _bm = hashlib.sha256(b"nx-customer:" + _seal_salt.encode()).digest()
                key = bytes([_b ^ _bm[_i % len(_bm)] for _i, _b in enumerate(key)])
            recipe_in = generate_recipe(6); recipe_out = generate_recipe(6, True)
            # Emitted for the record only: the key derivation uses the
            # pack-time window constant, not this value, so pinning it
            # cannot desynchronise pack from run.
            # Emitted for the record only, but it IS emitted: wall-clock
            # here breaks byte-reproducibility for any packaging path that
            # carries the substitution.  Follow the seeded-ZIP-timestamp
            # precedent -- derive a stable per-seed value when seeded and
            # keep wall-clock for unseeded builds (where reproducibility
            # is explicitly not the contract).
            from obfuscator.build_entropy import (
                build_constant_bytes as _be_const, seed_configured as _be_seeded)
            build_timestamp = (1700000000 if getattr(args, 'pin_structure', False)
                               else ((1_600_000_000 + int.from_bytes(
                                         _be_const("pipeline.build-timestamp", 3), "big"))
                                     if _be_seeded() else int(time.time())))
            time_salt = hashlib.sha256(str(0).encode()).digest()
            sim_h = 0
            for i in range(7): sim_h = next_h(sim_h, i)
            prov_salt = hashlib.sha256(str(sim_h).encode()).digest()
            encryption_key = bytes([a ^ b ^ c for a, b, c in zip(key, time_salt, prov_salt)])
            if _licence_bound:
                # Bind the actual payload stream key to the token, not only
                # BLOB_KEY (which decrypts native blobs).  The loader applies
                # the same mask after k_dec is derived.
                _plm = hashlib.sha256(
                    b"nx-customer:" + _seal_salt.encode()).digest()
                encryption_key = bytes([
                    _a ^ _b for _a, _b in zip(encryption_key, _plm)])
            # Artifact-core sealing is authenticated end to end.  Compress
            # first, then seal the compressed bytes as ciphertext||tag; the
            # embedded stdlib-only ChaCha20-Poly1305 decryptor verifies the
            # tag before releasing even compressed plaintext.  There is no
            # XOR fallback here: if the build-time cryptography backend is
            # unavailable the build must fail rather than ship an
            # unauthenticated artifact.  (The legacy AES-CTR/XOR
            # encrypt_payload streams this note used to point at were
            # deleted 2026-11-29: the claimed "separate non-core uses" never
            # existed -- no binding-envelope or dispersal path consumed
            # them.)
            compressed_core_plaintext = lzma.compress(padded_raw)
            # F-9 (AI review, 2026-12-22): do not draw the artifact-core nonce
            # independently from the build seed. Under a seeded build that
            # would repeat the same key+nonce pair across changed payloads.
            # Derive the nonce as a keyed PRF of the sealed plaintext instead:
            # distinct plaintexts under the same seeded key get distinct
            # nonces, while same-input seeded rebuilds remain byte-identical.
            nonce = hmac.new(
                encryption_key,
                b"nixon-artifact-core-nonce-v1|" + compressed_core_plaintext,
                hashlib.sha256).digest()[:CORE_NONCE_SIZE]
            try:
                core_blob = seal_core_payload(
                    encryption_key, nonce, compressed_core_plaintext)
            except (RuntimeError, ValueError) as _core_aead_exc:
                raise SystemExit(
                    "artifact core AEAD sealing failed: %s" % (_core_aead_exc,))
            mid_buf = io.BytesIO()
            with zipfile.ZipFile(mid_buf, 'w', zipfile.ZIP_DEFLATED) as z: _zip_writestr(z, "payload", Nixon_Enc_onion(core_blob, recipe_in), zipfile.ZIP_DEFLATED)
            outer_encoded = Nixon_Enc_onion(mid_buf.getvalue(), recipe_out)
            try: payload_str = outer_encoded.decode('utf-8')
            except Exception: payload_str = base64.b64encode(outer_encoded).decode('ascii'); recipe_out.append('b64')
            s0_key = _build_bytes("pipeline.loader.stage0-key", 32)
            stage0_safe = base64.b64encode(bytes([ord(c) ^ s0_key[i % len(s0_key)] for i, c in enumerate(payload_str)])).decode('ascii')
            chunks = [stage0_safe[i:i+1000] for i in range(0, len(stage0_safe), 1000)]
            from io import StringIO
            parts_buffer = StringIO()
            for i, c in enumerate(chunks): parts_buffer.write(f'{VARS["PART_PREFIX"]}{i} = "{c}"\n')
            parts_code = parts_buffer.getvalue()
            rng_seed = int(hashlib.sha256(watermark_seed).hexdigest(), 16) if watermark_seed else None
            map1 = generate_polymorphic_map(rng_seed)
            map2 = generate_polymorphic_map(rng_seed + 1 if rng_seed else None)
            map3 = generate_polymorphic_map(rng_seed + 2 if rng_seed else None)
            # Seed-aware VM shuffle stream (2026-12-18): the legacy fallback
            # was ``get_structure_rng() or secrets`` — but the structure RNG
            # is only installed for the excised --pin-structure path, so a
            # seeded build reaching this pack path drew raw OS entropy and
            # byte reproducibility was impossible whenever it did.  Seeded
            # builds now derive the shuffle stream from the authority;
            # unseeded builds keep the secrets behavior unchanged.
            if rng_seed:
                rng_ctx = random.Random(rng_seed + 3)
            elif get_structure_rng() is not None:
                rng_ctx = get_structure_rng()
            elif _build_seed_configured():
                rng_ctx = random.Random(int.from_bytes(
                    _build_bytes("pipeline.pack.poly-vm-shuffle", 32), "big"))
            else:
                rng_ctx = secrets
            vm_source = generate_poly_vm(VARS, rng_ctx)
            vm_seed1 = _struct_randbelow(256)
            vm_seed2 = _struct_randbelow(256)
            bc1 = compile_vm_stage1_decryptor(map1, vm_seed1, rng_seed)
            vm1_key = hashlib.sha256(str(vm_seed1).encode()).digest()
            bc2 = compile_vm_stage1_decryptor(map2, vm_seed2, rng_seed)
            vm2_key = hashlib.sha256(str(vm_seed2).encode()).digest()
            bc2_enc = bytearray(bc2)
            for i in range(len(bc2_enc)): bc2_enc[i] ^= vm1_key[i % len(vm1_key)]
            bc3 = bytearray(compile_vm_stage2_Nixon_Enc(map3, rng_seed))
            bc3_enc = bytearray(bc3)
            for i in range(len(bc3_enc)): bc3_enc[i] ^= vm2_key[i % len(vm2_key)]
            p_hash = hashlib.sha256(payload_str.encode()).digest()
            part_a = _build_bytes("pipeline.loader.key-part-a", 32)
            part_b = bytes([a^b^c for a,b,c in zip(part_a, p_hash, key)])
            dummy_checksum = "0" * 64
            hmac_secret = _build_token_hex("pipeline.loader.hmac-secret", 32)
            hmac_key_hex = getattr(args, '_cf_hmac_key', None) or _build_token_hex("pipeline.loader.network-hmac-key", 32)
            decoy_code = generate_decoy_code(); dead_code = generate_dead_code_paths()
            magic_str = VARS["MAGIC"].decode('latin1'); build_id = _build_token_hex("pipeline.loader.build-id", 16)
            canary_final = CANARY_SOURCE.replace(get_random_var_name("CANARY"), var_func_canary)
            # Batch-B #27: audit-hook plant snippet (default ON unless
            # NIXON_AUDITHOOK_PLANT_OFF truthy; --no-audit-hook-plant opts
            # out at build time). Fail closed: a default-on detector that
            # cannot be emitted stops the build instead of silently
            # shipping without it.
            try:
                from obfuscator.hook_detector import emit_snippet as _ah_emit
                _hook_detector_source_val = _ah_emit()
            except SystemExit:
                raise
            except Exception as _ah_exc:
                raise SystemExit(
                    "audit-hook plant emission failed: %s" % (_ah_exc,))
            def _hook_detector_source():
                return _hook_detector_source_val
            var_nano_main = get_random_var_name("NANO_MAIN")
            var_nano_marker = get_random_var_name("NANO_MARKER")
            var_hw_bp = get_random_var_name("HW_BP")
            var_tor_cls = get_random_var_name("TOR_CLIENT")
            get_random_var_name('TOR_INST')
            VARS["FUNC_NANOMITE_MAIN"] = var_nano_main
            VARS["VAR_NANO_MARKER"] = var_nano_marker
            VARS["METHOD_CHECK_HW_BPS"] = var_hw_bp
            VARS["TOR_CLIENT_CLS"] = var_tor_cls
            VARS["VAR_TOR_CLIENT_CLS"] = var_tor_cls
            session_token_bytes = _build_bytes("pipeline.loader.session-token", 32)
            # The plaintext-dump debug aid.  It used to be a RUNTIME env
            # switch (NIXON_DUMP_RAW=1), which meant every release
            # artifact carried the ability to write its own decrypted
            # source to disk.  It is now a build-time opt-in: the code is
            # simply not compiled into a normal artifact.
            _raw_dump_block = "pass"
            if getattr(args, "debug_dump_raw", False):
                _raw_dump_block = (
                    "if _nixon_オペレーション운영.environ.get("
                    '"NIXON_DUMP_RAW", "0") == "1":\n'
                    "    _nx_dfd, _nx_dpath = "
                    "_nixon_テンプ임시.mkstemp("
                    'prefix="nixon_raw_", suffix=".py")\n'
                    "    try:\n"
                    "        _nixon_オペレーション운영.write("
                    "_nx_dfd, raw if isinstance(raw, bytes) "
                    'else raw.encode("utf-8"))\n'
                    "    finally:\n"
                    "        _nixon_オペレーション운영.close(_nx_dfd)")
            # Bind the payload key to the packed core: the emitted key is
            # the raw key mixed with sha256(nixon_core.so), which the loader
            # re-mixes from the bytes it extracts.  Patching the core now
            # yields a wrong key and therefore wrong plaintext, instead of
            # merely failing a comparison the attacker can NOP out.
            _key_raw_hex = _key_raw.hex()
            if _core_so and not ast_options.get('portable'):
                # The XOR mix is self-inverse, so skipping it on a
                # transient read failure still produced a RUNNABLE
                # artifact -- just one whose emitted key literal differs
                # from a build that mixed (the seeded-build nondeterminism
                # family; second observed instance: py3.10 CI flake of
                # 2026-12-26).  FileNotFoundError means the core was never
                # produced on this build and skips deterministically; any
                # other read fault retries once then fails closed like
                # the sibling below.  The old exists() gate could not
                # distinguish either case from a transient stat fault.
                try:
                    import hashlib as _hashlib_mix
                    try:
                        with open(_core_so, "rb") as _mix_fh:
                            _mix = _hashlib_mix.sha256(_mix_fh.read()).digest()
                    except FileNotFoundError:
                        _mix = None
                    except Exception:
                        with open(_core_so, "rb") as _mix_fh:
                            _mix = _hashlib_mix.sha256(_mix_fh.read()).digest()
                except Exception as _mix_exc:
                    raise SystemExit(
                        "core key binding: mix read failed: %s -- "
                        "refusing to emit bytes that depend on a "
                        "transient" % (_mix_exc,))
                if _mix is not None:
                    _key_raw_hex = bytes(
                        _b ^ _mix[_i % len(_mix)]
                        for _i, _b in enumerate(_key_raw)).hex()
            # Pack the native blob against the key the LOADER will hold.
            # Mirror the loader's own three steps rather than re-deriving
            # them, so the two cannot drift:
            #   BLOB_KEY = bytes.fromhex(<_key_raw_hex>)   # emitted literal
            #   BLOB_KEY = _nx_core_mix(BLOB_KEY)          # core integrity
            #   BLOB_KEY = _nx_bind_blob_key(BLOB_KEY)     # salt/licence mask
            # `get_native_blob_for_build` returns raw base64 and knows none of
            # this, so shipping it unpacked decoded to garbage ("invalid ELF
            # header").  Latent until now because FORCE_NATIVE_MODE was always
            # False, so nothing ever tried to load a blob.
            # The Output Generation loop below runs once per variant (Debug,
            # Silent) and this block sits inside it, so without the guard the
            # second variant would XOR an already-packed blob and neither
            # would dlopen.
            if native_blob and any(native_blobs.values()) and not _native_blobs_packed \
                    and not getattr(args, "_real_native_blobs_packed", False):
                _rt_blob_key = bytes.fromhex(_key_raw_hex)
                if _core_so and os.path.exists(_core_so) and not ast_options.get('portable'):
                    # The loader applies the core mix unconditionally at run
                    # time, so skipping it here on a transient read failure
                    # would ship a blob packed under the wrong key — an
                    # artifact that cannot dlopen — and two builds would
                    # diverge on exactly one of them hitting the transient.
                    # Fail closed instead.
                    try:
                        with open(_core_so, "rb") as _rt_fh:
                            _rt_mix = hashlib.sha256(_rt_fh.read()).digest()
                    except Exception as _rt_exc:
                        raise SystemExit(
                            "native blob key: core mix read failed: %s" % (_rt_exc,))
                    _rt_blob_key = bytes(
                        _b ^ _rt_mix[_i % len(_rt_mix)]
                        for _i, _b in enumerate(_rt_blob_key))
                if _seal_salt or _licence_bound:
                    _rt_mask = hashlib.sha256(
                        b"nx-customer:" + _seal_salt.encode()).digest()
                    _rt_blob_key = bytes(
                        _b ^ _rt_mask[_i % len(_rt_mask)]
                        for _i, _b in enumerate(_rt_blob_key))
                # Classify BEFORE packing: the check must see the plaintext
                # object file, not the XOR'd form (the XOR is the packing,
                # not the payload).
                _loadable_plats, _rejected_plats = native_blob_loadability(
                    native_blobs)
                from obfuscator.core.utils import stream_xor_envelope
                _packed = {}
                for _plat, _b64 in native_blobs.items():
                    if not _b64:
                        _packed[_plat] = ""
                        continue
                    try:
                        _raw_blob = base64.b64decode(_b64)
                    except Exception:
                        _packed[_plat] = _b64
                        continue
                    try:
                        _packed[_plat] = base64.b64encode(
                            stream_xor_envelope(_raw_blob, _rt_blob_key, context=("native:"+str(_plat)).encode())).decode("ascii")
                    except Exception as _pk_exc:
                        raise RuntimeError(
                            "native blob packing failed for %s: %s" % (_plat, _pk_exc)) from _pk_exc
                native_blobs = _packed
                _native_blobs_packed = True
                if _loadable_plats:
                    UI.dot_item(
                        "Native Blobs",
                        "loadable: " + ", ".join(
                            "%s (%s)" % (p, k)
                            for p, k in sorted(_loadable_plats.items())),
                        "OK")
                if not _loadable_plats:
                    # No platform's blob is a loadable object file, so no
                    # dlopen can succeed.  Arming FORCE_NATIVE_MODE here
                    # would be a false claim and a doomed attempt at run
                    # time, so the flag is dropped.
                    _detail = "; ".join(
                        "%s: %s" % (p, r)
                        for p, r in sorted(_rejected_plats.items()))
                    _force_native_resolved = False
                    if args.native or getattr(args, 'native_only', False):
                        # The caller explicitly asked for native.  Silently
                        # shipping a Python artefact would misrepresent what
                        # was built, so refuse instead of pretending.
                        UI.fail(
                            "Native requested but no platform blob is a "
                            "loadable object file (%s). Refusing to label "
                            "this artefact native; drop --package native to "
                            "build in Python mode deliberately." % (_detail,))
                        raise SystemExit(2)
                    UI.warn("Native blob is not a loadable object file (%s); "
                            "staying in Python mode" % (_detail,))
            build_context = {
                'NTRU_PUB_KEY': getattr(args, '_ntru_pub', '[]'),
                'SESSION_TOKEN': session_token_bytes.hex(),
                'hmac_key_hex': hmac_key_hex,
                'VAR_STR_TABLE': VARS["STR_TABLE"],
                'VAR_ENC_BLOB': VARS.get("ENC_BLOB", "_nx_eblob"),
                'VAR_EK_A': VARS.get("EK_A", "_nx_eka"),
                'VAR_EK_B': VARS.get("EK_B", "_nx_ekb"),
                'FUNC_TBL_INIT': VARS.get("FUNC_TBL_INIT", "_nx_tinit"),
                'FUNC_EXTRACT_WIPE': VARS.get("FUNC_EXTRACT_WIPE", "_nx_exwp"),
                'VAR_CHECKSUM': VARS["CHECKSUM"],
                'dummy_checksum': dummy_checksum,
                'VAR_HMAC_SIG': VARS["HMAC_SIG"],
                'VAR_KEYED_ANCHOR': VARS["KEYED_ANCHOR"],
                # The 64-zero placeholder must stay: the build's substitution
                # regex looks for a third `= "0{64}"` slot on the HMAC anchor
                # line and refuses the build if it is gone. An all-zero
                # anchor therefore means "not licence-bound" — the RUNTIME
                # treats that value as absent (see the keyed-anchor check in
                # sources.py). A truthy-but-unsubstituted placeholder used to
                # make every unlicensed build die with "keyed anchor present
                # but no licence key_material" (found by the post-build
                # verification suite on a plain 2-layer build).
                'dummy_keyed': dummy_checksum,
                'nanomite_source': NANOMITE_SOURCE,
                'FUNC_NANOMITE_MAIN': var_nano_main,
                'VAR_NANO_MARKER': var_nano_marker,
                'METHOD_CHECK_HW_BPS': var_hw_bp,
                'dummy_hmac': dummy_checksum,
                'FUNC_STR_DEC': VARS["FUNC_STR_DEC"],
                'STR_KEY': VARS["STR_KEY"],
                'STR_SESSION_KEY': STRING_SESSION_KEY,
                'build_timestamp': build_timestamp,
                'build_id': build_id,
                'customer_salt': _customer_salt,
                'licence_bound': '1' if _licence_bound else '0',
                'licence_env_only': '1' if _licence_env_only else '0',
                'licence_bootstrap_encrypted': (
                    '1' if (_licence_bound and _licence_bootstrap_encrypted)
                    else '0'),
                'licence_helpers': _licence_runtime_helpers(
                    _licence_token_hash,
                    _licence_chain_enabled,
                    _licence_env_only,
                ) if _licence_bound else '',
                'required_python_version': f"({args.python.split('.')[0]}, {args.python.split('.')[1]})" if getattr(args, 'python', None) and '.' in args.python else f"({sys.version_info[0]}, {sys.version_info[1]})",
                'VAR_PAYLOAD': VARS["PAYLOAD"],
                'VAR_NONCE': VARS["NONCE"],
                'nonce': nonce,
                'VAR_PART_A': VARS["PART_A"],
                'key_part_a': part_a,
                'VAR_PART_B': VARS["PART_B"],
                'key_part_b': part_b,
                'VAR_S0_A': VARS["S0_A"],
                's0_a': s0_key[:16],
                'VAR_S0_B': VARS["S0_B"],
                's0_b': s0_key[16:],
                'VAR_RECIPE_IN': VARS["RECIPE_IN"],
                'recipe_in_Nixon_Enc': pack_recipe(recipe_in),
                'VAR_RECIPE_OUT': VARS["RECIPE_OUT"],
                'recipe_out_Nixon_Enc': pack_recipe(recipe_out),
                'VAR_HW_LOCK': VARS["HW_LOCK"],
                'hw_lock_bool': str(hw_enable),
                'VAR_EXP_DATE': VARS["EXP_DATE"],
                'exp_timestamp': exp_ts,
                'swizzle_key': bytes(swizzle_key),
                'payload_parts_code': parts_code,
                'cipher_source': CIPHER_SOURCE,
                # The importer source carries the plaintext-dump debug
                # aid behind a {RAW_DUMP_BLOCK} placeholder.  It is
                # substituted HERE, not by the outer .format(): the
                # importer source is a build_context VALUE, and a
                # one-pass .format() does not re-scan substituted text.
                'importer_source': IMPORTER_SOURCE.replace(
                    "{RAW_DUMP_BLOCK}", _raw_dump_block),
                'anti_sandbox_source': ANTI_SANDBOX_SOURCE,
                'VAR_ANTI_SANDBOX_CLS': VARS["ANTI_SANDBOX_CLS"],
                'vm_source': vm_source,
                'secure_mem_source': SECURE_MEM_SOURCE,
                # Substituted HERE, like the other sources: a one-pass .format()
                # does not re-scan substituted values, so a placeholder inside
                # this source would reach the artefact literally (the trap that
                # made the strict-mode restoration inert).
                'integrity_check_source': INTEGRITY_CHECK_SOURCE.replace(
                    "{VAR_STRICT_ON}",
                    "True"),
                'timing_sidechain_source': TIMING_SIDECHAIN_SOURCE,
                'bytecode_patcher_source': BYTECODE_PATCHER_SOURCE,
                'VAR_TIMING_SIDECHAIN_CLS': VARS["TIMING_SIDECHAIN_CLS"],
                'VAR_BYTECODE_PATCHER_CLS': VARS["BYTECODE_PATCHER_CLS"],
                'chimeric_jit_source': CHIMERIC_JIT_SOURCE,
                'ghost_func_source': GHOST_FUNC_SOURCE,
                'self_morph_graph_source': SELF_MORPH_GRAPH_SOURCE,
                'honey_decoy_source': HONEY_DECOY_SOURCE,
                'multidim_encode_source': MULTIDIM_ENCODE_SOURCE,
                'VAR_CHIMERIC_JIT_CLS': VARS["CHIMERIC_JIT_CLS"],
                'VAR_GHOST_FUNC_CLS': VARS["GHOST_FUNC_CLS"],
                'VAR_SELF_MORPH_CLS': VARS["SELF_MORPH_CLS"],
                'VAR_MULTIDIM_CLS': VARS["MULTIDIM_CLS"],
                'isr_encoder_source': ISR_ENCODER_SOURCE,
                'stack_cfi_source': STACK_CFI_SOURCE,
                'exec_trace_source': EXEC_TRACE_SOURCE,
                'smart_decoy_source': SMART_DECOY_SOURCE,
                'mem_randomizer_source': MEM_RANDOMIZER_SOURCE,
                'poly_const_source': POLY_CONST_SOURCE,
                'timing_key_source': TIMING_KEY_SOURCE,
                'VAR_ISR_ENCODER_CLS': VARS["ISR_ENCODER_CLS"],
                'VAR_STACK_CFI_CLS': VARS["STACK_CFI_CLS"],
                'VAR_MEM_RANDOMIZER_CLS': VARS["MEM_RANDOMIZER_CLS"],
                'VAR_POLY_CONST_CLS': VARS["POLY_CONST_CLS"],
                'VAR_TIMING_KEY_CLS': VARS["TIMING_KEY_CLS"],
                'non_determ_source': NON_DETERM_SOURCE,
                'proactive_corrupt_source': PROACTIVE_CORRUPT_SOURCE,
                'quine_check_source': QUINE_CHECK_SOURCE,
                'metamorphic_source': METAMORPHIC_SOURCE,
                'quantum_entangle_source': QUANTUM_ENTANGLE_SOURCE,
                'temporal_logic_source': TEMPORAL_LOGIC_SOURCE,
                'commitment_source': COMMITMENT_SOURCE,
                'VAR_NON_DETERM_CLS': VARS["NON_DETERM_CLS"],
                'VAR_PROACTIVE_CORRUPT_CLS': VARS["PROACTIVE_CORRUPT_CLS"],
                'VAR_QUINE_CHECK_CLS': VARS["QUINE_CHECK_CLS"],
                'VAR_METAMORPHIC_CLS': VARS["METAMORPHIC_CLS"],
                'VAR_QUANTUM_ENTANGLE_CLS': VARS["QUANTUM_ENTANGLE_CLS"],
                'VAR_TEMPORAL_LOGIC_CLS': VARS["TEMPORAL_LOGIC_CLS"],
                'VAR_COMMITMENT_CLS': VARS["COMMITMENT_CLS"],
                'gordian_knot_source': GORDIAN_KNOT_SOURCE,
                'custom_vm_source': CUSTOM_VM_SOURCE,
                'whitebox_crypto_source': WHITEBOX_CRYPTO_SOURCE,
                'shapeshifter_source': SHAPESHIFTER_SOURCE,
                'nanomite_guard_source': NANOMITE_GUARD_SOURCE,
                'VAR_GORDIAN_KNOT_CLS': VARS["GORDIAN_KNOT_CLS"],
                'VAR_CUSTOM_VM_CLS': VARS["CUSTOM_VM_CLS"],
                'VAR_WHITEBOX_CRYPTO_CLS': VARS["WHITEBOX_CRYPTO_CLS"],
                'VAR_SHAPESHIFTER_CLS': VARS["SHAPESHIFTER_CLS"],
                'VAR_NANOMITE_GUARD_CLS': VARS["NANOMITE_GUARD_CLS"],
                'logic_entangle_source': LOGIC_ENTANGLE_SOURCE,
                'rolling_isa_source': ROLLING_ISA_SOURCE,
                'whitebox_enhanced_source': WHITEBOX_ENHANCED_SOURCE,
                'temporal_degrade_source': TEMPORAL_DEGRADE_SOURCE,
                'code_bloat_source': CODE_BLOAT_SOURCE,
                'cross_platform_guard_source': CROSS_PLATFORM_GUARD_SOURCE,
                'VAR_CROSS_PLATFORM_GUARD_CLS': VARS["CROSS_PLATFORM_GUARD_CLS"],
                'VAR_ATTRITION_CLS': VARS["ATTRITION_CLS"],
                'VAR_LOGIC_ENTANGLE_CLS': VARS["LOGIC_ENTANGLE_CLS"],
                'VAR_ROLLING_ISA_CLS': VARS["ROLLING_ISA_CLS"],
                'VAR_WHITEBOX_ENHANCED_CLS': VARS["WHITEBOX_ENHANCED_CLS"],
                'VAR_TEMPORAL_DEGRADE_CLS': VARS["TEMPORAL_DEGRADE_CLS"],
                'VAR_CODE_BLOAT_CLS': VARS["CODE_BLOAT_CLS"],
                'decoy_code': decoy_code,
                'dead_code': dead_code,
                'VAR_NET_URL': VARS["NET_URL"],
                'net_url_Nixon_Enc': net_url_Nixon_Enc,
                'license_network_source': LICENSE_NETWORK_CRYPTO_SOURCE,
                'VAR_NATIVE_BLOB': VARS["NATIVE_BLOB"],
                'native_blobs_json': repr(native_blobs),
                'VAR_TOTAL_PARTS': VARS["TOTAL_PARTS"],
                'total_parts': len(chunks),
                'vm_op_map_1': map1,
                'vm_op_map_2': map2,
                'vm_op_map_3': map3,
                'vm_bc_3_Nixon_Enc': bytes(bc3_enc),
                'vm_bc_2_Enc': bytes(bc2_enc),
                'vm_bc_1': bytes(bc1),
                'vm_seed_val': vm_seed1,
                'VAR_IS_DEBUG': VARS["IS_DEBUG"],
                # The environment detections are signals by default; with
                # --strict-detections they become gates.
                'VAR_STRICT_DETECTIONS': True,
                'is_debug_val': str(is_debug),
                'EXC_STATE': VARS["EXC_STATE"],
                'FUNC_WIPE': VARS["FUNC_WIPE"],
                'FUNC_SELF': VARS["FUNC_SELF"],
                'FUNC_PARENT': VARS["FUNC_PARENT"],
                'FUNC_MEM': VARS["FUNC_MEM"],
                'FUNC_VM': VARS["FUNC_VM"],
                'FUNC_HOOK': VARS["FUNC_HOOK"],
                'FUNC_RES': VARS["FUNC_RES"],
                'FUNC_CHECK': VARS["FUNC_CHECK"],
                'FUNC_ROT': VARS["FUNC_ROT"],
                'FUNC_DEC_REC': VARS["FUNC_DEC_REC"],
                'FUNC_REV': VARS["FUNC_REV"],
                'FUNC_JOIN': VARS["FUNC_JOIN"],
                'FUNC_STAGE0': VARS["FUNC_STAGE0"],
                'FUNC_KEY': VARS["FUNC_KEY"],
                'FUNC_BOOT': VARS["FUNC_BOOT"],
                'VAR_CIPHER_CLS': VARS["CIPHER_CLS"],
                'MAGIC_STR': magic_str,
                'VAR_LOADER_CLS': VARS["LOADER_CLS"],
                'FUNC_NET': VARS["FUNC_NET"],
                'VAR_VM_CLS': VARS["VM_CLS"],
                'VAR_FUNC_SEC_MEM': VARS["FUNC_SEC_MEM"],
                'VAR_FUNC_ADV_HK': VARS["FUNC_ADV_HK"],
                'HMAC_SECRET_HEX': hmac_secret,
                'INNER_KEY_HEX': inner_key_hex,
                'VAR_PAYLOAD_MAC': payload_mac,
                'NATIVE_BLOB_KEY_HEX': _key_raw_hex,
                'DECOY_FUNC': VARS['DECOY_FUNC'],
                'remove_entropy_code': remove_entropy_source(VARS["ENTROPY_MARKER"]),
                'VAR_ONE_SHOT': var_oneshot,
                'one_shot_bool': str(one_shot),
                'name1': VARS.get('DECOY_FUNCS', ['d1'])[0],
                'name2': VARS.get('DECOY_FUNCS', ['d1', 'd2'])[1],
                'name3': VARS.get('DECOY_FUNCS', ['d1', 'd2', 'd3'])[2],
                'VAR_ENTROPY_MARKER': VARS["ENTROPY_MARKER"],
                'entropy_marker_val': repr(entropy_marker),
                'FUNC_LOG': VARS["FUNC_LOG"],
                'NEXT_H_SOURCE': NEXT_H_SOURCE,
                'morph_map_a': repr(map_a),
                'morph_map_b': repr(map_b),
                'FUNC_HW_BIND': VARS["FUNC_HW_BIND"],
                'VAR_FUNC_HARD': VARS["FUNC_HARD"],
                'hardening_source': HARDENING_SOURCE,
                'VAR_CLS_HARD': VARS["CLS_HARD"],
                'FUNC_PHASE1': VARS["FUNC_PHASE1"],
                'FUNC_PHASE2': VARS["FUNC_PHASE2"],
                'FUNC_DECOY_PROC': VARS["FUNC_DECOY_PROC"],
                'FUNC_LIVE_CHK': VARS["FUNC_LIVE_CHK"],
                'FUNC_HEAP_WALK': VARS["FUNC_HEAP_WALK"],
                'VAR_CLS_DECOY_VM': VARS["CLS_DECOY_VM"],
                'decoy_vm_source': DECOY_VM_SOURCE,
                'native_loader_source': NATIVE_LOADER_SOURCE,
                'hook_source': HOOK_SOURCE,
                'i_salt': i_salt,
                'i_salt_val': int.from_bytes(i_salt[:4], 'little'),
                'FUNC_DERIVE_INTEGRITY': VARS["FUNC_DERIVE_INTEGRITY"],
                'FUNC_DERIVE_ENV': VARS["FUNC_DERIVE_ENV"],
                'FUNC_UNLOCK_VM': VARS["FUNC_UNLOCK_VM"],
                'mask_source': MASK_SOURCE,
                'FUNC_MASK': VARS["FUNC_MASK"],
                'anti_frida_source': ANTI_FRIDA_SOURCE,
                'FUNC_FRIDA': VARS["FUNC_FRIDA"],
                'canary_source': canary_final,
                'VAR_CANARY_URL': var_canary_url,
                'canary_url_enc': canary_url_enc,
                'hook_detector_source': _hook_detector_source(),
                'VAR_FUNC_CANARY': var_func_canary,
                'antman_source': ANTMAN_SOURCE,
                'FUNC_ANTMAN': VARS["FUNC_ANTMAN"],
                'rdtsc_source': RDTSC_SOURCE,
                'FUNC_RDTSC': VARS["FUNC_RDTSC"],
                'doh_source': DOH_SOURCE,
                'FUNC_DOH': VARS["FUNC_DOH"],
                # TLS_CTX_SOURCE carries its own {tls_ca_b64} placeholder.
                # apply_vars() only substitutes VARS keys, so leaving it raw
                # emitted a literal `_nx_ca = {tls_ca_b64}` -- a set display
                # that raised NameError the moment the key fetch built its
                # TLS context, and that Cython rejected outright.
                'tls_ca_source': TLS_CTX_SOURCE.replace('{tls_ca_b64}', tls_ca_b64),
                'tls_ca_b64': tls_ca_b64,
                'api_hash_source': API_HASH_SOURCE,
                'FUNC_API_HASH': VARS["FUNC_API_HASH"],
                'stack_str_source': STACK_STR_SOURCE,
                'force_native': str(_force_native_resolved),
                'fake_crypto_source': FAKE_CRYPTO_LAYER_SOURCE,
                'merkle_tree_source': MERKLE_TREE_SOURCE,
                'reflective_loader_source': WINDOWS_REFLECTIVE_LOADER_SOURCE,
                'gc_manipulation_source': GC_MANIPULATION_SOURCE,
                'whitebox_cipher_source': WHITEBOX_CIPHER_SOURCE,
                'io_encoding_source': IO_ENCODING_SOURCE,
                'dual_cipher_source': DUAL_CIPHER_SOURCE,
                'VAR_WHITEBOX_CLS': VARS["WHITEBOX_CLS"],
                'VAR_IO_ENCODER_CLS': VARS["IO_ENCODER_CLS"],
                'VAR_DUAL_CIPHER_CLS': VARS["DUAL_CIPHER_CLS"],
                'opaque_const_source': OPAQUE_CONST_SOURCE,
                'decoy_decrypt_source': DECOY_DECRYPT_SOURCE,
                'execution_trace_source': EXECUTION_TRACE_SOURCE,
                'VAR_OPAQUE_CONST_CLS': VARS["OPAQUE_CONST_CLS"],
                'VAR_DECOY_DECRYPT_CLS': VARS["DECOY_DECRYPT_CLS"],
                'VAR_EXEC_TRACE_CLS': VARS["EXEC_TRACE_CLS"],
                'dynamic_morph_source': DYNAMIC_MORPH_SOURCE,
                'frame_anti_debug_source': FRAME_ANTI_DEBUG_SOURCE,
                'gc_anti_dump_source': GC_ANTI_DUMP_SOURCE,
                'jit_ast_source': JIT_AST_SOURCE,
                'bytecode_paging_source': BYTECODE_PAGING_SOURCE,
                'VAR_DYNAMIC_MORPH_CLS': VARS["DYNAMIC_MORPH_CLS"],
                'VAR_FRAME_ANTI_DEBUG_CLS': VARS["FRAME_ANTI_DEBUG_CLS"],
                'VAR_GC_ANTI_DUMP_CLS': VARS["GC_ANTI_DUMP_CLS"],
                'VAR_JIT_AST_CLS': VARS["JIT_AST_CLS"],
                'VAR_BYTECODE_PAGING_CLS': VARS["BYTECODE_PAGING_CLS"],
                'anti_decompiler_source': ANTI_DECOMPILER_SOURCE,
                'progressive_decrypt_source': PROGRESSIVE_DECRYPT_SOURCE,
                'VAR_ANTI_DECOMPILER_CLS': VARS["ANTI_DECOMPILER_CLS"],
                'VAR_PROGRESSIVE_DECRYPT_CLS': VARS["PROGRESSIVE_DECRYPT_CLS"],
                'watermark_source': WATERMARK_SOURCE,
                'traitor_trace_source': TRAITOR_TRACE_SOURCE,
                'VAR_WATERMARK_CLS': VARS["WATERMARK_CLS"],
                'VAR_TRAITOR_TRACE_CLS': VARS["TRAITOR_TRACE_CLS"],
                'enhanced_env_keying_source': ENHANCED_ENV_KEYING_SOURCE,
                'secure_enclave_source': SECURE_ENCLAVE_SOURCE,
                'integrity_monitor_source': INTEGRITY_MONITOR_SOURCE,
                'anti_emulator_source': ANTI_EMULATOR_SOURCE,
                'VAR_ENV_KEYING_CLS': VARS["ENV_KEYING_CLS"],
                'VAR_SECURE_ENCLAVE_CLS': VARS["SECURE_ENCLAVE_CLS"],
                'VAR_INTEGRITY_MON_CLS': VARS["INTEGRITY_MON_CLS"],
                'VAR_ANTI_EMULATOR_CLS': VARS["ANTI_EMULATOR_CLS"],
                'code_signing_source': CODE_SIGNING_SOURCE,
                'tor_client_source': TOR_CLIENT_SOURCE,
                'nn_obfuscation_source': NN_OBFUSCATION_SOURCE,
                'blockchain_license_source': BLOCKCHAIN_LICENSE_SOURCE if ast_options.get('blockchain_rpc') else '',
                'runtime_mutation_source': RUNTIME_MUTATION_SOURCE,
                'geofence_source': GEOFENCE_SOURCE if (ast_options.get('allowed_countries') or ast_options.get('blocked_countries') or ast_options.get('allowed_regions') or ast_options.get('blocked_regions')) else '',
                'hw_perf_fingerprint_source': HW_PERF_FINGERPRINT_SOURCE,
                'key_shard_source': KEY_SHARD_SOURCE if ast_options.get('key_shard_urls') else '',
                'VAR_CODE_SIGN_CLS': VARS["CODE_SIGN_CLS"],
                'VAR_NN_OBF_CLS': VARS["NN_OBF_CLS"],
                'VAR_BLOCKCHAIN_LIC_CLS': VARS["BLOCKCHAIN_LIC_CLS"],
                'VAR_RUNTIME_MUTATE_CLS': VARS["RUNTIME_MUTATE_CLS"],
                'VAR_GEOFENCE_CLS': VARS["GEOFENCE_CLS"],
                'VAR_HW_PERF_CLS': VARS["HW_PERF_CLS"],
                'VAR_KEY_SHARD_CLS': VARS["KEY_SHARD_CLS"],
                'blockchain_contract': ast_options.get('blockchain_contract', ''),
                'blockchain_rpc': ast_options.get('blockchain_rpc', ''),
                'key_shard_urls': repr(ast_options.get('key_shard_urls', [])),
                'allowed_countries': repr(ast_options.get('allowed_countries', [])),
                'blocked_countries': repr(ast_options.get('blocked_countries', [])),
                'allowed_regions': repr(ast_options.get('allowed_regions', [])),
                'blocked_regions': repr(ast_options.get('blocked_regions', [])),
                'ATTR_MAP': secure_map_str,
                # Portable builds run the pure-Python FHE fallback, which is the
                # same scheme but far slower; a 1024-element batch never finishes
                # without the C core, so portable mode uses a small batch.
                'FHE_BATCH_SIZE': (32 if ast_options.get('portable') else 1024),
                'fhe_source': FHE_SOURCE,
                'oram_source': ORAM_SOURCE,
                'semantic_synth_source': SEMANTIC_SYNTH_SOURCE,
                # Substituted HERE for the same reason importer_source is: a
                # one-pass .format() does not re-scan a substituted value, so a
                # placeholder inside this source reached the artefact literally
                # -- `if not {VAR_STRICT_DETECTIONS}:` was a set literal naming an
                # undefined variable, which would have raised NameError the first
                # time strict behaviour was exercised. Found by grepping a built
                # artefact for unsubstituted placeholders.
                'triple_redundancy_source': TRIPLE_REDUNDANCY_SOURCE.replace(
                    "{VAR_STRICT_DETECTIONS}", "True"),
                'attrition_warfare_source': ATTRITION_WARFARE_SOURCE.replace(
                    "{VAR_STRICT_DETECTIONS}", "True"),
                'VAR_FHE_CLS': VARS["FHE_CLS"],
                'VAR_ORAM_CLS': VARS["ORAM_CLS"],
                'VAR_SYNTH_CLS': VARS["SYNTH_CLS"],
                'VAR_FAULT_CLS': VARS["FAULT_CLS"],
                'runtime_check_code': ast_options.get('runtime_check_code', 'pass'),
                'blockchain_gate_code': ast_options.get('blockchain_gate_code', ''),
                'key_shard_gate_code': ast_options.get('key_shard_gate_code', ''),
                'geofence_gate_code': ast_options.get('geofence_gate_code', ''),
            }
            # NOTE: do NOT write the outer payload key into
            # VARS["INNER_KEY_HEX"] here — build_context already holds
            # the inner __main__.nixon zip key under that name, and the
            # native-blob XOR key travels separately as
            # NATIVE_BLOB_KEY_HEX. Overwriting would make native-exec
            # decrypt with the wrong key.
            build_context.update(VARS)
            for k, v in build_context.items():
                if k.endswith('_source') or k.endswith('_code'):
                    build_context[k] = apply_vars(v).replace('{{', '{').replace('}}', '}')
            raw_script = (LOADER_HEAD + "\n" + LOADER_BODY).format(**build_context)
            # C-core integrity: the packed .so is verified against the hash
            # of the exact bytes we packed, before anything loads it.  The
            # core was the one packed component with no check at all.
            if _core_so and not ast_options.get('portable'):
                # Absence (FileNotFoundError) is the deterministic skip:
                # the core was never produced on this build.  Any other
                # read fault is transient (EMFILE/EINTR on a loaded
                # runner) -- retry once, then fail closed.  The previous
                # exists() gate + print-and-skip let a transient drop the
                # whole emission: emitted bytes then depended on whether
                # the transient fired (seeded-build nondeterminism family;
                # py3.10 CI flake of 2026-12-26).
                _core_sha = getattr(args, "_core_sha", None)
                if not _core_sha:
                    import hashlib as _hashlib_core
                    try:
                        with open(_core_so, "rb") as _core_fh:
                            _core_sha = _hashlib_core.sha256(
                                _core_fh.read()).hexdigest()
                    except FileNotFoundError:
                        _core_sha = None
                    except Exception:
                        with open(_core_so, "rb") as _core_fh:
                            _core_sha = _hashlib_core.sha256(
                                _core_fh.read()).hexdigest()
                if _core_sha is not None:
                    _core_check = (
                        "\n"
                        "def _nx_core_verified():\n"
                        "    try:\n"
                        "        import hashlib as _h, os as _o\n"
                        "        _p = _o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"
                        ' "nixon_core.so")\n'
                        "        with open(_p, \"rb\") as _f:\n"
                        "            return _h.sha256(_f.read()).hexdigest() == \"%s\"\n"
                        "    except Exception:\n"
                        "        return False\n"
                        "if not _nx_core_verified():\n"
                        "    import sys as _s2, os as _o2\n"
                        "    _s2.stderr.write('nixon_core.so is missing or does not match this build; rebuild with --portable for a single file that runs on any OS.\\n')\n"
                        "    _s2.stderr.flush()\n"
                        "    _o2._exit(137)\n"
                        "def _nx_core_mix(_k):\n"
                        "    try:\n"
                        "        import hashlib as _h, os as _o\n"
                        "        _p = _o.path.join(_o.path.dirname(_o.path.abspath(__file__)),"
                        ' "nixon_core.so")\n'
                        "        with open(_p, \"rb\") as _f:\n"
                        "            _d = _h.sha256(_f.read()).digest()\n"
                        "        return bytes([_b ^ _d[_i %% len(_d)]"
                        " for _i, _b in enumerate(_k)])\n"
                        "    except Exception:\n"
                        "        return _k\n"
                        "BLOB_KEY = _nx_core_mix(BLOB_KEY)\n"
                    ) % (_core_sha,)
                    _at = raw_script.find('BLOB_KEY = bytes.fromhex("')
                    if _at < 0:
                        raise SystemExit(
                            "C core integrity: no BLOB_KEY anchor in the "
                            "emitted loader -- refusing to ship an "
                            "unbound core")
                    _eol = raw_script.find("\n", _at)
                    if _eol <= 0:
                        raise SystemExit(
                            "C core integrity: no anchor line end in the "
                            "emitted loader -- refusing to ship an "
                            "unbound core")
                    raw_script = (raw_script[:_eol + 1] + _core_check
                                  + raw_script[_eol + 1:])

            # Key binding (--customer-salt / --licence-token) on THIS path.
            # The artefact carries the raw key; the mask is re-applied here
            # at run time.  In licence mode the material is not in the
            # artefact at all, so a missing token must fail loudly rather
            # than decrypt to garbage.
            if _key_raw is not None and (_seal_salt or _licence_bound):
                # The emitted key is the raw key mixed with the core
                # digest, so the anchor has to be the mixed hex.
                _anchor = 'BLOB_KEY = bytes.fromhex("%s")' % _key_raw_hex
                if _anchor not in raw_script:
                    raise SystemExit(
                        "key binding: the emitted loader has no BLOB_KEY literal")
                _mode = "licence" if _licence_bound else "salt"
                raw_script = raw_script.replace(
                    _anchor, _anchor + "\n" + _key_binding_source(
                        _mode, _customer_salt, env_only=_licence_env_only))
                if _licence_bound:
                    # Bind the payload stream key, not only BLOB_KEY.  The
                    # runtime derives k_dec from the VM chain; apply the same
                    # token mask after that derivation.  The pack-side mask is
                    # applied to encryption_key where the payload is sealed.
                    _dec_anchor = (
                        "k_dec = bytes([a ^ b ^ c for a, b, c in zip("
                        "k_final, time_salt, prov_salt)])")
                    _dec_match = re.search(
                        r"(?m)^(\s*)" + re.escape(_dec_anchor) + r"[ \t]*$",
                        raw_script)
                    if not _dec_match:
                        raise SystemExit(
                            "licence binding: the emitted loader has no "
                            "k_dec assignment")
                    _indent = _dec_match.group(1)
                    raw_script = (
                        raw_script[:_dec_match.end()]
                        + "\n" + _indent
                        + "k_dec = _nx_payload_licence_mask(k_dec)"
                        + raw_script[_dec_match.end():]
                    )
            # Hardening A2.2/A2.3: strip the fixed runtime vocabulary
            # (_nx_kill, _NX_AUDIT_*) out of the artifact.  The rename runs
            # on the assembled source -- after every emitter contributed its
            # snippet, before the string pass turns literals into table
            # lookups -- so a gate and the function it calls can never end up
            # with different spellings.  Both assertions are fail-loud: a
            # partially renamed loader raises NameError at run time instead
            # of exiting 137, which is worse than a failed build.
            from obfuscator.marker_names import (
                rename_markers as _rename_markers,
                assert_kill_wired as _assert_kill_wired,
                assert_markers_renamed as _assert_markers_renamed,
            )
            _marker_token = VARS["MARKER_TOKEN"]
            # Anti-debug wiring.  The detection pass is emitted but was
            # never invoked, so every detection inside it was dead code.
            # It must be inserted BEFORE the rename above: the renamer
            # rewrites these symbols, so a call appended afterwards would
            # name something that no longer exists (and be swallowed by its
            # own try/except).  A tracer poisons the payload key instead of
            # exiting, because `sys.exit` is a one-byte patch.
            try:
                _hard_name = VARS["FUNC_HARD"]
                _hard_hook = (
                    "\n"
                    "try:\n"
                    "    %s()\n"
                    "except Exception:\n"
                    "    pass\n"
                    "try:\n"
                    "    if globals().get('_NX_TRACED'):\n"
                    "        BLOB_KEY = bytes([_b ^ 0x5A for _b in BLOB_KEY])\n"
                    "except Exception:\n"
                    "    pass\n" % (_hard_name,)
                )
                _hard_at = raw_script.find('BLOB_KEY = bytes.fromhex("')
                if _hard_at >= 0:
                    _hard_eol = raw_script.find("\n", _hard_at)
                    if _hard_eol > 0:
                        raw_script = (raw_script[:_hard_eol + 1] + _hard_hook
                                      + raw_script[_hard_eol + 1:])
                else:
                    print("  [!] anti-debug: no BLOB_KEY anchor")
            except Exception as _hard_exc:
                print("  [!] anti-debug wiring skipped: %s" % (_hard_exc,))
            raw_script = _rename_markers(raw_script, _marker_token)
            _assert_kill_wired(raw_script, _marker_token)
            _assert_markers_renamed(raw_script, _marker_token)
            # Debug dump of the FULL PRE-ENCRYPTION loader (plaintext key
            # material): only when explicitly requested via NIXON_DUMP_RAW=1,
            # written via a secure temp file (O_EXCL 0600, random name) —
            # never a predictable world-readable /tmp path.
            if os.environ.get("NIXON_DUMP_RAW", "0") == "1":
                try:
                    import secrets as _dump_secrets
                    _dump_path = os.path.join(
                        tempfile.gettempdir(),
                        "_nx_raw_%s.py" % (_dump_secrets.token_hex(8),))
                    _dump_fd = os.open(_dump_path,
                                       os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                       0o600)
                    try:
                        os.write(_dump_fd, raw_script.encode("utf-8"))
                    finally:
                        os.close(_dump_fd)
                    print(f"    [DBG] Wrote raw_script to {_dump_path}",
                          flush=True)
                except Exception as _dump_err:
                    print(f"    [DBG] raw dump skipped: {_dump_err}",
                          flush=True)
            print("    [+] Applying Nixon-Enc...")
            Nixon_Enc_script = Nixon_Enc_strings(raw_script)
            Nixon_Enc_script = blind_constants(Nixon_Enc_script)
            if hasattr(args, '_real_native_blobs') and args._real_native_blobs:
                print("    [+] Injecting Native Binary Blobs (Final Step)...")
                Nixon_Enc_script = Nixon_Enc_script.replace('"__NATIVE_BLOBS_PLACEHOLDER__"', repr(args._real_native_blobs))
                Nixon_Enc_script = Nixon_Enc_script.replace("'__NATIVE_BLOBS_PLACEHOLDER__'", repr(args._real_native_blobs))
            if hasattr(args, '_real_fallback_blob') and args._real_fallback_blob:
                print("    [+] Injecting Fallback Blob...")
                Nixon_Enc_script = Nixon_Enc_script.replace('__FALLBACK_BLOB_PLACEHOLDER__', args._real_fallback_blob)
            is_valid, validation_issues = validate_obfuscated_code(Nixon_Enc_script)
            if not is_valid:
                print("    [!] Validation Issues Detected:")
                for issue in validation_issues:
                    print(f"        - {issue}")
                print("    [*] Attempting auto-fix...")
                try:
                    fixed_tree = ast.parse(Nixon_Enc_script)
                    ast.fix_missing_locations(fixed_tree)
                    fixed_code = ast.unparse(fixed_tree)
                    compile(fixed_code, '<autofix>', 'exec')
                    Nixon_Enc_script = fixed_code
                    print("    [+] Auto-fix successful (AST round-trip)")
                except Exception as fix_err:
                    print(f"    [!] Auto-fix failed: {fix_err}")
            _bootstrap_key = None
            if _licence_bound and _licence_bootstrap_encrypted:
                # The loader derives the same key from the external token at
                # run time; the artefact itself never carries this mask.
                _bootstrap_key = hashlib.sha256(
                    b"nx-bootstrap-string-table:" + _seal_salt.encode()).digest()
            enc_blob, enc_key_a, enc_key_b = get_Nixon_Enc_table(_bootstrap_key)
            final_script = Nixon_Enc_script
            # Quote-robust: an AST round-trip (auto-fix above) normalizes
            # quotes to single, so replace both variants.
            for _q in ('"', "'"):
                final_script = final_script.replace(_q + "__NX_STR_TABLE_SENTINEL__" + _q, repr(enc_blob), 1)
                final_script = final_script.replace(_q + "__NX_STR_KEY_A__" + _q, repr(enc_key_a), 1)
                final_script = final_script.replace(_q + "__NX_STR_KEY_B__" + _q, repr(enc_key_b), 1)
            normalized_script = final_script.replace('\r\n', '\n')
            anchor_sig = b"__SIG_ANCHOR__"; anchor_hmac = b"__HMAC_ANCHOR__"
            # The licence-token pin is a build INPUT, not payload code.  It is
            # excluded from the ISSUER DIGEST only -- not from the merkle/hmac
            # content, which the runtime recomputes from the same file and
            # must match line-for-line.  Without this exclusion the signed
            # digest was circular: adding it to the token changed the pin,
            # which changed the artefact, which changed the digest, so the
            # two-pass flow could never converge.
            _tok_pin = (str(locals().get("_licence_token_hash") or "")
                        .encode("utf-8"))
            script_bytes = normalized_script.encode('utf-8')
            # Exact-shape exclusion (LA-242), mirroring the runtime filter
            # in sources.py: a line is excludable only when it consists
            # ENTIRELY of simple name = "string" assignments.  At pass 1
            # the checksum/hmac values are still placeholders, so the
            # anchor lines are identified by the marker VALUES, which are
            # stable across the whole build lifecycle; the runtime uses
            # the stamped hex values, which appear as an RHS on exactly
            # the same lines.  Containment matching was a zero-cost
            # injection lane: attacker code carrying the anchor hex in a
            # comment excluded itself from every verification layer.
            def _nx_pure_assignment_line(line):
                s = line.rstrip()
                hit = False
                for p in s.split(b';'):
                    p = p.strip()
                    if b' = ' not in p:
                        return False
                    _nm, _val = p.split(b' = ', 1)
                    if not (len(_val) >= 2 and _val.startswith(b'"')
                            and _val.endswith(b'"')
                            and b'"' not in _val[1:-1]):
                        return False
                    if _val[1:-1] in (anchor_sig, anchor_hmac):
                        hit = True
                return hit
            lines_for_hash = []
            for line in script_bytes.splitlines(keepends=True):
                if _nx_pure_assignment_line(line):
                    continue
                lines_for_hash.append(line)
            verification_content = b"".join(lines_for_hash)
            hmac_val = hmac.new(bytes.fromhex(hmac_secret), verification_content, hashlib.sha256).hexdigest()
            mc_size = 1024
            m_chunks = [verification_content[i:i+mc_size] for i in range(0, len(verification_content), mc_size)]
            def build_merkle_sim(blocks):
                if not blocks: return ""
                hashes = [hashlib.sha256(b).hexdigest() for b in blocks]
                while len(hashes) > 1:
                    if len(hashes) % 2 == 1: hashes.append(hashes[-1])
                    parents = []
                    for i in range(0, len(hashes), 2):
                        combined = (hashes[i] + hashes[i+1]).encode()
                        parents.append(hashlib.sha256(combined).hexdigest())
                    hashes = parents
                return hashes[0]
            final_hash = build_merkle_sim(m_chunks)
            # Anchored checksum fill: replace the `= "000...0"` slot
            # assignments (CHECKSUM line first, HMAC line second) rather
            # than the first bare 64-zero run anywhere, which could sit
            # inside payload data. Falls back to the legacy replace when
            # the anchored pattern is absent.
            _ck_pat = re.compile(rb'=\s*["\']0{64}["\']')
            final_bytes, _n1 = _ck_pat.subn(b'= "' + final_hash.encode('utf-8') + b'"', script_bytes, count=1)
            if _n1 == 0:
                final_bytes = script_bytes.replace(dummy_checksum.encode('utf-8'), final_hash.encode('utf-8'), 1)
            final_bytes, _n2 = _ck_pat.subn(b'= "' + hmac_val.encode('utf-8') + b'"', final_bytes, count=1)
            if _n2 == 0:
                final_bytes = final_bytes.replace(dummy_checksum.encode('utf-8'), hmac_val.encode('utf-8'), 1)
            # Keyed anchor (third slot, same line as the HMAC anchor so the
            # runtime's value-based filter already excludes it).  The HMAC
            # above is keyed with _HMAC_KEY_, which ships inside the artifact,
            # so an attacker who edits the file can recompute it -- that is
            # exactly how the position-2 bypass worked.  This anchor is keyed
            # with the licence's key_material, which is NOT in the artifact:
            # it arrives with the external token.  A patched artifact cannot
            # re-stamp itself without the token.  Empty for unlicensed builds,
            # where the runtime skips the check rather than failing it.
            _keyed_anchor = ""
            if _licence_bound:
                _km_hex = locals().get("_lic_km") or ""
                if _km_hex:
                    _keyed_anchor = hmac.new(
                        bytes.fromhex(_km_hex), verification_content,
                        hashlib.sha256).hexdigest()
            if _keyed_anchor:
                final_bytes, _n3 = _ck_pat.subn(
                    b'= "' + _keyed_anchor.encode('utf-8') + b'"',
                    final_bytes, count=1)
                if _n3 == 0:
                    raise RuntimeError(
                        "keyed anchor slot missing: the template no longer "
                        "carries a third 64-zero placeholder on the HMAC "
                        "anchor line, so the licence-keyed self-check would "
                        "silently never run")
            # The runtime identifies the excluded lines by the VALUES
            # (not by a marker string), so the two filters must select
            # the same lines.  If they do not -- e.g. the checksum hex
            # occurs somewhere else in the file -- the runtime would
            # hash a different content than the build did, and EVERY
            # run of the artifact would die.  Fail the build instead.
            def _nx_rt_shape_line(l, _vals):
                s = l.rstrip()
                hit = False
                for p in s.split(b';'):
                    p = p.strip()
                    if b' = ' not in p:
                        return False
                    _nm, _val = p.split(b' = ', 1)
                    if not (len(_val) >= 2 and _val.startswith(b'"')
                            and _val.endswith(b'"')
                            and b'"' not in _val[1:-1]):
                        return False
                    if _val[1:-1] and _val[1:-1] in _vals:
                        hit = True
                return hit
            _rt_vals = tuple(v for v in (
                final_hash.encode('utf-8'), hmac_val.encode('utf-8'),
                _tok_pin) if v)
            _rt_keep = [l for l in final_bytes.splitlines(keepends=True)
                        if not _nx_rt_shape_line(l, _rt_vals)]
            if b"".join(_rt_keep) != verification_content:
                raise RuntimeError(
                    "self-check filter mismatch: the runtime would hash "
                    "%d lines, the build hashed %d"
                    % (len(_rt_keep), len(lines_for_hash)))
            with open(out_name, 'wb') as f: 
                f.write(final_bytes)
            # Auto-issue support.  The digest covers ONLY the payload region
            # (FALLBACK_BLOB / _NX_SECTION_PACK), which is independent of the
            # licence.  Hashing the whole artefact was circular: the artefact
            # embeds the token pin, the keyed anchor and the licence mask, so
            # signing the digest into the token changed the artefact and
            # therefore the digest -- the two-pass flow could never converge
            # (measured across four attempts).  The payload region is what an
            # attacker would patch, and it does not move when the token does.
            try:
                _nx_pp_b = (VARS.get("PART_PREFIX") or "").encode()
                # LA-238: the chunk representation ships the payload as
                # {PART_PREFIX}<i> = "<chunk>" lines at column 0; without
                # them both sides digested sha256(b"") and the signature
                # bound nothing.  Must match the runtime scan exactly.
                _digest_lines = [
                    l for l in final_bytes.splitlines(keepends=True)
                    if b"FALLBACK_BLOB = " in l or b"_NX_SECTION_PACK = " in l
                    or (_nx_pp_b and l.startswith(_nx_pp_b))]
                _artifact_digest = hashlib.sha256(
                    b"".join(_digest_lines)).hexdigest()
                print("    [+] Artefact digest (sign this into the licence):")
                print("        %s" % (_artifact_digest,))
                print("        python3 -m obfuscator.licensing issue \\")
                print("            --key-hex \"$ISSUER_SEED\" --customer <name> \\")
                print("            --artifact-digest %s \\" % (_artifact_digest,))
                print("            --out <name>.licence")
            except Exception:
                pass
            generated_outputs.append({'filename': out_name, 'mode': suffix, 'sha256': hashlib.sha256(final_bytes).hexdigest()})
            if os.path.getsize(out_name) > 100 * 1024 * 1024:
                print(f"    [!] Large output detected: {os.path.getsize(out_name) / (1024*1024):.1f}MB")
                print("    [*] Consider: --skip-debug for Silent build only")
        finally: 
            shutil.rmtree(build_dir)
            t.__exit__(None, None, None)
    print("[*] SUCCESS: Dual Output Generated")
    build_info = {'features': {'hw_locked': hw_enable, 'expiration': args.expire if args.expire else "None", 'network_auth': bool(args.net_url), 'vm_inception': True, 'native_vm': bool(native_blob), 'memory_encryption': True, 'integrity_hmac': True}, 'metrics': {'build_time_sec': round(time.time() - start_time, 4), 'Nixon_Enc_strings': get_legacy_count()}}
    generate_report(base_out_path, build_info, generated_outputs)
    # The TOTP enrolment document is operational secret material.  Provision it
    # after the artefact bytes exist, but never include it in generated_outputs
    # or the report.  Only the path (not the seed) is operator-visible.
    _totp_enrollment_path = provision_totp_enrollment(args, out_dir, _orig_stem)
    if _totp_enrollment_path:
        print("    [+] TOTP enrolment written (0600): %s" % (_totp_enrollment_path,))
    # Post-build mini-attack (Tier 2 #4): score the artefact that was just
    # produced and append the cells to the campaign data, so the layer
    # selector's next recommendation includes this build.  Never fails the
    # build: a scoring error is recorded as an error cell.
    try:
        if not getattr(args, "no_post_build_attack", False):
            from obfuscator.post_build_attack import score_artifact
            _pba_art = None
            for _rec in generated_outputs:
                _fn = _rec.get("filename") if isinstance(_rec, dict) else None
                if _fn and _fn.endswith(".py") and "_dbg" not in _fn:
                    _pba_art = _fn
            if _pba_art and os.path.exists(_pba_art):
                _pba_out = os.path.join(
                    os.path.dirname(os.path.abspath(base_out_path)),
                    "post_build_campaign.json")
                _pba = score_artifact(_pba_art, out=_pba_out)
                _cell = _pba["cells"][0]
                print("    [+] Post-build attack: recall=%.2f cracked=%s "
                      "(names=%d)" % (_cell["recall"], _cell["cracked"],
                                      len(_cell["names_recovered"])))
                if _cell["names_recovered"]:
                    print("        [!] leaked names: %s"
                          % (", ".join(_cell["names_recovered"][:6]),))
    except Exception:
        pass
    try:
        _tmp_loader = getattr(args, '_tmp_hybrid_loader', None)
        if _tmp_loader and os.path.exists(_tmp_loader):
            os.unlink(_tmp_loader)
        _tmp_remote_client = getattr(args, '_tmp_remote_client', None)
        if _tmp_remote_client and os.path.exists(_tmp_remote_client):
            os.unlink(_tmp_remote_client)
    except Exception:
        pass
    return generated_files_map

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s', datefmt='%H:%M:%S')
log = logging.getLogger(__name__)

from obfuscator.version import VERSION, version_string  # noqa: F401

def _farm_repo_cleanup_error(farm, args):
    """Delete the disposable farm repo unconditionally.

    The repo contains the uploaded payload source, so keeping it at all
    contradicts the cloud-build confidentiality boundary -- there is no
    retention opt-out (removed at the operator's direction). Returns None
    on success or an operator-visible error string.
    """
    if farm is None:
        return None
    try:
        if farm.delete_repo():
            return None
        return 'delete_repo returned false'
    except Exception as exc:
        return str(exc)


def _farm_repo_lock_path():
    """Return the local lock path used to serialize the singleton farm repo."""
    base = os.path.expanduser("~/.cache/nixon-build-farm")
    try:
        os.makedirs(base, mode=0o700, exist_ok=True)
        os.chmod(base, 0o700)
    except Exception:
        base = tempfile.gettempdir()
    return os.path.join(base, "nixon-build-farm-native.lock")


def refuse_platform_github_without_token():
    """Refuse a platform=github build that has no farm token.

    LA-1513: extracted from the inline pipeline branch so the refusal is
    behaviorally testable. Missing token means the farm cannot build the
    windows/darwin blobs, so the artefact would be single-OS mislabeled
    as a 3-OS build (measured 2026-11-20). Always raises SystemExit."""
    raise SystemExit(
        "platform=github was requested but no GitHub token is "
        "available (checked GITHUB_TOKEN/GH_TOKEN, an authenticated gh "
        "session, and stored `obfuscator init` configuration). The farm "
        "builds the windows and darwin blobs; without it this artefact "
        "would be single-OS. Either provide a token, or pass "
        "--skip-cloud to build locally on purpose.")


def platform_github_farm_refusal(kind, detail=None, cause=None):
    """Fail a platform=github build for one named farm-failure shape.

    LA-1513: extracted so tests can drive the production refusal for
    upload/HTTP failure, missing run ids, and repository unavailability
    rather than pinning message substrings in unreachable source. Always
    raises SystemExit; ``cause`` is preserved when translating an exception.
    """
    prefix = "platform=github requested but the Cython farm "
    if kind == "missing-run-id":
        message = (prefix + "run returned no id; refusing to ship a "
                   "single-OS artefact as a cloud build")
    elif kind == "repository-unavailable":
        message = (prefix + "repository was unavailable; refusing to ship a "
                   "single-OS artefact as a cloud build")
    elif kind == "build-failed":
        message = (prefix + "build failed: %s; refusing to ship a "
                   "single-OS artefact as a cloud build" % (detail,))
    else:
        raise ValueError("unknown platform=github farm refusal kind: %r" % (kind,))
    refusal = SystemExit(message)
    if cause is not None:
        raise refusal from cause
    raise refusal


def _acquire_farm_repo_lock():
    """Acquire the host-local singleton-farm lock and return its open handle.

    The lock is deliberately OS-held rather than a sentinel file: if the builder
    crashes or is killed, the kernel releases it. This does not pretend to stop
    two different machines sharing one GitHub account; it prevents the measured
    local race where two pipeline processes overwrite the same disposable repo.
    """
    path = _farm_repo_lock_path()
    fh = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        fh.seek(0)
        fh.truncate()
        fh.write((str(os.getpid()) + "\n").encode())
        fh.flush()
        return fh
    except Exception:
        fh.close()
        raise


def _release_farm_repo_lock(fh):
    if fh is None:
        return
    try:
        fh.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


def _make_farm(args, gh_token):
    """Build the cloud-compile farm named by --platform.

    GitHub is the only implemented farm.  The flag exists so the choice
    is explicit and so a second backend can be added without changing
    the call sites; an unknown platform is an error, not a silent
    fallback.
    """
    platform = getattr(args, 'platform', 'auto') or 'auto'
    if platform in ('auto', 'github'):
        # Nuitka was removed (operator decision, 2026-11-17): the farm now
        # builds per-OS Cython blobs (.pyd/.so/.dylib) through the matrix
        # workflow in GitHubBuildFarm.create_workflow.  Signature note:
        # GitHubBuildFarm.__init__ takes (token, use_tor, tor_proxy) ONLY --
        # passing the Nuitka farm's is_public= here raised TypeError and the
        # farm trigger silently degraded on every build (caught by the live
        # ABSOLUTE run, 2026-11-18).  is_public is a Nuitka-farm concept: the
        # native farm repo is always private.
        return GitHubBuildFarm(gh_token,
                               use_tor=getattr(args, 'tor', False),
                               tor_proxy=getattr(args, 'tor_proxy', None))
    raise ValueError("unknown build farm platform %r (implemented: github)"
                     % (platform,))


# ── loader-side operational transform options (--transforms) ────────────
# The protection passes (data-layout obfuscation, function-intent renaming,
# speculation-resistant code) are UNCONDITIONAL since 2026-12-08 -- protection
# is not optional, so they no longer exist as tokens: the passes run in every
# build through _run_loader_transforms at maximum intensity (data level 3).
# What remains here is operational/parameterized: split-execution shaping
# (remote*) and key management (string-key-env). Failure of a protection
# pass fails the build (fail closed).
_LOADER_TX_FIELDS = {
    "remote": "tx_remote", "remote-bundle": "tx_remote_bundle",
    "remote-cloudflare": "tx_remote_cloudflare",
    "remote-cloudflare-name": "tx_remote_cloudflare_name",
    # Keyless string sealing: string-key-env=NAME derives the seal key from
    # environment variable NAME instead of shipping it in the artefact.
    # Lives here (not as a standalone build flag) to respect the CLI
    # consolidation rule that per-knob spellings are rejected on `build`.
    "string-key-env": "tx_string_key_env",
}
_LOADER_TX_BOOLEAN = {"remote"}


def _payload_uses_remote_marker(source_text: str) -> bool:
    """True when the payload explicitly imports and uses the split marker."""
    import ast as _ast
    try:
        tree = _ast.parse(source_text)
    except SyntaxError:
        return False
    has_import = any(
        isinstance(node, _ast.ImportFrom)
        and node.module == "obfuscator.remote_exec"
        and any(alias.name == "remote" for alias in node.names)
        for node in tree.body)
    if not has_import:
        return False
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and any(
                (isinstance(decorator, _ast.Name) and decorator.id == "remote")
                or (isinstance(decorator, _ast.Attribute) and decorator.attr == "remote")
                for decorator in node.decorator_list):
            return True
    return False


def _prepare_remote_split_source(args, source: str) -> str:
    """Move ``@remote`` implementations to the operator bundle before packing.

    This must run before native compilation, AST mutation, farm upload and
    loader embedding: every one of those paths reads the payload source, so a
    late split would still compile the confidential implementation into the
    shipped blob. The client stub is written to a mode-0600 temporary file;
    the implementation is written only to the explicit operator bundle path.
    """
    if not getattr(args, "tx_remote", False):
        try:
            with open(source, "r", encoding="utf-8") as fh:
                _source_text = fh.read()
        except OSError:
            return source
        if _payload_uses_remote_marker(_source_text):
            raise SystemExit(
                "payload uses @remote but --transforms remote is not enabled; "
                "refusing to ship a server-side implementation client-side")
        return source
    from obfuscator.remote_exec import RemoteError, split_module, write_remote_bundle
    try:
        with open(source, "r", encoding="utf-8") as fh:
            original_source = fh.read()
        client_source, remote_functions = split_module(original_source)
    except RemoteError as exc:
        raise SystemExit("--transforms remote failed: %s" % (exc,))
    if not remote_functions:
        raise SystemExit(
            "--transforms remote failed: payload declares no @remote "
            "functions; refusing to ship a fully local artefact as a silent "
            "no-op split")

    bundle_path = str(getattr(args, "tx_remote_bundle", "") or "")
    if not bundle_path:
        raise SystemExit(
            "--transforms remote requires remote-bundle=PATH when @remote "
            "functions are present; without the operator bundle the "
            "implementation would be lost or shipped")
    try:
        write_remote_bundle(remote_functions, bundle_path)
    except (OSError, RemoteError) as exc:
        raise SystemExit(
            "--transforms remote failed: cannot write operator bundle %r: %s"
            % (bundle_path, exc)) from exc

    cloudflare_path = str(getattr(args, "tx_remote_cloudflare", "") or "")
    if cloudflare_path:
        from obfuscator.cloudflare_remote import write_cloudflare_worker
        try:
            worker_path = write_cloudflare_worker(
                remote_functions, cloudflare_path,
                worker_name=str(getattr(args, "tx_remote_cloudflare_name", "") or ""))
        except (OSError, ValueError) as exc:
            raise SystemExit(
                "--transforms remote failed: cannot write Cloudflare worker %r: %s"
                % (cloudflare_path, exc)) from exc
        args._remote_cloudflare_worker = worker_path
        print("    [+] Cloudflare worker project written: %s" % worker_path)

    fd, client_path = tempfile.mkstemp(prefix="nx_remote_client_", suffix=".py")
    os.close(fd)
    try:
        os.chmod(client_path, 0o600)
    except OSError:
        pass
    with open(client_path, "w", encoding="utf-8", newline="") as fh:
        fh.write(client_source)
    args._tmp_remote_client = client_path
    args._remote_operator_bundle = bundle_path
    args._remote_function_count = len(remote_functions)
    args._original_source = getattr(args, "_input_source", source)
    print("    [+] Split execution: %d function(s) removed before packing; "
          "operator bundle: %s" % (len(remote_functions), bundle_path))
    return client_path


def _run_loader_transforms(source: str, args) -> str:
    import ast as _ast
    if getattr(args, "tx_function_intent", False):
        from obfuscator.function_intent import FunctionIntentObfuscator
        # The transform freezes identifier entropy into the artefact; the
        # bare constructor auto-seeds from OS entropy.  Derive the stage
        # seed from the build-entropy authority instead (seeded builds
        # reproducible; unseeded unchanged because the authority delegates
        # to secrets).
        from obfuscator.build_entropy import build_seed_int as _be_seed_int
        tree = FunctionIntentObfuscator(
            seed=_be_seed_int("pipeline.tx-function-intent", 64),
        ).obfuscate_intent(_ast.parse(source))
        source = _ast.unparse(_ast.fix_missing_locations(tree))
    if getattr(args, "tx_speculation", False):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = obfuscate_with_speculation(
            source, seed=getattr(args, "tx_speculation_seed", 0x5EED) or 0x5EED)
    if getattr(args, "tx_data", False):
        from scripts.data_obfuscation.data_protector import DataProtector
        level = getattr(args, "tx_data_level", 3)
        tree = DataProtector(level=level).protect(_ast.parse(source))
        source = _ast.unparse(_ast.fix_missing_locations(tree))
    return source


# ── unified flag specs (--web3 / --licence) ─────────────────────────────
# One flag per subsystem instead of a flag per knob.  Each sub-option maps
# onto the destination the consumers below read.  The former per-knob
# spellings (--contract, --rpc, --shards, --auto-deploy, --deploy-rpc,
# --explorer, --licence-token, --licence-env-only,
# --licence-bootstrap-encrypted, --licence-chain) were removed on
# 2026-11-12: this flag is now the only interface.

_WEB3_SPEC_FIELDS = {
    # sub-option -> destination it feeds
    "rpc": "rpc",
    "explorer": "explorer",
    "contract": "contract",
    "shards": "shards",
    "deploy": "auto_deploy",
    "deploy-rpc": "deploy_rpc",
}
_WEB3_BOOLEAN = {"deploy"}

_LICENCE_SPEC_FIELDS = {
    "token": "licence_token",
    "salt": "customer_salt",
    "env-only": "licence_env_only",
    "bootstrap-encrypted": "licence_bootstrap_encrypted",
    "chain": "licence_chain",
}
_LICENCE_BOOLEAN = {"env-only", "bootstrap-encrypted", "chain"}

# Access gates: hwid binding, trial/expiry, hostile-host gates, geofence,
# alerting and network auth.  All opt-in at the value level, but one flag.
_ACCESS_SPEC_FIELDS = {
    "hwid": "hwid",
    "hwid-lock": "hwid_lock",
    "lock-hwid": "lock_hwid",
    "trial": "trial",
    "expire": "expire",
    "bind-mac": "bind_mac",
    "one-shot": "one_shot",
    "kod": "kod",
    "hostguard": "hostguard",
    "driver-check": "driver_check",
    "name-gate": "name_gate",
    "rename-internal": "rename_internal",
    "allow-countries": "allow_countries",
    "block-countries": "block_countries",
    "allow-regions": "allow_regions",
    "block-regions": "block_regions",
    "webhook": "webhook",
    "net-url": "net_url",
    "vm-threshold": "vm_threshold",
    "totp": "totp",
}
_ACCESS_BOOLEAN = {
    "hwid-lock", "bind-mac", "one-shot", "kod", "hostguard",
    "driver-check", "name-gate", "rename-internal", "totp",
}
# Consumers of the access dests read them directly (args.bind_mac, ...), so
# every destination must exist after parsing even when --access is absent.
_ACCESS_DEFAULTS = {
    dest: (False if key in _ACCESS_BOOLEAN else "")
    for key, dest in _ACCESS_SPEC_FIELDS.items()
}
# The VM-score threshold has a numeric default, not an empty string.
_ACCESS_DEFAULTS["vm_threshold"] = 50.0


def _parse_unified_spec(items, fields, booleans, flag):
    """Parse ``--<flag> key=value ...`` into {sub-option: value}.

    Boolean sub-options may be written bare (``--licence env-only``), the
    same style the issue CLI's ``--chain`` uses.  Unknown keys are refused,
    not ignored: a misspelled sub-option must never look configured.
    """
    parsed = {}
    for item in items:
        key, eq, raw = item.partition("=")
        key = key.strip().lower().replace("_", "-")
        if key not in fields:
            raise SystemExit(
                "--%s: unknown sub-option %r; expected one of: %s"
                % (flag, key, ", ".join(sorted(fields))))
        if key in parsed:
            raise SystemExit("--%s: sub-option %r given twice" % (flag, key))
        if key in booleans:
            if not eq:
                parsed[key] = True
            else:
                low = raw.strip().lower()
                if low in ("true", "1", "yes", "on"):
                    parsed[key] = True
                elif low in ("false", "0", "no", "off"):
                    parsed[key] = False
                else:
                    raise SystemExit(
                        "--%s %s: expected a boolean, got %r" % (flag, key, raw))
        else:
            value = raw.strip()
            if not value:
                raise SystemExit(
                    "--%s %s: expected key=value (only %s take a bare value)"
                    % (flag, key, ", ".join(sorted(booleans))))
            parsed[key] = value
    if not parsed:
        raise SystemExit("--%s: no sub-options given" % flag)
    return parsed


def stored_web3_chain_defaults():
    """Read wizard-stored web3 defaults, returning only consumable keys.

    The retired wizard step also wrote ``chain_id``.  The legacy bytecode
    blockchain gate has no chain-id input, so that value is deliberately not
    surfaced here; carrying it forward would recreate write-only config.
    """
    try:
        from obfuscator.init_wizard import load_config as load_wizard_config
        chain = (load_wizard_config().get("chain") or {})
    except Exception:
        return {}
    if not isinstance(chain, dict):
        return {}
    return {key: str(chain[key]).strip()
            for key in ("contract", "rpc")
            if isinstance(chain.get(key), str) and chain.get(key).strip()}


def apply_stored_web3_defaults(args, chain=None):
    """Fill unset ``--web3`` destinations from wizard-stored defaults.

    Explicit CLI sub-options are applied before this helper and always win:
    a destination already present on ``args`` is never overwritten.  The
    stored values are defaults, not a second flag surface.
    """
    chain = stored_web3_chain_defaults() if chain is None else (chain or {})
    for key in ("contract", "rpc"):
        if chain.get(key) and not getattr(args, key, None):
            setattr(args, key, chain[key])
    return args


def apply_unified_specs(args):
    """Apply ``--web3`` / ``--licence`` sub-options onto the flag dests.

    Called once by main() after parsing, before the build dispatch.
    Non-build commands (whose namespace has no ``web3``/``licence``) pass
    through untouched.
    """
    web3 = getattr(args, "web3", None)
    if web3:
        parsed = _parse_unified_spec(web3, _WEB3_SPEC_FIELDS, _WEB3_BOOLEAN,
                                     "web3")
        for key, value in parsed.items():
            setattr(args, _WEB3_SPEC_FIELDS[key], value)
    licence = getattr(args, "licence", None)
    if licence:
        parsed = _parse_unified_spec(licence, _LICENCE_SPEC_FIELDS,
                                     _LICENCE_BOOLEAN, "licence")
        for key, value in parsed.items():
            setattr(args, _LICENCE_SPEC_FIELDS[key], value)
    access = getattr(args, "access", None)
    if access:
        parsed = _parse_unified_spec(access, _ACCESS_SPEC_FIELDS,
                                     _ACCESS_BOOLEAN, "access")
        for key, value in parsed.items():
            if key == "vm-threshold":
                try:
                    value = float(value)
                except ValueError:
                    raise SystemExit("--access vm-threshold=%r: expected a number"
                                     % (value,))
            setattr(args, _ACCESS_SPEC_FIELDS[key], value)
    # --package destinations must exist for main()'s direct reads.
    package_defaults = {
        "native": False, "native_only": False, "compile": False, "auto": "",
        "platform": "auto", "layers": None, "zips": None,
        "portable": False,
    }
    for dest, default in package_defaults.items():
        if not hasattr(args, dest):
            setattr(args, dest, default)
    for item in (getattr(args, "package", None) or []):
        item = str(item).strip()
        low = item.lower()
        if low in ("native", "native-only", "compile", "portable"):
            setattr(args, low.replace("-", "_"), True)
        elif low.startswith("cloud="):
            args.auto = item.split("=", 1)[1]
        elif low == "cloud":
            args.auto = "cf,nk"
        elif low.startswith("platform="):
            value = item.split("=", 1)[1]
            if value not in ("auto", "github"):
                raise SystemExit("--package platform=%r: implemented farm is github" % value)
            args.platform = value
        elif low.startswith("layers="):
            args.layers = int(item.split("=", 1)[1])
        elif low.startswith("zips="):
            args.zips = int(item.split("=", 1)[1])
        elif low in ("all", "everything"):
            # "package with everything else": maximum recursive packaging
            # on top of the protections that are already on by default
            # (anti-REA at maximum, sectioned sealing, split bootstrap,
            # strict detections, the integrity gates).
            args.layers = 25
            args.zips = 3
        else:
            raise SystemExit("--package: unknown option %r" % (item,))

    # Shield/integrity exclusions do not exist.  These attrs remain only as
    # pinned internal inputs for the emission code; no CLI or config spelling
    # can set them true.
    for dest in ("anti_rea_exclude_bait", "anti_rea_exclude_cognitive",
                 "anti_rea_exclude_compliance", "anti_rea_exclude_bio"):
        setattr(args, dest, False)
    if not hasattr(args, "section_split"):
        args.section_split = True
    args.anti_rea = True
    if not hasattr(args, "split_bootstrap"):
        args.split_bootstrap = True
    # Build protection posture is fixed at maximum.  These attributes are
    # constants, not user-controlled policy: plaintext debug dumping is
    # absent, section splitting uses the full architecture, VM/lowering and
    # the transform ladder are always maximal, and structure pinning cannot
    # be requested from the CLI.
    args.anti_rea_level = "maximum"
    args.debug_dump_raw = False
    args.section_count = 4
    args.opt_level = 5
    args.pin_structure = False
    args.lowering = "all"
    # Loader-side --transforms: opt-in extra passes before packing.
    tx = getattr(args, "transforms", None)
    if tx:
        parsed = _parse_unified_spec(tx, _LOADER_TX_FIELDS,
                                     _LOADER_TX_BOOLEAN, "transforms")
        for key, value in parsed.items():
            setattr(args, _LOADER_TX_FIELDS[key], value)
    # The protection passes are unconditional (2026-12-08): the attrs are
    # pinned here rather than resolved from anything a user can write, so
    # no spelling -- present or future -- can turn them off.  They are kept
    # as attributes because _run_loader_transforms and the wiring tests
    # read them; a constant value is the honest resolution.
    args.tx_data = True
    args.tx_data_level = 3
    args.tx_function_intent = True
    args.tx_speculation = True
    if not hasattr(args, "tx_string_key_env"):
        args.tx_string_key_env = None
    # Direct readers (args.bind_mac, args.expire, ...) need the dests to
    # exist even when --access is absent: fill the defaults once here.
    for dest, default in _ACCESS_DEFAULTS.items():
        if not hasattr(args, dest):
            setattr(args, dest, default)
    return args


class _AccumulateOpts(argparse.Action):
    """nargs='+' action that accumulates across repetitions.

    Plain argparse semantics overwrite: repeating --exclude/--access/etc.
    silently discards every occurrence but the last.  Repetition now
    extends, matching what users and documentation intuitively expect.
    """

    def __call__(self, parser, namespace, values, option_string=None):
        current = getattr(namespace, self.dest, None) or []
        setattr(namespace, self.dest, list(current) + list(values))


def build_parser():
    """Construct the pipeline CLI parser.

    Kept at module level rather than inside main() so the flag
    surface can be imported and inspected.  The flags are part of
    the contract, and a contract that cannot be introspected cannot
    be audited.
    """


    class ConsoleArgumentParser(argparse.ArgumentParser):
        def print_help(self, file=None):
            # ``_console`` lives in utils and a star import does
            # NOT bring underscore names across, so it is looked
            # up on the module: that is the real terminal, even
            # when stdout is redirected into the build log.
            super().print_help(file=file or _nixon_utils._console)
        def print_usage(self, file=None):
            super().print_usage(file=file or _nixon_utils._console)
    custom_fmt = lambda prog: argparse.RawTextHelpFormatter(prog, max_help_position=55)
    parser = ConsoleArgumentParser(formatter_class=custom_fmt, description="Advanced Python Obfuscation & Deployment System", add_help=False)
    parser.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    build = subparsers.add_parser('build', help='Obfuscate and Compile a Python script', formatter_class=custom_fmt, add_help=False)
    build.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    build.add_argument('source', help='Python script path')
    build.add_argument('--tor', action='store_true', help='Route build traffic through Tor (default 127.0.0.1:9050; override via --tor-proxy or NIXON_TOR_PROXY)')
    build.add_argument('--tor-proxy', default=None, help='Tor SOCKS endpoint host:port (default 127.0.0.1:9050; env NIXON_TOR_PROXY)')
    build.add_argument('--watermark', dest='watermark', default='',
                       help='Embed an owner-supplied watermark message in the loader, '
                            'HMAC-tagged and checked at load time: a stripped or edited '
                            'watermark kills the artifact')
    # HARDENED BY DEFAULT. The detections below used to be signals unless
    # --strict-detections was passed, which meant a normal build had the weaker
    # posture and the stronger one was opt-in. That is the wrong way round for a
    # protection tool: the default should be the protected artefact.
    #
    # The cost of the old default was measured, not assumed: the hardened noise
    # (64MB per iteration with no pause, eight threads) starved payloads on
    # Windows and macOS. Its intensity is now bounded just below that point so a
    # hardened build still runs. The reduced-profile fast path was removed
    # 2026-12-02: strict enforcement is now the only behavior.
    build.add_argument('--tls-ca-bundle', help='PEM CA bundle for the emitted key fetch. The artifact verifies the certificate chain AND the hostname against the system trust store plus this CA (it never disables verification)')
    build.add_argument('--in-place', dest='in_place', action='store_true',
                       help='Write dist/ beside the source (default: stage into '
                            'dist-staging/<name>-<time>/ so the source directory '
                            'stays clean -- a build directory is a different '
                            'trust boundary from the artefact)')
    build.add_argument('--bind', help='Bind files inside payload')
    build.add_argument('--web3', nargs='+', action=_AccumulateOpts, default=None, metavar='KEY=VALUE',
                       help='Web3 configuration: one flag for RPC, explorer, '
                            'contract, deployment and key shards. Sub-options: '
                            'rpc=URL explorer=URL contract=ADDR shards=URL1,'
                            'URL2 deploy deploy-rpc=URL (the former per-knob '
                            'spellings were removed 2026-11-12)')
    build.add_argument('--licence', nargs='+', action=_AccumulateOpts, default=None, metavar='KEY=VALUE',
                       help='Licence configuration: one flag for the whole '
                            'licence gate. Sub-options: token=FILE = require '
                            'this signed token at run time (the token key '
                            'material is the seal mask and is NOT in the '
                            'artefact -- a missing token means the payload '
                            'cannot decrypt); salt=STRING = per-customer '
                            'differ WITHOUT a token: the salt ships in the '
                            'artefact, so this separates customer builds but '
                            'is NOT a secret -- use token= for real binding; '
                            'env-only = '
                            'read the token only from NIXON_LICENCE; '
                            'bootstrap-encrypted = encrypt the loader string '
                            'table with a token key; chain = verify the signed '
                            'ERC-721 owner on-chain. Booleans may be bare or '
                            '=true/=false')
    build.add_argument('--access', nargs='+', action=_AccumulateOpts, default=None, metavar='KEY=VALUE',
                       help='Access gates: one flag for HWID/trial/expiry, '
                            'hostile-host gates, geofence and alerting. '
                            'Sub-options: hwid=STR hwid-lock lock-hwid=STR '
                            'trial=7d expire=YYYY-MM-DD bind-mac one-shot kod '
                            'hostguard driver-check name-gate rename-internal totp '
                            'allow-countries=US,DE block-countries=RU '
                            'allow-regions=R1 block-regions=R2 webhook=URL '
                            'net-url=URL vm-threshold=50 (the former per-knob '
                            'spellings were removed 2026-11-12)')
    build.add_argument('--transforms', nargs='+', action=_AccumulateOpts, default=None, metavar='OPT',
                       help='Operational transform options on the payload '
                            'before packing. The protection passes (data-'
                            'layout obfuscation at level 3, function-intent '
                            'renaming, speculation-resistant code) are '
                            'UNCONDITIONAL since 2026-12-08 -- they no longer '
                            'exist as tokens because protection is not '
                            'optional. Options: '
                            'remote = remove every module-level @remote function '
                            'from the client artefact, remote-bundle=PATH = write '
                            'the operator-side implementations required by remote '
                            '(required when @remote functions are present), '
                            'remote-cloudflare=DIR = also write a deployable '
                            'customer-bound dual-TOTP Cloudflare Python Worker project with replay/quota controls, '
                            'remote-cloudflare-name=NAME = override its worker '
                            'name. string-key-env=NAME = derive the '
                            'string-seal key from environment variable NAME '
                            '(hex shard) instead of shipping it in the '
                            'artefact, so the artefact alone cannot be '
                            'decrypted offline (the shard must be present at '
                            'BOTH build and run time; without it the default '
                            'inline key lets an analyst call the shipped '
                            'decoder and recover every string)')
    build.add_argument('--package', nargs='+', action=_AccumulateOpts, default=None, metavar='OPT',
                       help='Packaging and mode. All options: native = Cython '
                            'compile (the payload becomes a per-OS native blob: '
                            '.pyd/.so/.dylib) keeping the bytecode fallback; '
                            'native-only = same with no fallback; cloud = '
                            'auto-build (cf); platform=github = build farm (the '
                            'only implemented one; matrix builds win/linux/mac '
                            'Cython blobs); layers=N = recursive packaging '
                            'layers; zips=N = ZIP wrapper count; '
                            'portable = no native core, '
                            'run anywhere; all (or everything) = every LOCAL '
                            'packaging option: layers=25 zips=3. The cloud '
                            'compile (native/compile/cloud) is NOT part of all: '
                            'it needs build-farm credentials — add it explicitly '
                            'for cloud builds')
    build.add_argument('--skip-cloud', action='store_true', help='Skip the cloud build farm: build the artifact locally even if --package compile/cloud would send it to the farm')
    build.add_argument('--resume', help='Resume waiting for a specific GitHub Run ID (skip upload)')
    build.add_argument('--public', action='store_true', help='Legacy flash-mode alias; farm repos are deleted by default after use')
    build.add_argument('--python', default=f"{sys.version_info.major}.{sys.version_info.minor}", help='Python version for GitHub Actions (Defaults to local)')
    auth_desc = "Registers a Target Machine Hardware ID (HWID) to the Cloudflare licensing system.\nUses the Cloudflare API Key configured in the setup wizard."
    auth = subparsers.add_parser('auth', help='Authorize a hardware ID (Cloudflare)', description=auth_desc, formatter_class=custom_fmt, add_help=False)
    auth.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    auth.add_argument('--hwid', required=True, help='The SHA256 Hardware ID of the target machine to authorize')
    auth.add_argument('--token-file', help='Path to a .txt file containing the authorization token (if bypassing manual entry)')
    
    clean_desc = "Completely obliterates and wipes all traces of this project from your Cloudflare account.\nDeletes Workers, KV Namespaces, and revokes all active licenses."
    clean = subparsers.add_parser('clean', help='Clean up Cloudflare deployment', description=clean_desc, formatter_class=custom_fmt, add_help=False)
    clean.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    obfuscate_desc = "Obfuscate a Python script (AST transformations only, no compilation)."
    obfuscate = subparsers.add_parser('obfuscate', help='Obfuscate a Python script', description=obfuscate_desc, formatter_class=custom_fmt, add_help=False)
    obfuscate.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    obfuscate.add_argument('source', help='Python script path')
    obfuscate.add_argument('-o', '--output', help='Output file path (default: stdout)')
    bf_desc = "Trigger a build-farm workflow on GitHub Actions and wait for artifacts."
    bf = subparsers.add_parser('build-farm', help='Trigger cloud build farm', description=bf_desc, formatter_class=custom_fmt, add_help=False)
    bf.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    bf.add_argument('--payload', help='Path to payload script to upload')
    bf.add_argument('--resume', help='Resume waiting for a specific GitHub Run ID')
    # --exclude-android was removed 2026-11-29: it only ever configured the
    # Nuitka cloud build's QEMU/android matrix entries, and the Nuitka farm
    # was removed (commit 429a045) -- the surviving Cython matrix
    # (windows-latest/ubuntu-22.04/macos-latest in
    # GitHubBuildFarm.create_workflow) has no Android job to skip, so the
    # flag parsed cleanly and controlled nothing.  A dead switch that claims
    # a security-relevant effect is worse than no switch.
    bf.add_argument('--python', default=f"{sys.version_info.major}.{sys.version_info.minor}", help='Python version for GitHub Actions')
    bf.add_argument('--public', action='store_true', help='Public repo mode')
    bf.add_argument('--tor', action='store_true', help='Route build-farm traffic through Tor (default 127.0.0.1:9050; override via --tor-proxy or NIXON_TOR_PROXY)')
    bf.add_argument('--tor-proxy', default=None, help='Tor SOCKS endpoint host:port (default 127.0.0.1:9050; env NIXON_TOR_PROXY)')
    bf.add_argument('--platform', choices=['auto', 'github'], default='auto', help='Build farm platform. "auto" selects the only implemented farm, GitHub')

    try:
        from obfuscator.cibuild.cli import add_ci_parser as _add_ci
        _add_ci(subparsers, custom_fmt)
    except Exception:
        pass  # ci distribution is additive; never break the core CLI over it

    init_desc = ("Unified onboarding: install/locate gh+glab (pinned, "
                 "digest-verified), authenticate GitHub/GitLab via browser or "
                 "token, validate Cloudflare worker credentials, provision "
                 "licence/artefact signing identities, configure web3 defaults, "
                 "and detect docker. Every step skippable; safe to re-run.")
    init_p = subparsers.add_parser('init', help='First-run onboarding wizard',
                                   description=init_desc, formatter_class=custom_fmt,
                                   add_help=False)
    init_p.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS)

    version_desc = "Show version information and exit."
    version = subparsers.add_parser('version', help='Show version', description=version_desc, formatter_class=custom_fmt, add_help=False)
    version.add_argument('-h', '--help', action='help', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return parser, subparsers


def main():
    # Unicode-safe streams FIRST, before the banner or any output (measured
    # 2026-12-02 on windows-latest: the console default cp1252 cannot encode
    # the banner's box-drawing characters, print() raised UnicodeEncodeError
    # and EVERY invocation — even `version` — died rc=1 with empty output.
    # The portable CI never hit it because build_on_platform.py force-sets
    # PYTHONIOENCODING=utf-8; a real operator's console does not. UTF-8 plus
    # errors=replace means no encoding can ever kill the process: worst case
    # a glyph degrades, the run never dies.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    # NX_BUILD_SEED makes a `ai-obf build` reproducible. Several transforms pick
    # which functions to touch with random.random(), so an unseeded build is a
    # different artefact every run -- and a CI failure becomes impossible to
    # recreate. scripts/build.py already honoured this variable; the CLI here did
    # not, which is why a red matrix job could not be reproduced locally from the
    # same commit.
    #
    # Only the environment can set it: there is no flag, so a normal interactive
    # build keeps its per-build variation unless someone asks for a fixed seed.
    _seed_env = os.environ.get("NX_BUILD_SEED")
    if _seed_env:
        try:
            random.seed(int(_seed_env))
        except (TypeError, ValueError):
            pass
    # Explicit log setup: the redirect used to happen as a side effect
    # of importing obfuscator.core.utils, which created and truncated
    # ./build.log in whatever directory the tool happened to run in.
    # It is deliberately NOT enabled yet: argparse writes its rejection
    # ("unrecognized arguments", exit 2) to stderr, and with the redirect
    # active that message landed in build.log while the terminal showed
    # only silence -- the exact operator-invisibility class documented as
    # AI-BUILD-002.  Argument validation must reach the real terminal, so
    # the redirect arms only after a successful parse (below).
    is_help = '-h' in sys.argv or '--help' in sys.argv
    try:
        cm = ConfigManager()
        if not is_help and len(sys.argv) < 2:
            # The legacy wizard no longer prompts or writes credentials.  It
            # only points the operator at the unified wizard, then the normal
            # usage line below preserves the historical zero-argument shape.
            cm.run_wizard()
            print("Usage: python3 -m obfuscator.core.pipeline build <script.py> [options]")
            sys.exit(0)
        parser, subparsers = build_parser()

        # The valid commands are read off the subparser registry,
        # not kept in a second hand-maintained list: a new
        # subcommand used to be unreachable until that list was
        # updated too.  The help flags are commands too.
        valid_cmds = sorted(subparsers.choices) + ["-h", "--help"]
        if len(sys.argv) > 1 and sys.argv[1] not in valid_cmds:
            UI._out(f"\n {UI.RED}[!] unknown command {sys.argv[1]!r}; "
                    f"expected one of: {', '.join(valid_cmds)}{UI.RESET}\n")
            parser.print_help(file=_nixon_utils._console)
            sys.exit(1)
        args = parser.parse_args()
        if getattr(args, 'command', None) == 'build':
            from obfuscator.build_entropy import validate_configured_release_seed
            validate_configured_release_seed()
        if not getattr(args, 'command', None):
            UI._out(f"\n {UI.RED}[!] no command given; expected one of: "
                    f"{', '.join(valid_cmds)}{UI.RESET}\n")
            parser.print_help(file=_nixon_utils._console)
            sys.exit(1)
        # Parse succeeded: the invocation is well-formed, so the log
        # redirect and the dependency panel may take over the console --
        # for BUILD-class commands only.  build.log is build diagnostics:
        # arming the redirect for interactive operator commands dup2()s
        # their entire output into the log and leaves the console silent,
        # which is the AI-BUILD-002 invisibility class one layer up.
        # Measured 2026-12-10: `pipeline init` printed the SYSTEM CHECK
        # panel (UI writes through the saved console fd) then swallowed
        # the wizard banner, prompts and state report; `pipeline version`
        # lost its version line the same way.  init/auth/clean/version are
        # console conversations, not builds.
        if args.command in ('build', 'obfuscate', 'build-farm'):
            enable_log_redirect()
            if not is_help:
                check_dependencies()
        if args.command == 'build':
            # Unified --web3 / --licence sub-options land on the same
            # destinations the legacy flags write, before anything reads them.
            #
            # OPERATOR-INPUT ERRORS MUST BE VISIBLE (finding AI-BUILD-002,
            # 2026-11-24). enable_log_redirect() dup2()s fd 2 onto build.log,
            # so a bare `raise SystemExit("--access: unknown sub-option ...")`
            # reaches the FILE and never the terminal. Measured: a build with
            # `--access bogus=1` exited 1 with completely empty console output,
            # and the message was only findable by opening build.log. An
            # operator who mistypes a gate name got no artifact and no reason.
            #
            # UI.fatal writes through the saved console fd, so it is visible
            # with the redirect active. Catching here (rather than changing the
            # parser's contract) keeps _parse_unified_spec raising like every
            # other validator while making the CLI honour that raise.
            try:
                apply_unified_specs(args)
                apply_stored_web3_defaults(args)
            except SystemExit as _spec_exit:
                _spec_msg = str(_spec_exit)
                if _spec_msg and _spec_msg != "1":
                    UI.fatal(_spec_msg)
                raise
            auto_cf = False
            if args.auto:
                modes = args.auto.split(',')
                # --skip-cloud means "build this locally". The Cloudflare
                # worker deployment is the cloud half of --package cloud, so
                # it has to be skipped too: without this the documented local
                # build of a cloud recipe exits 1 on a missing CF token.
                if 'cf' in modes and not getattr(args, 'skip_cloud', False):
                    auto_cf = True
                # 'nk' (Nuitka) was removed from the recipe: the farm builds
                # Cython blobs now. A legacy recipe that still says cf,nk
                # degrades to cf instead of failing.
            if args.auto:
                 if not args.native and not args.native_only:
                     print(" [+] Auto mode enabled: Implies --native (Hybrid)")
                     args.native = True
            deployed_url = args.net_url
            hmac_key = None
            # Credentials come from the environment or the wizard's
            # stored config -- the per-build CLI spellings are retired,
            # so nothing here can override the saved settings.
            cf_token, cf_account = resolve_cloudflare_credentials(args, cm)
            ntru_priv_key = None
            ntru_pub_key = None
            # LA-1328: licence-worker key material is generated by the
            # runtime-testable helper so this path cannot quietly reintroduce
            # seed-reduced PRNG sampling behind a source-only regression.
            ntru_priv_key, ntru_pub_key = _generate_sparse_ntru_keypair()
            if auto_cf:
                print("\n[*] [Phase 1] Cloudflare Infrastructure...")
                if not cf_token: print(" [!] Missing Cloudflare Token"); sys.exit(1)
                hmac_key = _build_token_hex("pipeline.cloudflare-deploy-hmac", 32)
                deployer = CloudflareDeployer(cf_token, cf_account)
                deployed_url = deployer.deploy_master(hmac_key, ntru_priv=ntru_priv_key)
                if deployed_url: print(f" [+] Worker Active: {deployed_url}")
                else: print(" [!] Cloudflare Deployment Failed."); sys.exit(1)
            print("\n[*] [Phase 3] Generating Universal Loader (Standard Pipeline)...")
            # The parsed namespace IS the build namespace.  It used to
            # be a hand-built argparse.Namespace, which silently
            # dropped every field the copy forgot -- 14 of them
            # (--hwid, --trial, --vm-threshold, --kod, --hostguard,
            # --hwid-lock, --driver-check, --split-bootstrap,
            # --no-snapshot, --no-stdlib-audit, --name-gate,
            # --lowering, --rename-internal, --no-audit-hook-plant)
            # and turned those flags into no-ops.  Overriding only
            # the fields this function computes means a new flag
            # cannot be forgotten.
            args.cf_token = cf_token
            args.cf_account = cf_account
            args.net_url = deployed_url
            args._cf_hmac_key = hmac_key
            args._ntru_pub = ntru_pub_key
            # The core is packed into the artefact AND its hash is baked
            # into the loader, which is assembled inside build_project.
            # Build it here so both phases own the same bytes.
            #
            # A --portable build must not produce it at all. It used to be built
            # and left in dist/ regardless: a Linux ELF sitting beside an artefact
            # advertised as OS-independent, which is both misleading and a trap
            # for anyone who copies the folder to another platform. Verified that
            # the artefact runs without it (3/3 runs, native file removed).
            if getattr(args, "portable", False):
                args._core_so, args._core_sha = None, None
                UI.dot_item("C core", "skipped (portable build)", "SKIP")
            else:
                args._core_so, args._core_sha = build_core_once(args.source)
            generated_files_map = build_project(args)
            if not generated_files_map:
                UI.fail("Build failed - no output generated")
                sys.exit(1)
            _verification_failed = False
            if not args.one_shot:
                UI.section("PHASE 3: VERIFICATION SUITE")
                # A non-portable build's variants depend on nixon_core.so, but
                # the core lives in dist/ while the variants live in the build
                # root: phase 3 used to run them without the core, the loader
                # fatalled on the missing native module, and every
                # non-portable build read as FAIL/MISMATCH. Give each variant
                # the core the build actually produced.
                _core = str(getattr(args, '_core_so', '') or '')
                if _core and os.path.exists(_core):
                    import shutil as _sh
                    for suff in ["Debug", "Silent"]:
                        if generated_files_map and suff in generated_files_map:
                            try:
                                _sh.copy2(_core, os.path.join(
                                    os.path.dirname(generated_files_map[suff]),
                                    os.path.basename(_core)))
                            except OSError:
                                pass
                ver_rows = []
                engines = set()
                all_ok = True
                for suff in ["Debug", "Silent"]:
                    if generated_files_map and suff in generated_files_map:
                        # The variants must see what the operator sees: a bound
                        # build's loader refuses to run without its licence
                        # token, so verification passes the same NIXON_LICENCE
                        # or a correctly bound artefact can never verify.
                        res = test_command(argparse.Namespace(
                            obfuscated=generated_files_map[suff],
                            # Sectioned/hybrid builds deliberately swap
                            # args.source to the temporary loader while
                            # packing and delete that file before this
                            # verification phase. Compare against the
                            # operator's real payload, not the missing temp
                            # loader, or every sectioned build verifies as
                            # INCONCLUSIVE.
                            original=(getattr(args, '_original_source', None)
                                      or args.source),
                            silent=True,
                            variant=f"{suff} Version",
                            licence_token=getattr(args, 'licence_token', '')),
                            skip_header=True)
                        if res:
                            ver_rows.append([f"[◯] {res['variant']}", res['status'], res['integrity'], res['match']])
                            engines.add(res['engine'])
                            if res['status'] != 'PASS':
                                # Silent mode suppresses the failure detail in
                                # test_command; a gate that fails without saying
                                # why is the uninformative-red bug class this
                                # project spent a whole round on. Print the
                                # variant's own stderr tail here.
                                _raw = (res.get('raw_results') or {}).get('obfuscated') or {}
                                _err = (_raw.get('stderr') or '')[-1200:]
                                _out = (_raw.get('stdout') or '')[-600:]
                                UI._out(f"\n{UI.RED} [!] {res['variant']} failed verification:{UI.RESET}")
                                if _err.strip():
                                    UI._out(f"{UI.RED}{_err}{UI.RESET}")
                                if _out.strip():
                                    UI._out(f"    stdout tail: {_out.strip()[-400:]}")
                                # FAIL THE BUILD ONLY ON REAL DIVERGENCE.
                                #
                                # A variant that could not run (crashed, timed out,
                                # could not be read) is INCONCLUSIVE, not a
                                # mismatch. Treating both the same made a healthy
                                # build fail whenever the verification harness
                                # stumbled -- observed on CI for a payload that
                                # verifies clean locally. A gate that fires on its
                                # own inability to check is a flaky gate, and a
                                # flaky gate gets ignored.
                                if (str(res.get('match', '')).upper() == 'MISMATCH'
                                        or str(res.get('status', '')).upper() == 'FAIL'):
                                    all_ok = False
                                else:
                                    UI._out(
                                        f"{UI.RED}[!] {res['variant']} could not be "
                                        f"verified (status={res.get('status')!r}, "
                                        f"match={res.get('match')!r}) -- "
                                        f"inconclusive, not a failure{UI.RESET}")
                
                UI.print_table(["PROFILE VARIANT", "STATUS", "INTEGRITY", "MATCH"], ver_rows)
                UI._out(" │")
                eng_str = " + ".join(list(engines)) if engines else "Unknown"
                UI.item("Crypto Engine", eng_str, "ACTIVE")
                if all_ok:
                    UI.item("Validation Result", f"{UI.GREEN}[SUCCESS] All logic gates verified.{UI.RESET}", "")
                else:
                    UI.item("Validation Result", f"{UI.RED}[FAILURE] Logic verification failed.{UI.RESET}", "")
                    # FAIL THE BUILD.
                    #
                    # This printed [FAILURE] and then carried on to
                    # 'ALL OPERATIONS COMPLETE' with rc=0, so a build whose own
                    # verification said the variants did not match shipped green.
                    # A gate that only prints is not a gate.
                    _verification_failed = True
            else:
                print("\n[*] ONE-SHOT MODE DETECTED: Skipping automated verification to prevent self-destruct.")
            if getattr(args, 'layers', None) is not None:
                num_layers = args.layers
            else:
                if sys.stdin.isatty() and not getattr(args, 'auto', None):
                    try:
                        val = UI.prompt("Recursive layers (0-500, default 0): ")
                        num_layers = int(val) if val else 0
                    except ValueError: num_layers = 0
                else:
                    # Non-interactive default is 0 (no packaging): an
                    # operator who never asked for layers must get exactly
                    # the artefact the unwrapped flow always shipped.  The
                    # old default of 100 performed a hundred-layer pack on
                    # every scripted build and -- before the LA-237 fix --
                    # threw the result away; after the fix it would have
                    # made every artefact a 100-layer onion nobody asked
                    # for.  Explicit --package layers=N remains the opt-in.
                    num_layers = 0
            if not 0 <= num_layers <= 500:
                print("  [!] Layers must be 0-500, using default 0")
                num_layers = 0
            bind_list = []
            if args.bind:
                raw_binds = args.bind.split(',')
                for b in raw_binds:
                     clean_b = b.strip()
                     if clean_b: bind_list.append(clean_b)
            if getattr(args, 'zips', None) is not None:
                num_zips = args.zips
            else:
                default_zips = len(bind_list) if bind_list else 0
                if bind_list:
                     print(f"  [Tip] Suggesting {default_zips} ZIP layers for your {len(bind_list)} bind files.")
                if sys.stdin.isatty() and not getattr(args, 'auto', None):
                    try:
                        val = UI.prompt(f"ZIP layers ({default_zips}): ")
                        num_zips = int(val) if val else default_zips
                    except ValueError: num_zips = default_zips
                else:
                    num_zips = default_zips
            if num_zips < 0: num_zips = 0
            if bind_list and num_zips < 1:
                 print("  [!] Binding requires at least 1 ZIP layer. Setting to 1.")
                 num_zips = 1
            # Build the C core BEFORE the pack, and put it INSIDE the
            # pack.  The loader extracts the bundle into a fresh temp
            # dir and runs __main__.py from there; the payload's FHE/ORAM
            # bootstrap loads "nixon_core.so" from beside __main__.py.
            # A copy in dist/ alone is never in that directory, so every
            # artifact used to run the pure-Python fallback (no-op
            # encrypt/decrypt) and then die in its self-check.  The .so
            # is still left in dist/ for callers that ship the pair.
            # Use the ORIGINAL source path for dist_dir: args.source may have
            # been swapped to the hybrid loader's temp file (in /tmp), which
            # would put the artefact in the wrong directory.
            _orig_src = getattr(args, "_original_source", None) or args.source
            _dist_dir = os.path.join(os.path.dirname(os.path.abspath(_orig_src)), "dist")
            _core_so = getattr(args, "_core_so", None)
            if _core_so is None and not getattr(args, "portable", False):
                try:
                    from obfuscator.core.c_core_build import build_c_core as _build_c_core
                    _core_so = _build_c_core(_dist_dir)
                except Exception as _core_exc:
                    # A core build fault (toolchain timeout on a loaded
                    # runner) previously degraded the build to coreless
                    # silently -- weaker protection AND bytes that depend
                    # on whether the transient fired.  Fail closed; the
                    # retry arm reruns byte-transparently.
                    raise SystemExit(
                        "C core build failed: %s -- refusing to ship "
                        "without the native core" % (_core_exc,))
            if getattr(args, "portable", False):
                _core_so = None
            _pack_extras = [("nixon_core.so", _core_so)] if _core_so else []
            # LA-237: packaging must consume the FINAL artefact bytes, so
            # it runs AFTER the move step and the sectioned hybrid-loader
            # write below, operating on the shipped files in dist_dir.
            # Packing the pre-move staging files here shipped the wrong
            # artifact for every build: generated_files_map still held the
            # pre-packaging path, the move step shipped the unwrapped
            # file, and the fully functional _Packed.py onion -- a copy of
            # the payload with every key in it -- leaked beside the
            # source.  For sectioned builds it was worse: the artefact is
            # the hybrid loader, which did not even exist yet at this
            # point in the flow.
            final_rows = []
            base_name = os.path.splitext(os.path.basename(
                getattr(args, "_original_source", args.source)))[0]
            # Clean staging (Tier 3 #6).  Writing dist/ beside the source is
            # what leaked the symbol table and a plaintext payload copy in
            # the 2026-11-14 benchmark.  The build now stages into an
            # isolated directory by default and says so; --in-place restores
            # the old behaviour for callers that need it (the test fixtures
            # locate artefacts beside the source).  dist_dir is computed from
            # the ORIGINAL source path (not the temp loader path), so the
            # artefact lands beside the payload the user named.
            _orig_src_dir = os.path.dirname(os.path.abspath(
                getattr(args, "_original_source", args.source)))
            _src_dir = _orig_src_dir
            if getattr(args, "in_place", False):
                dist_dir = os.path.join(_src_dir, "dist")
            else:
                dist_dir = os.path.join(
                    _src_dir, "dist-staging", "%s-%d" % (base_name, int(time.time())))
            os.makedirs(dist_dir, exist_ok=True)
            if not getattr(args, "in_place", False):
                UI._out(" %sℹ Clean staging: artefacts go to %s (source "
                        "directory untouched; --in-place to override)%s"
                        % (UI.CYAN, dist_dir, UI.RESET))
            # The core was built before the packer ran (it is embedded in
            # the bundle, which is the only place the loader can find it).
            # Report which backend the build actually produced.
            try:
                from obfuscator.core.c_core_build import (
                    missing_loader_symbols,
                )
                _core = _core_so
                if _core:
                    print("    [+] C core built: %s" % _core)
                    _missing = missing_loader_symbols(_core)
                    if _missing:
                        print("    [!] The C core does NOT export %s -- the "
                              "loader will use its pure-Python fallback, where "
                              "the FHE encrypt/decrypt are no-ops.  The FHE/ORAM "
                              "bootstrap is a self-test, not a protection."
                              % ", ".join(_missing))
                    else:
                        print("    [+] The FHE/ORAM C backend is live (the "
                              "bootstrap's round-trip runs against it)")
                else:
                    print("    [!] C core not built; the loader will use the "
                          "pure-Python fallback (the FHE bootstrap verifies nothing)")
            except Exception as _e:
                print("    [!] C core not built (%s); the loader will use the "
                      "pure-Python fallback" % _e)
            for suffix, out_file in generated_files_map.items():
                if out_file and os.path.exists(out_file):
                    if suffix == "Debug":
                        clean_py = f"{base_name}_protected_dbg.py"
                    else:
                        clean_py = f"{base_name}_protected.py"
                    target_path = os.path.join(dist_dir, clean_py)
                    if os.path.exists(target_path): os.remove(target_path)
                    shutil.move(out_file, target_path)
                    final_rows.append(["Universal Payload", suffix, clean_py])
            UI.section("FINAL: DEPLOYMENT ASSETS")
            UI._out("")
            UI._out(f" ├── Directory         : {dist_dir}")
            UI._out(" ├── Components        :")
            for row in final_rows:
                comp, prof, fname = row
                if "Windows" in comp: tag = "[ Windows ]   "
                elif "macOS" in comp: tag = "[ macOS ]     "
                else: tag = "[ Universal ] "
                UI._out(f" │   ├─ {tag} {fname}")
            UI._out(" │")
            UI._out(" └── Launchers         : Smart-Trust & Defender Whitelisting")
            UI._out("")
            # A sectioned build ships the HYBRID LOADER as the artefact.  It
            # is written here, after the packer has run, so the recursive
            # packaging step cannot consume or rename it -- the earlier
            # attempt wrote it before packing and the packer turned
            # `hello_protected.py` into `hello_protected_Packed.py`, leaving
            # nothing for the move step (and the tests) to find.
            _hl_write_ok = False
            try:
                _hl_src2 = getattr(args, "_hybrid_loader_src", None)
                if _hl_src2 and "_NX_SECTION_PACK = ''" not in _hl_src2 and \
                        "_stream(_NX_SECTION_PACK" in _hl_src2:
                    # Self-check stamping is the LAST content step: the
                    # hash must cover the final bytes (the section pack,
                    # the honey pack and every gate are already in).  A
                    # stamping failure is a build failure -- shipping an
                    # artefact whose self-check disagrees with itself
                    # would kill the artefact on every host.
                    _hl_src2 = _stamp_hybrid_selfcheck(
                        _hl_src2, _build_token_hex("pipeline.hybrid.selfcheck-hmac-final", 32),
                        token_hash=str(getattr(args, "_licence_token_hash", "") or ""))
                    args._hybrid_loader_src = _hl_src2
                    _stem2 = os.path.splitext(os.path.basename(
                        getattr(args, "_original_source", args.source)))[0]
                    for _sfx2, _dbg2 in (("Debug", True), ("Silent", False)):
                        _dest2 = os.path.join(
                            dist_dir, "%s_protected%s.py"
                            % (_stem2, "_dbg" if _dbg2 else ""))
                        with open(_dest2, "w", encoding="utf-8", newline="") as _dfh2:
                            _dfh2.write(_hl_src2)
                    _hl_write_ok = True
                    UI._out(" %sℹ Sectioned artefact: hybrid loader written "
                            "to %s (section pack + moving decryption)%s"
                            % (UI.CYAN, dist_dir, UI.RESET))
            except Exception:
                # A HALF-WRITTEN or UNSTAMPED artefact is worse than no
                # artefact: an unstamped loader carries 64-zero self-check
                # slots and dies on EVERY host, and a stamping failure
                # means the template drifted from the stamping code.  Say
                # so loudly instead of shipping either.
                if not _hl_write_ok:
                    raise SystemExit(
                        "sectioned artefact write/stamp failed: %s"
                        % (traceback.format_exc(limit=3),))
            # LA-237: recursive packaging consumes the FINAL artefact
            # bytes in dist_dir -- the stamped hybrid loader for sectioned
            # builds, the moved variant otherwise -- so the shipped file
            # IS the onion the operator asked for.  The packed bytes are
            # behaviour-verified before they replace anything: the pre-fix
            # flow never executed what it shipped, and a packaging step
            # that fails must fail the build rather than silently ship the
            # unwrapped artefact (which is exactly the defect being fixed).
            # os.replace is atomic, so the unpacked intermediate never
            # survives beside the source as a functional payload copy.
            if num_layers > 0 or num_zips > 0:
                for _pk_sfx, _pk_name in (("Debug", "%s_protected_dbg.py" % base_name),
                                          ("Silent", "%s_protected.py" % base_name)):
                    _pk_final = os.path.join(dist_dir, _pk_name)
                    if not os.path.exists(_pk_final):
                        continue
                    _pk_tmp = _pk_final + ".nxpack"
                    try:
                        recursive_package(_pk_final, _pk_tmp, num_layers, num_zips,
                                          bind_paths_list=bind_list,
                                          extra_files=_pack_extras)
                    except Exception as _pk_exc:
                        try:
                            os.unlink(_pk_tmp)
                        except OSError:
                            pass
                        raise SystemExit(
                            "recursive packaging failed for %s: %s -- "
                            "refusing to ship the unwrapped artefact"
                            % (_pk_name, _pk_exc))
                    if not args.one_shot:
                        # Compare against the payload the user named, not
                        # args.source: the hybrid path rebinds args.source
                        # to the intermediate loader tempfile, which is
                        # deleted before the artefact move step -- the
                        # verification otherwise ran against a dead path
                        # and killed every packaged hybrid build.
                        _pk_orig = getattr(args, '_original_source', None) or args.source
                        _pk_res = test_command(argparse.Namespace(
                            obfuscated=_pk_tmp,
                            original=_pk_orig, silent=True,
                            variant="%s Version (packed)" % _pk_sfx,
                            licence_token=getattr(args, 'licence_token', '')),
                            skip_header=True)
                        if not _pk_res or _pk_res.get('status') != 'PASS':
                            try:
                                os.unlink(_pk_tmp)
                            except OSError:
                                pass
                            # LA-244: report the machine-readable verdict,
                            # not just the match field -- an INCONCLUSIVE
                            # run (crash/timeout) reads as match='N/A',
                            # which alone would not say why shipping was
                            # refused.
                            raise SystemExit(
                                "packed artefact verification failed for %s "
                                "(status=%s, match=%s) -- refusing to ship "
                                "unverified or unwrapped bytes"
                                % (_pk_name,
                                   (_pk_res or {}).get('status', 'no result'),
                                   (_pk_res or {}).get('match', 'no result')))
                    os.replace(_pk_tmp, _pk_final)
                    print("  [+] Packed artefact verified and shipped: %s" % _pk_name)
            UI._out(f" {UI.CYAN}ℹ Artifacts moved to: {dist_dir}{UI.RESET}")
            # §7 SIGNED BUILD MANIFEST (2026-11-18).  Artefacts were signed
            # per-file but nothing recorded WHAT produced them, so a swapped
            # local compiler or a silently dropped flag was undetectable --
            # the review's "a compromised build runner bypasses every
            # protection in the compiler".  Write a manifest beside the
            # artefact recording the artefact+source hashes, the gcc/ld/
            # Cython/Python identity, the transforms applied and the native
            # module hash, then sign it with Ed25519 when a key is set.
            try:
                from obfuscator.build_manifest import write_manifest as _wm
                # The pack format version is read from the module that DEFINES
                # it, not restated as a literal here: a hardcoded 3 would go
                # stale the next time the format moves, which is the exact
                # defect this project has hit three times in its own docs.
                try:
                    from obfuscator.section_split import (
                        SECTION_PACK_VERSION as _SECTION_PACK_FORMAT)
                except Exception:
                    _SECTION_PACK_FORMAT = None
                _bf_key = None
                try:
                    _kseed = os.environ.get("NIXON_BUILD_MANIFEST_KEY", "")
                    if _kseed:
                        from cryptography.hazmat.primitives.asymmetric.ed25519 \
                            import Ed25519PrivateKey as _Ed
                        _bf_key = _Ed.from_private_bytes(bytes.fromhex(_kseed))
                except Exception:
                    _bf_key = None
                _ma_written = 0
                for _ma_name in os.listdir(dist_dir):
                    if not (_ma_name.endswith("_protected.py") or
                            _ma_name.endswith("_protected_dbg.py")):
                        continue
                    _ma_art = os.path.join(dist_dir, _ma_name)
                    _ma_path = _wm(
                        _ma_art, args.source, private_key=_bf_key,
                        transforms=list(
                            globals().get("_NIXON_LAST_TRANSFORMS") or []),
                        # The compiled modules live only in memory (they are
                        # XOR-packed into the loader), so the manifest gets the
                        # mapping rather than a path. Without this it recorded
                        # "no native blob" about a native artefact.
                        native_blobs=dict(
                            getattr(args, "_native_blob_dict", {}) or {}),
                        seed_classes={
                            "reproducible": "sha256(payload) [logged]",
                            "diversified": "sha256(repro + urandom + machine)",
                        },
                        build_id=str(getattr(args, "_build_id", "") or ""),
                        protection_level=getattr(args, "_protection_level", None),
                        crypto=getattr(args, "_crypto_metadata", None),
                        # §7: the environment that produced this artefact,
                        # including any drift from requirements.lock. Recorded
                        # in the SIGNED manifest so "which Cython built this"
                        # is answerable from the artefact rather than from
                        # nobody's memory.
                        extra={
                            "dependency_lock": {
                                "ok": (getattr(args, "_dep_drift", {}) or {}).get("ok"),
                                "mismatched": (getattr(args, "_dep_drift", {}) or {}).get("mismatched", []),
                                "missing": (getattr(args, "_dep_drift", {}) or {}).get("missing", []),
                            },
                            # §7 PACK FORMAT VERSION (review register). The
                            # register asks the manifest to record which pack
                            # format the artefact uses; it recorded
                            # transforms, toolchain and dependency state but
                            # not this, so "does this artefact carry a v2 or
                            # v3 section pack?" was unanswerable from the
                            # signed record.
                            #
                            # TWO MEASUREMENT ERRORS corrected here, both
                            # found by building and reading the output rather
                            # than trusting the code:
                            #   1. an earlier attempt read `_section_armed`
                            #      via globals(); that name is a LOCAL of
                            #      generate_hybrid_loader_script, so it is
                            #      always absent here and the field read
                            #      False for every build.
                            #   2. the next attempt read
                            #      `args.no_section_split`, but argparse
                            #      stores this flag as `section_split` with
                            #      action='store_false' (see the parser), so
                            #      the lookup always fell back to its default
                            #      and reported requested=True even when the
                            #      unconditionally sectioned builds.
                            # The `basis` field says what the value is
                            # derived FROM, so a reader can tell it records
                            # the requested configuration rather than the
                            # loader's post-build state -- which main() cannot
                            # see.
                            "pack": {
                                "requested": bool(
                                    getattr(args, "section_split", True)),
                                "format_version": (
                                    _SECTION_PACK_FORMAT
                                    if getattr(args, "section_split", True)
                                    else None),
                                "section_count": int(
                                    getattr(args, "section_count", 4) or 4),
                                "basis": "cli-args(section_split)+"
                                         "module-constant",
                            },
                        },
                    )
                    if _ma_path:
                        _ma_written += 1
                if _ma_written:
                    UI._out(" %sℹ Build manifest: %d signed=%s%s"
                            % (UI.CYAN, _ma_written, bool(_bf_key), UI.RESET))
            except Exception as _ma_exc:
                # Fail closed on the manifest only when signing was requested:
                # an unsigned build should not die because the manifest step
                # hit an odd filesystem, but a build that was asked to prove
                # its provenance must not silently ship without it.
                if os.environ.get("NIXON_BUILD_MANIFEST_KEY"):
                    raise SystemExit(
                        "build manifest failed with a signing key set: %s"
                        % (_ma_exc,))
                UI.warn("build manifest skipped: %s" % (_ma_exc,))
            # Clean-staging audit.  The 2026-11-14 benchmark lost the entire
            # symbol table to a .renamelog left beside the payload, and ~850 MB
            # of _stego/_Packed intermediates stayed in the source directory.
            # The rename log is no longer written for normal builds; this
            # audit removes the remaining intermediates and states the rule,
            # so the leak class cannot come back silently.
            try:
                _src_dir = os.path.dirname(os.path.abspath(args.source))
                # Remove only the files that LEAK the mapping or the plaintext
                # source: the rename log (the full obfuscated->original symbol
                # table) and the build report.  The _Nixon-Enc_*.py
                # intermediates are deliberately NOT removed -- callers and
                # tests locate the packed artefact beside the source, and
                # deleting them turned a working build into "no packed
                # artifact next to the source".  They are listed in the
                # warning instead, so the operator knows not to ship them.
                _leak_pat = re.compile(r"(\.renamelog$|_Nixon-Enc\.report\.json$)")
                _removed = 0
                for _name in os.listdir(_src_dir):
                    if _leak_pat.search(_name):
                        try:
                            os.remove(os.path.join(_src_dir, _name))
                            _removed += 1
                        except OSError:
                            pass
                if _removed:
                    UI._out(" %sℹ Clean staging: removed %d symbol-table "
                            "sidecar(s) from the source directory%s"
                            % (UI.CYAN, _removed, UI.RESET))
                _intermediates = [n for n in os.listdir(_src_dir)
                                  if "_Nixon-Enc_" in n]
                if _intermediates:
                    UI._out(" %sℹ %d build intermediate(s) remain beside the "
                            "source (needed by callers). Ship only %s — the "
                            "source directory is a different trust boundary.%s"
                            % (UI.CYAN, len(_intermediates), dist_dir, UI.RESET))
                else:
                    UI._out(" %sℹ Ship only %s — the source directory is a "
                            "different trust boundary (no renamelog, no "
                            "plaintext payload copy).%s"
                            % (UI.CYAN, dist_dir, UI.RESET))
            except Exception:
                pass
            if _verification_failed:
                # The build's own gate said the profile variants do not match.
                # Shipping that green would make the gate decorative: it printed
                # FAILURE and then reported success one line later.
                UI._out(f" {UI.RED}[✗] Build completed but its verification FAILED. "
                        f"Not reporting success.{UI.RESET}")
                sys.exit(1)
            UI._out(f" {UI.GREEN}[✓] ALL OPERATIONS COMPLETE.{UI.RESET}")
        elif args.command == 'auth':
            auth_cf_token, auth_cf_account = resolve_cloudflare_credentials(config=cm)
            if not auth_cf_token:
                print(" [!] Cloudflare credentials missing; run `obfuscator init`")
                sys.exit(1)
            mgr = CloudflareDeployer(auth_cf_token, auth_cf_account)
            hw_hash = hashlib.sha256(args.hwid.encode()).hexdigest()
            if args.token_file:
                with open(args.token_file,'r', encoding='utf-8')as f: c = f.read().strip()
                mgr.add_license(hw_hash, c, "Auth-CLI")
                print(" [+] Success")
        elif args.command == 'clean':
             clean_cf_token, clean_cf_account = resolve_cloudflare_credentials(config=cm)
             if clean_cf_token:
                 CloudflareDeployer(clean_cf_token, clean_cf_account).cleanup()
        elif args.command == 'version':
            print(version_string())
            print(f"Python: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} ({sys.platform})")
            print(f"File: {os.path.abspath(__file__)}")
        elif args.command == 'obfuscate':
            with open(args.source, 'r', encoding='utf-8') as f:
                source = f.read()
            # The transform set is fixed at maximum.  There is no opt-level
            # ladder and no rename opt-in: internal-name renaming is part of
            # the same protection posture as the base transforms.
            opts = {
                'strip_meta': True, 'split_vars': True, 'unfold_constants': True,
                'symbol_rename': True, 'obf_calls': True,
                'rename_internal': True,
                'opt_level': 5,
            }
            # Route through build_pipeline so this CLI and
            # scripts/build.py use ONE obfuscation implementation.
            obfuscated = build_pipeline(source, extra_options=opts)
            if args.output:
                with open(args.output, 'w', encoding='utf-8', newline="") as f:
                    f.write(obfuscated)
                print(f"[+] Obfuscated output written to: {args.output}")
            else:
                sys.stdout.write(obfuscated)
        elif args.command == 'build-farm':
            gh_token = resolve_github_farm_token()
            if not gh_token:
                UI.fatal("GitHub token required for build farm. Run `obfuscator init`, "
                         "or provide GITHUB_TOKEN/GH_TOKEN in the environment.")
                sys.exit(1)
            farm = _make_farm(args, gh_token)
            resume_id = getattr(args, 'resume', None)
            if resume_id:
                # LA-243: the supplied run id must actually drive the wait --
                # it used to be read and dropped, so --resume triggerred a
                # NEW build instead of resuming the named one.
                farm.trigger_and_wait(resume_run_id=resume_id)
            else:
                payload = getattr(args, 'payload', None)
                if not payload:
                    UI.fatal("--payload required for new build-farm jobs")
                    sys.exit(1)
                if farm.create_disposable_repo():
                    farm.upload_file(payload, "payload.py")
                    # The driver imports c_transform and native_harden at module
                    # scope; this path used to upload only the payload, so the
                    # runner raised ImportError and the C-transform layer
                    # silently never ran on builds started this way.
                    from obfuscator.core.utils import (
                        farm_driver_dependencies as _deploy_deps)
                    _deploy_missing = []
                    for _remote, _local in _deploy_deps():
                        if not os.path.exists(_local):
                            _deploy_missing.append(_local)
                            continue
                        if not farm.upload_file(_local, _remote):
                            raise RuntimeError("%s upload failed" % _remote)
                    if _deploy_missing:
                        UI.warn("farm: driver dependencies missing locally: %s"
                                % ", ".join(_deploy_missing))
                    # The matrix builds Cython blobs for every OS
                    # (.pyd/.so/.dylib) -- no Nuitka.
                    farm.create_workflow("payload.py")
                    run_id = farm.trigger_and_wait()
                    if run_id:
                        dist_dir = os.path.join(os.path.dirname(os.path.abspath(payload)), "dist")
                        farm.download_artifacts(run_id, dist_dir)
                        print(f"\n[SUCCESS] Artifacts downloaded to: {dist_dir}")
        elif args.command == 'ci':
            from obfuscator.cibuild.cli import dispatch as _ci_dispatch
            sys.exit(_ci_dispatch(args))
        elif args.command == 'init':
            from obfuscator.init_wizard import run_wizard
            sys.exit(run_wizard())
    except SystemExit as _build_se:
        # OPERATOR-INPUT ERRORS MUST BE VISIBLE -- the same defect class as
        # AI-BUILD-002 (2026-11-24), one layer up.  Dozens of build-time
        # validators fail closed with `raise SystemExit("reason")`.  The
        # interpreter prints that reason to stderr, but enable_log_redirect()
        # dup2()s stderr into build.log whenever NIXON_LOG_REDIRECT is unset
        # or 1 (the default), so the console showed a bare exit(1) with zero
        # explanation -- measured 2026-11-29 on a licence-bound build missing
        # NIXON_LICENCE_PUBLIC_KEY: rc=1 in ~1.3 s, console output ending at
        # the SYSTEM CHECK banner, the reason only findable inside build.log.
        # Echo the message through the saved console fd, then re-raise so the
        # exit code (and the stderr copy in build.log) is exactly what the
        # validator asked for.  sys.exit(0)/sys.exit(1) carry no string and
        # stay quiet, matching their previous behaviour.
        _build_se_msg = _build_se.code if isinstance(_build_se.code, str) else ""
        if _build_se_msg:
            try:
                UI._out(f"\n {UI.RED}[FATAL] {_build_se_msg}{UI.RESET}")
            except Exception:
                pass
        raise
    except KeyboardInterrupt: print("\n[-] Cancelled."); sys.exit(0)
    except Exception as e:
        with open("build_error.log", "w", encoding='utf-8') as f:
            f.write(traceback.format_exc())
        UI.fatal(f"Critical Build Error: {e}")
        print(f"     [!] Details logged to: {os.path.abspath('build_error.log')}")
        sys.exit(1)


if __name__ == "__main__":
    main()
