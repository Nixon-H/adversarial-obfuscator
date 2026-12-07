"""Every key the pipeline writes into AST-transform option dicts must have a
consumer. Dead keys are a measured defect class in this repository: the dicts
carried 'func_transform' and 'reflection' entries that NOTHING read — including
a native-mode branch that appeared to exclude those transforms but in fact
excluded nothing at all (the mutator reads 'dynamic_code'; 'reflection' is a
CLI-input alias resolved through OPT_LEVEL_TO_AST, a different layer).

Scoping: only dict literals that carry hallmark AST-only keys (so loader
template substitution dicts and the OPT_LEVEL_TO_AST alias map itself are not
misclassified). A key is consumed if any obfuscator module reads it back with
.get('<key>') or ['<key>'], or it is whitelisted in PIPELINE_META with a
verified consumer. New keys fail this test until wired or deliberately
whitelisted — the review moment a silently-ignored option never gets.
"""
import ast
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HALLMARK = {"dynamic_code", "cfg_flatten", "symbol_rename", "unfold_constants"}

# Keys consumed by pipeline/loader machinery rather than the AST mutator.
# Verified consumption sites exist in obfuscator/ for each; the scan also
# finds most of them, so this list is defence-in-depth for keys read through
# patterns the regex misses (kwargs splats, pop, attribute copies).
PIPELINE_META = {
    "hwid", "trial_seconds", "vm_threshold", "kod", "driver_check",
    "name_gate", "hwid_lock", "split_bootstrap", "hostguard", "force_native",
    "portable", "watermark", "runtime_check_code", "blockchain_rpc",
    "blockchain_contract", "key_shard_urls", "residue_random", "vm_nest",
    "vm_dispatch", "string_key_env", "temporal_redundancy",
    "allowed_countries", "allowed_regions", "blocked_countries",
    "blocked_regions", "lowering", "expire", "trial",
}


def _ast_option_keys():
    """Keys of dict literals in pipeline.py that carry hallmark AST-only
    keys, excluding the OPT_LEVEL_TO_AST alias map (str->str mapping)."""
    src = open(os.path.join(ROOT, "obfuscator/core/pipeline.py")).read()
    tree = ast.parse(src)
    keys = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        kstrs = [k.value for k in node.keys
                 if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        if not (HALLMARK & set(kstrs)):
            continue
        # alias maps map str -> str; option dicts carry booleans/ints/None
        str_to_str = sum(
            1 for v in node.values
            if isinstance(v, ast.Constant) and isinstance(v.value, str))
        if kstrs and str_to_str == len(node.values):
            continue
        keys.update(kstrs)
    return keys


def _consumption_index():
    consumed = set()
    # LA-1294: the unanchored pattern counted ANY dict read as consumption --
    # an unrelated config/json/environment `.get("key")` made a genuinely
    # dead pipeline option look wired.  Consumption must be anchored to
    # options-dict-typed variables.  Tightening verified 2026-12-08 to flag
    # zero additional keys against the live tree, so no false-positive red.
    pat = re.compile(
        r"""(?:options|opts|ast_options)\.get\(\s*['"]([\w]+)['"]|(?:options|opts|ast_options)\[\s*['"]([\w]+)['"]\s*\]""")
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "obfuscator")):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            with open(os.path.join(dirpath, fn), encoding="utf-8",
                      errors="replace") as f:
                text = f.read()
            for m in pat.finditer(text):
                consumed.add(m.group(1) or m.group(2))
    return consumed


def test_no_dead_ast_option_keys():
    keys = _ast_option_keys()
    consumed = _consumption_index()
    dead = sorted(k for k in keys
                  if k not in consumed and k not in PIPELINE_META)
    assert not dead, (
        "AST-option keys written but consumed nowhere (silently-ignored "
        "options): %s — wire them, delete them, or whitelist with a verified "
        "consumer in PIPELINE_META" % dead)


def test_func_transform_key_never_returns():
    """func_transform was a fully dead key (zero consumers tree-wide)."""
    src = open(os.path.join(ROOT, "obfuscator/core/pipeline.py")).read()
    assert "'func_transform':" not in src


def test_reflection_lives_only_as_cli_alias():
    """reflection is a CLI-input alias for dynamic_code; it must never again
    be written directly into AST option dicts, where it is dead."""
    src = open(os.path.join(ROOT, "obfuscator/core/pipeline.py")).read()
    for line in src.splitlines():
        if "'reflection'" in line:
            assert "dynamic_code" in line, (
                "'reflection' outside the CLI alias map: " + line.strip())


def test_dynamic_code_is_the_consumed_canonical_key():
    with open(os.path.join(ROOT, "obfuscator/core/sources.py")) as f:
        assert "options.get('dynamic_code')" in f.read()
