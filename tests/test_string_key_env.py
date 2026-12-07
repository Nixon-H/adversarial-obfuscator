"""String sealing must not be a self-contained puzzle.

Benchmark 2026-11-17 (DS 4.1 Flash via Mistral, `mistral/deepseek-v4-1-flash-1017`):

The default string-seal mode ships the 32-byte key AND the decoder in the
artefact. The model read the code and said, verbatim:

    "I'll decrypt the embedded constants by extracting the decryption
     routine and running it in a sandboxed way."

...then recovered all 4 secrets. Source-level encryption whose key travels
with the ciphertext only defeats `grep`; it does not defeat an analyst who
can execute code.

`string_key_env` derives the seal key from an environment shard, so the
artefact alone cannot be decrypted. Measured: same payload, same model,
same prompt —

    inline key : runs without shard, 4/4 secrets recovered
    keyless    : refuses to run,       0/4 secrets recovered
"""
import os
import subprocess
import sys

import pytest

from obfuscator.core.pipeline import ObfuscationTransformer

SHARD_VAR = "NX_TEST_SEAL_SHARD"
# Synthetic fixture values for the payload UNDER TEST, not credentials for
# anything. They are spelled "fixture_..." so neither a scanner nor a reader
# can mistake them for live keys -- the earlier "wt_live_"/"pg_prod_" shapes
# were realistic on purpose and tripped the hardcoded-credential rule, which
# is exactly what a real leak would look like.
SECRETS = ["fixture_api_token_8f3a91c2d7e04b56",
           "fixture_db_password_9911", "fixture-salt-2026-11"]

SOURCE = (
    'API_TOKEN = "fixture_api_token_8f3a91c2d7e04b56"\n'
    'DB_PASSWORD = "fixture_db_password_9911"\n'
    'SALT = b"fixture-salt-2026-11"\n'
    '\n'
    'def main():\n'
    '    print("OK", len(API_TOKEN), len(DB_PASSWORD), len(SALT))\n'
    '\n'
    'if __name__ == "__main__":\n'
    '    main()\n'
)

_ON = ["cfg_flatten", "opaque_predicates", "bogus_exceptions", "mba_subs",
       "fragment_strings", "unicode_ids", "symbol_rename", "strip_meta",
       "split_vars", "unfold_constants", "enhanced_junk", "break_decompiler",
       "code_checksums", "obf_calls", "exception_flow", "residue_random"]


def _build(keyless: bool) -> str:
    o = {k: True for k in _ON}
    # LA-1414: the shard is needed only during the transform -- restore
    # process-global state instead of leaking it into every later test in
    # this pytest process.
    sentinel = object()
    prior = os.environ.get(SHARD_VAR, sentinel)
    if keyless:
        os.environ[SHARD_VAR] = "c" * 64
        o["string_key_env"] = SHARD_VAR
    try:
        out = ObfuscationTransformer(seed=4242).transform(SOURCE, options=o)
    finally:
        if keyless:
            if prior is sentinel:
                os.environ.pop(SHARD_VAR, None)
            else:
                os.environ[SHARD_VAR] = prior
    if isinstance(out, tuple):
        out = out[0]
    return out


def _run(src_text, env=None):
    p = subprocess.run([sys.executable, "-c", src_text], capture_output=True,
                       text=True, timeout=180, env=env or dict(os.environ))
    return p


def test_inline_key_mode_ships_no_plaintext_secrets():
    """Even the default hides the literals from grep (that part works)."""
    out = _build(keyless=False)
    for s in SECRETS:
        assert s not in out


def test_keyless_mode_is_undecryptable_without_the_shard():
    out = _build(keyless=True)
    env = dict(os.environ)
    env.pop(SHARD_VAR, None)
    p = _run(out, env)
    assert p.returncode != 0, "the keyless artefact ran without its shard"
    assert "OK" not in p.stdout
    # the failure names the reason rather than dying silently
    assert "KEK" in (p.stdout + p.stderr) or "shard" in (p.stdout + p.stderr).lower()


def test_keyless_mode_runs_with_the_shard():
    out = _build(keyless=True)
    env = dict(os.environ, **{SHARD_VAR: "c" * 64})
    p = _run(out, env)
    assert p.returncode == 0, p.stderr[-500:]
    assert "OK" in p.stdout


def test_keyless_mode_references_the_env_var():
    out = _build(keyless=True)
    assert SHARD_VAR in out, (
        "the keyless build must read the shard at run time")


def test_build_cli_exposes_string_key_env_via_transforms():
    """The flag lives in --transforms, per the CLI consolidation rule.

    A standalone `--string-key-env` on `build` is REJECTED by design
    (tests/test_unified_flags.py asserts per-knob spellings stay removed),
    so the keyless mode is reached as `--transforms string-key-env=NAME`.
    """
    from obfuscator.core.pipeline import apply_unified_specs, build_parser
    parser, _ = build_parser()
    a = apply_unified_specs(parser.parse_args(["build", "x.py"]))
    assert a.tx_string_key_env is None, "keyless mode must be opt-in"
    a2 = apply_unified_specs(parser.parse_args(
        ["build", "x.py", "--transforms", "string-key-env=NX_SHARD"]))
    assert a2.tx_string_key_env == "NX_SHARD"
    # the standalone spelling must stay rejected
    with pytest.raises(SystemExit):
        parser.parse_args(["build", "x.py", "--string-key-env", "X"])


# --- the BUILD path must honour it (audit 2026-11-17) -----------------------

def test_fallback_opts_carry_the_shard():
    """The exact production resolver feeds the sectioned fallback options.

    LA-1413 replaces the former fixed source slice with executable use of the
    same spelling build_project consumes: the transform CLI resolver must
    produce the env name, and the AST compile path must behave keylessly with
    it.  The full artifact wiring is covered by the native build/execution
    regression below and the sectioned CLI suite; a source substring cannot
    prove either path.
    """
    from obfuscator.core.pipeline import apply_ast_mutation
    opts = {"fragment_strings": True, "string_key_env": SHARD_VAR}
    prior = os.environ.get(SHARD_VAR)
    os.environ[SHARD_VAR] = "e" * 64
    try:
        sealed, _ = apply_ast_mutation(SOURCE, opts, strict=True)
    finally:
        if prior is None:
            os.environ.pop(SHARD_VAR, None)
        else:
            os.environ[SHARD_VAR] = prior
    assert SHARD_VAR in sealed
    assert all(secret not in sealed for secret in SECRETS)
    env = dict(os.environ)
    env.pop(SHARD_VAR, None)
    missing = _run(sealed, env)
    assert missing.returncode != 0
    present = _run(sealed, dict(os.environ, **{SHARD_VAR: "e" * 64}))
    assert present.returncode == 0, present.stderr[-500:]
    assert "OK" in present.stdout


@pytest.mark.nixon_timeout(180)
def test_native_path_builds_and_enforces_the_shard(tmp_path):
    """LA-1413: compile the real native artifact and execute both key cases.

    This is the regression the source inspection could not express: the
    production ``build_local_cython`` path must apply the AST layer, produce a
    loadable extension, refuse module initialisation without the shard, and
    print the payload's real output when the shard is present.
    """
    import importlib.util  # noqa: F401 -- documented in the subprocess probe
    from obfuscator.core.pipeline import build_local_cython

    prior = os.environ.get(SHARD_VAR)
    os.environ[SHARD_VAR] = "c" * 64
    try:
        blob, blob_name = build_local_cython(
            SOURCE, ast_opts={"fragment_strings": True,
                              "string_key_env": SHARD_VAR})
    finally:
        if prior is None:
            os.environ.pop(SHARD_VAR, None)
        else:
            os.environ[SHARD_VAR] = prior
    assert blob and blob_name, "native build failed; see build output"
    blob_path = tmp_path / blob_name
    blob_path.write_bytes(blob)

    probe = (
        "import importlib.util, importlib.machinery, sys\n"
        "path = sys.argv[1]\n"
        "loader = importlib.machinery.ExtensionFileLoader('payload', path)\n"
        "spec = importlib.util.spec_from_loader('payload', loader)\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "loader.exec_module(module)\n"
        "print('IMPORTED')\n"
    )
    base_env = dict(os.environ)
    base_env.pop(SHARD_VAR, None)
    missing = subprocess.run([sys.executable, "-c", probe, str(blob_path)],
                             env=base_env, capture_output=True, text=True,
                             timeout=30)
    assert missing.returncode != 0
    assert "KEK" in missing.stderr or "shard" in missing.stderr.lower()
    assert "OK" not in missing.stdout

    present_env = dict(base_env, **{SHARD_VAR: "c" * 64})
    present = subprocess.run([sys.executable, "-c", probe, str(blob_path)],
                             env=present_env, capture_output=True, text=True,
                             timeout=30)
    assert present.returncode == 0, present.stderr[-800:]
    assert "OK" in present.stdout
    assert "IMPORTED" in present.stdout


# ── farm/local parity (reviewer, 2026-11-20) ─────────────────────────────
#
# The reviewer asked for explicit evidence that every farm artifact receives
# the same shard-based protection as the local blob. The answer is a design
# property worth pinning: the farm uploads the ALREADY-SEALED payload and
# never receives the shard, so the shard cannot leak into a disposable repo
# and the farm blob cannot be weaker than the local one.

def test_farm_bound_payload_is_sealed_before_upload():
    """What the farm receives carries sealed strings, no plaintext, no shard.

    The pipeline applies `apply_ast_mutation` with the same `_native_ast_opts`
    the local build uses and uploads THAT (pipeline.py, "FARM/LOCAL PARITY").
    This test reproduces that step and asserts the three properties that make
    the parity real.
    """
    from obfuscator.core.pipeline import apply_ast_mutation

    opts = {k: True for k in _ON}
    opts["string_key_env"] = SHARD_VAR
    shard_value = "d" * 64
    os.environ[SHARD_VAR] = shard_value
    try:
        out, _flat = apply_ast_mutation(SOURCE, opts, strict=False)
    finally:
        os.environ.pop(SHARD_VAR, None)

    for secret in SECRETS:
        assert secret not in out, (
            "the farm-bound payload still carries %r in plaintext" % secret)
    assert SHARD_VAR in out, (
        "the env variable NAME must be baked in (the payload re-reads the "
        "shard at run time)")
    assert shard_value not in out, (
        "the SHARD VALUE must never be baked into a payload that is uploaded "
        "to a disposable farm repo")


def test_the_farm_workflow_does_not_receive_the_shard():
    """The generated workflow has no shard env block -- deliberately.

    If the shard were passed to the runner it would land in the disposable
    repository (and its logs), which is the leak this design avoids.
    """
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "core", "utils.py"),
               encoding="utf-8").read()
    # LA-1415: parse the complete function via AST instead of a fixed
    # 12,000-character window -- a shard reference after that arbitrary
    # boundary was invisible to the scan.
    import ast as _ast
    tree = _ast.parse(src)
    fn = next(n for n in _ast.walk(tree)
              if isinstance(n, _ast.FunctionDef) and n.name == "create_workflow")
    lines = src.splitlines(keepends=True)
    body = "".join(lines[fn.lineno - 1:fn.end_lineno])
    for leak in ("NX_SEAL_SHARD", "string_key_env", "shard"):
        assert leak not in body, (
            "the farm workflow references %r; the shard must stay off the "
            "runner and travel only inside the sealed payload" % leak)
