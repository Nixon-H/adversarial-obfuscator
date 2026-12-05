"""
oram.py

Purpose:
ORAM compiler hint generator. Marks variables for Path-ORAM allocation in
the protection pipeline. Produces annotations in Python source and generates
ORAM controller configuration dicts for the runtime.

Architectural Role:
Pre-compilation hinting pass. Annotates specific variables with # oram:
comments that are consumed by the downstream ORAM instrumentation pass.
Also generates configuration for the runtime OramController.

Security Relevance:
ORAM (Oblivious RAM) obscures which memory locations are accessed by
transforming every access into a deterministic path read/write. This
module identifies which variables should be ORAM-protected and produces
the metadata needed by the runtime controller.

Key design decisions:
- Leaf assignment is deterministic from variable name and seed:
  SHA-256(varname || seed) % num_blocks. The seed comes from the build
  secret (or NIXON_ORAM_SEED), never a committed constant, so the
  mapping stays consistent within a build but is not public.
- Variables are annotated with # oram: comments at the source level,
  making the ORAM intent visible to the compilation pipeline.
- The config dict includes a leaf_mapping that maps each variable
  to its initial tree leaf.
"""

import ast
import hashlib
import os

_ORAM_ANNOTATION_PREFIX = "# oram:"


def _leaf_for_variable(varname: str, num_blocks: int, seed: bytes) -> int:
    """
    Deterministically compute a leaf index for a variable.

    Uses SHA-256(varname || seed), truncated to first 8 bytes as
    a little-endian integer, modulo num_blocks.
    """
    h = hashlib.sha256(varname.encode("utf-8") + seed).digest()
    return int.from_bytes(h[:8], "little") % num_blocks


def annotate_oram_variables(source: str, variables: list[str]) -> str:
    """
    Add ``# oram: <varname>`` annotations to Python source.

    Walks the AST to find assignment targets, annotated assignments,
    and function parameters matching the given variable names. Adds
    a trailing comment to the first occurrence line.

    Security note: The annotations are source-level comments and are
    visible to anyone with access to the source. For obfuscated
    distributions, these should be stripped or the ORAM mapping
    should be embedded in the binary.

    Line audit LA-030: the pre-fix implementation appended the comment
    at the physical end of the target's line with no semantic check.
    When that line ends inside an open string literal (multiline string
    values) or a backslash continuation, the inserted text is NOT a
    comment — it becomes string content or breaks the continuation,
    silently corrupting runtime values.  Every candidate annotation is
    now verified by reparsing: comments never appear in the AST, so a
    semantics-preserving annotation is guaranteed to produce an
    identical tree; anything else is reverted.  The transform is
    therefore correct by construction rather than by positional luck.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    original_dump = ast.dump(tree)

    var_set = set(variables)
    lines = source.splitlines(keepends=True)
    modified_lines = set()
    # (line_index, lineno, varname) candidates in source order
    candidates: list[tuple[int, int, str]] = []

    def consider(lineno, varname):
        if lineno is None or lineno in modified_lines:
            return
        idx = lineno - 1
        if idx >= len(lines):
            return
        stripped = lines[idx].rstrip("\r\n")
        if _ORAM_ANNOTATION_PREFIX in stripped or stripped.rstrip().endswith("\\"):
            return
        modified_lines.add(lineno)
        candidates.append((idx, lineno, varname))

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in var_set:
                    consider(target.lineno, target.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in var_set:
                consider(node.target.lineno, node.target.id)
        elif isinstance(node, ast.FunctionDef):
            for arg in node.args.args:
                if arg.arg in var_set:
                    consider(arg.lineno, arg.arg)

    for idx, lineno, varname in candidates:
        original_line = lines[idx]
        stripped = original_line.rstrip("\r\n")
        lines[idx] = stripped + f"  {_ORAM_ANNOTATION_PREFIX} {varname}\n"
        annotated = "".join(lines)
        try:
            if ast.dump(ast.parse(annotated)) != original_dump:
                # the "comment" landed inside a string literal, broke a
                # continuation, or otherwise mutated the program — revert
                lines[idx] = original_line
        except SyntaxError:
            lines[idx] = original_line

    return "".join(lines)



def generate_oram_config(variables: list[str], num_blocks: int,
                         seed: bytes | None = None) -> dict:
    """
    Generate ORAM controller configuration dict.

    Returns a JSON-serializable dict suitable for runtime
    OramController initialization. Includes the leaf mapping
    for each variable.

    The leaf seed must not be a committed constant: with a predictable seed
    the position map is public. Pass ``seed`` from the build secret, set
    ``NIXON_ORAM_SEED`` (hex), or let the default draw OS entropy.
    """
    if seed is None:
        env_seed = os.environ.get("NIXON_ORAM_SEED", "").strip()
        seed = (bytes.fromhex(env_seed) if env_seed else os.urandom(32))
    mapping = {}
    for v in variables:
        leaf = _leaf_for_variable(v, num_blocks, seed)
        mapping[v] = leaf

    return {
        "enabled": True,
        "variables": variables,
        "num_blocks": num_blocks,
        "tree_height": 8,
        "block_size": 64,
        "leaf_mapping": mapping,
    }


def detect_oram_annotations(source: str) -> list[str]:
    """
    Extract variable names annotated with ``# oram:`` from source.

    Line audit LA-030: the pre-fix implementation scanned each line
    textually for the prefix, matching inside string literals, prose
    comments, and arbitrary text — and extracted whatever followed as a
    "variable name" without validation.  Detection now tokenizes the
    source and examines only real COMMENT tokens, and accepts only valid
    Python identifiers.
    """
    import io
    import tokenize

    variables: list[str] = []
    prefix = _ORAM_ANNOTATION_PREFIX
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            text = tok.string
            if prefix not in text:
                continue
            idx = text.index(prefix) + len(prefix)
            varname = text[idx:].strip()
            if varname and varname.isidentifier():
                variables.append(varname)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # unparseable or truncated source: no annotations can be trusted
        return []
    return variables


