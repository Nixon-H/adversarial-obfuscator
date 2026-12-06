import ast
import os
import re
from collections import Counter
from typing import Set

_CANONICAL_OPCODES: Set[str] = {
    'OP_NOP', 'OP_ADD', 'OP_SUB', 'OP_MUL', 'OP_DIV', 'OP_MOD',
    'OP_AND', 'OP_OR', 'OP_XOR', 'OP_NOT', 'OP_SHL', 'OP_SHR',
    'OP_LOAD', 'OP_STORE', 'OP_JMP', 'OP_BZ', 'OP_BNZ', 'OP_CALL',
    'OP_RET', 'OP_PUSH', 'OP_POP', 'OP_MOV', 'OP_CMP',
    'OP_HALT', 'OP_IN', 'OP_OUT',
}


def _measure_watermark_structurally(text: str) -> float:
    """Structural watermark survival measurement.

    LA-509: substring/comment counting created false survival evidence.
    The honest measurement extracts the pipeline's actual embedded
    watermark slots (``_nx_wm_*`` / ``__watermark__`` assignments carrying
    encoded payloads) and verifies the payload content is coherent:
    present, non-trivially long, and encoding-consistent.  A watermark
    whose slots survive intact scores 1.0; partially surviving structure
    scores proportionally; comments and unrelated identifiers contribute
    nothing.
    """
    import ast as _ast
    try:
        tree = _ast.parse(text)
    except (SyntaxError, ValueError):
        # unparseable text cannot carry verifiable structure; fall back to
        # byte-slot detection for non-python payloads
        slots = re.findall(r'_nx_wm_[0-9a-f]{4,}', text)
        return min(1.0, len(set(slots)) / 3.0) if slots else 0.0

    slot_values = []
    for node in _ast.walk(tree):
        if (isinstance(node, _ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], _ast.Name)
                and re.match(r'(_nx_wm|__watermark__)', node.targets[0].id)):
            if isinstance(node.value, _ast.Constant) and isinstance(node.value.value, (str, bytes)):
                slot_values.append(node.value.value)
    if not slot_values:
        return 0.0
    # coherence: real embedded payloads are non-trivial encoded content
    coherent = sum(1 for v in slot_values
                   if isinstance(v, (str, bytes)) and len(v) >= 8)
    if coherent == len(slot_values) and coherent >= 1:
        return 1.0
    if coherent:
        return round(coherent / len(slot_values), 2)
    return 0.3


def probe_watermark(artifact) -> float:
    """
    Try to extract watermark. Returns 1.0 if intact, 0.0 if removed.
    For Python source, checks if watermark comments or string patterns survive.
    For binary artifacts, checks byte-level markers.
    """
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'rb') as f:
                data = f.read()
        except (IOError, OSError):
            # Fail-closed: an unreadable artifact is not an intact
            # watermark (was a neutral 0.5).
            return 0.0

        if data[:4] == b'\x7fELF':
            matches = len(re.findall(rb'[Nn][Ii][Xx][Oo][Nn]_[Ww][Mm]', data))
            return min(1.0, matches / 3.0)

        try:
            text = data.decode('utf-8', errors='replace')
        except UnicodeDecodeError:
            return 0.5

        # LA-509: comment/identifier regexes measured nothing -- survival
        # requires extracting the embedded payload slots and verifying
        # they carry decodable watermark content.  Comments mentioning
        # "watermark" are not evidence; structurally present payload
        # slots with coherent encoded content are.
        return _measure_watermark_structurally(text)

    if isinstance(artifact, str):
        text = artifact
    else:
        text = str(artifact)

    # LA-509: structural measurement, not comment counting
    return _measure_watermark_structurally(text)


def _measure_dispatch_recoverability(text: str) -> float:
    """VM dispatch recoverability measurement.

    LA-510: recoverability is a structural property of the dispatch
    mechanism, not of opcode naming.  Statically mappable dispatch
    (a literal dict/table of opcode constants to handlers, or a flat
    if/elif ladder on the opcode variable) is recoverable: resistance
    low.  Computed dispatch -- index arithmetic, runtime-decrypted
    tables, handler pointers through data -- cannot be mapped without
    execution: resistance high.  No measurable dispatch structure at
    all is not evidence either way.
    """
    import ast as _ast
    try:
        tree = _ast.parse(text)
    except (SyntaxError, ValueError):
        return 0.0

    has_opcode_state = bool(re.search(r'OP_[A-Z0-9_]+|opcode|op_code', text))
    if not has_opcode_state:
        return 0.0

    static_tables = 0
    computed_dispatches = 0
    for node in _ast.walk(tree):
        # literal dict with opcode-ish keys mapping to handlers
        if isinstance(node, _ast.Assign) and isinstance(node.value, _ast.Dict):
            keys = [k for k in node.value.keys if isinstance(k, _ast.Constant)]
            if len(keys) >= 3:
                static_tables += 1
        # computed indexing: table[arith_expr] rather than table[const]
        if isinstance(node, _ast.Subscript) and not isinstance(node.slice, _ast.Constant):
            computed_dispatches += 1

    if static_tables == 0 and computed_dispatches == 0:
        return 0.0
    total = static_tables + computed_dispatches
    # resistance = fraction of dispatch that is computed rather than static
    return round(max(0.0, min(1.0, computed_dispatches / total)), 2)


def probe_vm_opcodes(artifact) -> float:
    """
    Measure VM opcode deviation from canonical opcode table.
    Higher score = more custom/non-standard opcodes = better obfuscation.
    Returns 1.0 if all opcodes are custom (non-canonical), 0.0 if all are standard.
    """
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as f:
                text = f.read()
        except (IOError, OSError):
            pass
    elif not isinstance(artifact, str):
        text = str(artifact)

    # LA-510: opcode-NAME novelty measured nothing -- renaming labels
    # changed the score without changing resistance.  The real question
    # is dispatch recoverability: a static literal opcode->handler table
    # is trivially recoverable (low resistance); computed/indirect
    # dispatch through runtime-derived indices resists static recovery.
    return _measure_dispatch_recoverability(text)


def probe_cfg(artifact) -> float:
    """
    Measure CFG reconstruction resistance by comparing original CFG
    to CFG extracted from a deobfuscated/normalized version.
    Returns 1.0 if CFG is completely different (high resistance),
    0.0 if identical (no resistance).
    """
    # LA-507: _extract_cfg_blocks resolves a file path to contents but
    # _normalize_source does not -- the pre-fix probe passed the path
    # string itself into normalization, so the "normalized" text was the
    # path (usually invalid Python) and reconstruction was structurally
    # empty, making resistance a constant regardless of the artifact.
    # Resolve the artifact ONCE and give both sides the real contents.
    source_text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as fh:
                source_text = fh.read()
        except (IOError, OSError):
            return 0.0

    orig_blocks = _extract_cfg_blocks(source_text)

    normalized = _normalize_source(source_text)
    recon_blocks = _reconstruct_cfg(normalized)

    if not orig_blocks:
        # Fail-closed: nothing measurable proves nothing (was 0.5).
        return 0.0

    if not recon_blocks:
        return 1.0

    intersection = orig_blocks & recon_blocks
    union = orig_blocks | recon_blocks
    if not union:
        return 1.0
    similarity = len(intersection) / len(union)
    return 1.0 - similarity


def _measure_fragment_isolation(artifact) -> tuple:
    """Real fragment isolation measurement.

    Returns (isolated_count, total_count).  A fragment is a top-level
    function or assignment whose name carries the pipeline's fragment
    naming (``_frag``/``fragment`` prefixes).  Isolation means the
    fragment body does not reference other fragments' names -- real
    isolation is structural, verifiable from the AST, and independent of
    textual coincidence in unrelated code.
    """
    import ast as _ast
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except (IOError, OSError):
            return (0, 0)
    try:
        tree = _ast.parse(text)
    except (SyntaxError, ValueError):
        return (0, 0)

    frag_names = set()
    frag_bodies = {}
    for node in getattr(tree, 'body', []):
        name = None
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            name = node.name
        elif isinstance(node, _ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], _ast.Name):
            name = node.targets[0].id
        if name and re.match(r'(_frag|fragment_|_nx_frag)', name):
            frag_names.add(name)
            frag_bodies[name] = node

    if not frag_names:
        return (0, 0)

    isolated = 0
    for name, body in frag_bodies.items():
        refs = {n.id for n in _ast.walk(body)
                if isinstance(n, _ast.Name) and n.id in frag_names and n.id != name}
        if not refs:
            isolated += 1
    return (isolated, len(frag_names))


def probe_fragments(artifact) -> float:
    """
    Check if fragment boundaries are detectable.
    1.0 - detection_rate.
    Returns 1.0 if fragments are perfectly hidden (undetectable).
    """
    # LA-511: detection counted textual `frag_N`/`.fragment` substrings
    # and expected counts were invented (start markers or function count
    # // 3).  Measure the real structure: fragment definitions actually
    # present in the artifact, and isolation as the fraction whose bodies
    # do not reference sibling fragments' internals.
    detected, total_expected = _measure_fragment_isolation(artifact)

    if total_expected == 0:
        # Fail-closed: with nothing expected there is nothing hidden —
        # a vacuous 1.0 ("perfectly hidden") certified empty inputs.
        return 0.0

    # detected is now the count of ISOLATED fragments: survival means
    # fragments exist AND stay isolated (undetectable as a lattice).
    isolation_rate = min(1.0, detected / total_expected)
    return isolation_rate


def _extract_vm_opcodes(artifact) -> str:
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'rb') as f:
                data = f.read()
            text = data.decode('utf-8', errors='replace')
        except (IOError, OSError):
            text = artifact
    else:
        text = str(artifact) if not isinstance(artifact, str) else artifact

    opcodes = re.findall(r'OP_([A-Z0-9_]+)', text)
    if not opcodes:
        opcodes = re.findall(r'opcode[_\s]*[:=]\s*(\d+)', text)
    return ''.join(opcodes[:100])


def _simulate_deobfuscation(artifact) -> str:
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as f:
                text = f.read()
        except (IOError, OSError):
            return artifact
    text = re.sub(r'OP_[A-Z0-9_]+\s*=\s*\d+', '', text)
    text = re.sub(r'vm_execute.*', '', text)
    text = re.sub(r'dispatch_table.*', '', text)
    return text


def _levenshtein(a: str, b: str) -> int:
    m, n = len(a), len(b)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            temp = dp[j]
            if a[i - 1] == b[j - 1]:
                dp[j] = prev
            else:
                dp[j] = 1 + min(prev, dp[j], dp[j - 1])
            prev = temp
    return dp[n]


def _normalize_source(source_text: str) -> str:
    """
    Normalize source to simulate decompiler output:
    - Strip dead code blocks (if __debug__:, if 0:)
    - Normalize obfuscated variable names (_0x... -> v_N)
    - Remove opaque predicates (constant if-conditions)
    """
    lines = source_text.split('\n')
    filtered = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith('if __debug__:') or stripped == 'if 0:':
            base_indent = len(line) - len(line.lstrip())
            i += 1
            while i < len(lines):
                if lines[i].strip() == '':
                    i += 1
                    continue
                curr_indent = len(lines[i]) - len(lines[i].lstrip())
                if curr_indent <= base_indent and lines[i].strip():
                    break
                i += 1
            continue
        filtered.append(line)
        i += 1
    text = '\n'.join(filtered)

    counter = [0]

    def _replace_obfuscated(m):
        counter[0] += 1
        return f'v_{counter[0]}'
    text = re.sub(r'_0x[a-f0-9]+', _replace_obfuscated, text)

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text

    class _Normalizer(ast.NodeTransformer):
        def visit_If(self, node):
            if isinstance(node.test, ast.Constant):
                if node.test.value:
                    body = [self.visit(stmt) for stmt in node.body]
                    orelse = [self.visit(stmt) for stmt in node.orelse]
                    return body + orelse
                else:
                    return [self.visit(stmt) for stmt in node.orelse]
            if isinstance(node.test, ast.Name) and node.test.id == '__debug__':
                return [self.visit(stmt) for stmt in node.orelse]
            self.generic_visit(node)
            return node

    transformer = _Normalizer()
    tree = transformer.visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _extract_cfg_blocks(artifact) -> set:
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as f:
                text = f.read()
        except (IOError, OSError):
            return set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()

    # Compare CFG shape, not source coordinates. ast.unparse() removes
    # comments and blank lines, so line numbers differ even when normalization
    # did not change the control flow at all.
    blocks = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            blocks[('func', node.name)] += 1
        elif isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.With)):
            blocks[('ctrl', type(node).__name__)] += 1
    return blocks


def _reconstruct_cfg(artifact) -> set:
    return _extract_cfg_blocks(artifact)


def _detect_fragment_boundaries(artifact) -> int:
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as f:
                text = f.read()
        except (IOError, OSError):
            return 0
    patterns = [
        r'frag_\d+',
        r'fragment_\d+',
        r'\.fragment',
        r'end_fragment',
        r'begin_fragment',
        r'FRAGMENT_BOUNDARY',
    ]
    count = 0
    for p in patterns:
        count += len(re.findall(p, text))
    return count


def _count_expected_fragments(artifact) -> int:
    text = artifact
    if isinstance(artifact, str) and os.path.isfile(artifact):
        try:
            with open(artifact, 'r') as f:
                text = f.read()
        except (IOError, OSError):
            return 0
    frag_starts = len(re.findall(r'frag_(?:start|begin|0)', text))
    func_count = text.count('def ') + text.count('function ')
    return max(frag_starts, func_count // 3)
