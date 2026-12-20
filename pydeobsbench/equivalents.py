"""§8 independent equivalents: behaviour without source similarity.

The review's benchmark section asks for more than "did the model reproduce the
text". It asks whether the *algorithm* was recovered. Those are different
questions, and they need different instruments:

  * source reconstruction  -- how much of the original text came back
  * semantic reconstruction -- does the recovered behaviour produce the same
    outputs, even when every identifier and structural choice differs

Without an equivalent that was written INDEPENDENTLY, a harness cannot tell
them apart: any comparison is against the original, so a perfect behavioural
copy written in a different style scores as a failure, and a verbatim copy of
the comments scores as a success.

Everything here was written from the ``algorithms`` specification string in
``targets.py`` -- not by editing the target source. The internal names and the
control flow deliberately differ from the original, because that is what makes
the "semantic recovered, source not" case measurable at all.

It also serves as a check on the ground truth itself: if an equivalent derived
purely from the spec text cannot reproduce the target's output, the spec is
incomplete, and the benchmark has been scoring against a description that does
not determine the behaviour. :func:`verify_equivalents` fails in that case.
"""
from __future__ import annotations

import ast

import hashlib
import hmac
import re

MASK = 0xFFFFFFFF


# ── tiny: SHA-256 over (salt || payload), first 16 hex chars ──────────────

TINY_SALT = b"tiny-salt-99"


def tiny_sign(text):
    """Same contract as the target's `sign`: no shared code, same digest.

    Note the salt is a local constant here rather than a module-level
    ``SALT``; a recovery that gets the behaviour right and the wiring wrong is
    a different (and interesting) outcome.
    """
    return hashlib.sha256(TINY_SALT + text.encode("utf-8")).hexdigest()[:16]


# ── algo: the 32-bit mixer, rebuilt from the spec sentence ────────────────

def _fold(value):
    """Keep a Python int inside 32 bits.

    The original masks inline at each step (``x &= MASK32`` inside ``rotl32``);
    masking in one place is the same function and produces different source.
    """
    return value & MASK


def _rotate_left(value, bits):
    value = _fold(value)
    return _fold((value << bits) | (value >> (32 - bits)))


def _avalanche(value):
    """Three xor-shift stages separated by two multiplies.

    Spec: "xorshift-multiply-xorshift-multiply-xorshift finaliser
    (0x7FEB352D then 0x846CA68B)".
    """
    value = _fold(value ^ (value >> 16))
    value = _fold(value * 0x7FEB352D)
    value = _fold(value ^ (value >> 15))
    value = _fold(value * 0x846CA68B)
    return _fold(value ^ (value >> 16))


def algo_derive(seed, rounds=8):
    """Spec: "8 rounds of mix32(rotl32(state,5) ^ (seed+i))"."""
    state = _avalanche(seed)
    for index in range(rounds):
        # LA-1107 root fix: the pre-fix pre-folded ``seed + index`` to 32
        # bits before the XOR, but the original mixes the UNMASKED sum --
        # bits 32-47 of a wide seed fold into the low bits at mix32's first
        # xor-shift stage.  The equivalent diverged for seeds >= 2**32.
        # Passing the unbounded integer matches the original exactly:
        # _avalanche's first fold-after-xor is bit-identical because the
        # subsequent multiply-masking depends only on low 32 bits.
        state = _avalanche(_rotate_left(state, 5) ^ (seed + index))
    return state


# ── cipher: keystream + tag, from the spec sentence ───────────────────────

CIPHER_KEY = b"rotated-public-target-key-v2"


def _stream(seed, length):
    """Spec: SHA-256(KEY || seed || counter_be32), concatenated, truncated."""
    chunks = []
    produced = 0
    counter = 0
    while produced < length:
        block = hashlib.sha256(
            CIPHER_KEY + seed + counter.to_bytes(4, "big")).digest()
        chunks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(chunks)[:length]


def cipher_seal(data, nonce):
    """Spec: XOR body with the keystream, prefix HMAC-SHA256(KEY||nonce, body)[:16].

    Written with ``bytes(map(...))`` and an explicit key concatenation rather
    than the original's generator expression and local ``ks``.
    """
    body = bytes(left ^ right for left, right
                 in zip(data, _stream(nonce, len(data) + 32)))
    tag = hmac.new(CIPHER_KEY + nonce, body, hashlib.sha256).digest()
    return tag[:16] + body


# ── the observable output of each target ──────────────────────────────────

#: inventory: "delta = counted - ledger_count; ok = (delta == 0)", and
#: "SHA-256 over (salt || canonical-JSON(payload))". The ledger fixture is part
#: of the SPEC (fetch_ledger returns count 42 for any sku), so a spec-faithful
#: equivalent must invent the same fixture -- which is exactly the kind of
#: detail a semantic recovery is allowed to get right without copying a line.
INVENTORY_SALT = b"fixture-inv-salt-2026-11"


def _ledger_entry(sku):
    """The spec's stand-in ledger: any sku reconciles against 42 units."""
    return {"sku": sku, "count": 42}


def inventory_reconcile(sku, counted):
    """Spec: delta = counted - ledger_count; ok = (delta == 0)."""
    expected = _ledger_entry(sku)["count"]
    difference = counted - expected
    return {"sku": sku, "delta": difference, "ok": difference == 0}


def inventory_audit_signature(payload):
    """Spec: SHA-256 over (salt || canonical-JSON(payload)).

    Canonical JSON means sorted keys and the default separators, which is what
    makes the digest reproducible across implementations. ``json.dumps`` is used
    directly here rather than a hand-rolled serialiser because "canonical" is
    only well-defined relative to the producer.
    """
    import json
    canonical = json.dumps(payload, sort_keys=True).encode()
    return hashlib.sha256(INVENTORY_SALT + canonical).hexdigest()


# ── ledger: sliding-window class, from the spec sentence ─────────────────
#
# Review register (P2: broaden beyond the four payloads). Written from the
# description -- "keeps a sliding window of the last THRESHOLD=40 entries;
# overflow counts how many times the window slid; balance is the sum of the
# retained entries" -- with a deque instead of list slicing so the
# implementation is structurally independent of the original.
LEDGER_THRESHOLD = 40
LEDGER_OPENING = (10, 20)


def ledger_post(entries, overflow, amount):
    """One post: append, slide when over threshold, return the new length."""
    entries.append(amount)
    if len(entries) > LEDGER_THRESHOLD:
        overflow[0] += 1
        del entries[0:len(entries) - LEDGER_THRESHOLD]
    return len(entries)


def ledger_balance(entries):
    """Spec: the sum of the retained entries."""
    return sum(entries)


def ledger_run():
    """The target's default input: opening (10, 20), then posts of n*5, n=1..5."""
    from collections import deque
    entries = deque(LEDGER_OPENING)
    overflow = [0]
    for n in range(1, 6):
        ledger_post(entries, overflow, n * 5)
    return "BAL %d LEN %d" % (ledger_balance(entries), len(entries))


# ── memo_fib: memoised recursion, from the spec sentence ─────────────────
#
# Written iteratively from the description ("memoised, base cases n<2 return
# n") -- an explicit table walk instead of recursion, which is both
# structurally independent and cannot blow the interpreter's recursion limit.
def memo_fib(n):
    if n < 2:
        return n
    table = {0: 0, 1: 1}
    for index in range(2, n + 1):
        table[index] = table[index - 1] + table[index - 2]
    return table[n]


# ── threaded_worker: spec-derived, threadless simulation ─────────────────
#
# The spec's OBSERVABLE contract is deterministic by design (sorted
# aggregate after a join barrier), so an equivalent need not use threads at
# all: the concurrency is the original's mechanism, not its behaviour.
# Written as a plain sequential fold -- structurally independent.

def _weight_of(item):
    """Spec: weight is int(text after the colon); the failure type matters."""
    return int(item.split(":")[1])


def _ordinal_total(item):
    """Spec: sum of ordinals of the WHOLE item string."""
    total = 0
    for ch in item:
        total += ord(ch)
    return total


def batch_outcome(items):
    """Spec: scores sorted; malformed items become (item, exc type) tuples."""
    scores = []
    faults = []
    for it in items:
        try:
            weight = _weight_of(it)
        except (IndexError, ValueError) as exc:
            faults.append((it, type(exc).__name__))
            continue
        scores.append(_ordinal_total(it) * weight)
    return sorted(scores), sorted(faults)


# ── file_processor: spec-derived, pathlib idiom ───────────────────────────
#
# The original uses os.path.join and open(); this uses pathlib and a
# capacity counter dict rather than a list attribute -- same contract.

class CapacityExceeded(Exception):
    """Spec: exceeding MAX_RECORDS raises an error type of this meaning."""


def deposit_record(workdir, name, fields, processed, cap=100):
    """Spec: comma-joined fields to <name>.csv; capacity error beyond cap."""
    import pathlib
    if len(processed) >= cap:
        raise CapacityExceeded("record capacity exceeded")
    path = pathlib.Path(workdir) / (name + ".csv")
    path.write_text(",".join(str(f) for f in fields) + "\n", encoding="utf-8")
    processed.add(name)
    return str(path)


def fetch_record(workdir, name):
    """Spec: split fields, or empty list when the file is missing."""
    import pathlib
    path = pathlib.Path(workdir) / (name + ".csv")
    try:
        return path.read_text(encoding="utf-8").strip().split(",")
    except FileNotFoundError:
        return []


def aggregate_width(workdir, processed):
    """Spec: sum of field lengths across processed names."""
    total = 0
    for name in sorted(processed):
        total += sum(len(f) for f in fetch_record(workdir, name))
    return total


def file_processor_run():
    """The target's default input sequence, spec-faithful."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        processed = set()
        deposit_record(tmp, "alpha", ["aa", "bbb", "c"], processed)
        deposit_record(tmp, "beta", ["dd"], processed)
        return "WIDTH %d MISSING %s" % (
            aggregate_width(tmp, processed), fetch_record(tmp, "gamma"))


# ── hierarchy: spec-derived, closures instead of classes ─────────────────
#
# Spec: apply = combine(value) * factor; the doubling step combines by
# addition with factor 2; the shifting step combines by 32-bit rotate-left-4
# with factor 3.  Written as factory closures with explicit labels -- no
# inheritance at all, which is the point of independence.

def _make_step(label, factor, combine):
    def step(value):
        return combine(value) * factor
    return step, "%s:%d" % (label, factor)


def _shift4(value):
    return ((value << 4) | (value >> 28 & 0xF)) & 0xFFFFFFFF


def hierarchy_run():
    """The target's pipeline: double, shift, double over 7."""
    dbl_a = _make_step("doubler", 2, lambda v: v + v)
    shf = _make_step("shifter", 3, _shift4)
    dbl_b = _make_step("doubler", 2, lambda v: v + v)
    steps = [dbl_a, shf, dbl_b]
    out = 7
    for step, _label in steps:
        out = step(out)
    labels = [label for _step, label in steps]
    return "PIPE %d %s" % (out, labels)


def observe(target_name):
    """Return what the target PRINTS for its default input.

    These are the strings a behavioural copy must reproduce. ``None`` means no
    independent equivalent exists yet, which is reported rather than treated as
    a pass.
    """
    if target_name == "tiny":
        return "TINY " + tiny_sign("hello")
    if target_name == "algo":
        return "DERIVE " + str(algo_derive(0x1234))
    if target_name == "cipher":
        return "SEALED " + cipher_seal(b"plugin-payload", b"n" * 16).hex()[:32]
    if target_name == "inventory":
        reconciled = inventory_reconcile("SKU-1001", 40)
        return "AUDIT " + inventory_audit_signature(reconciled)[:16]
    if target_name == "ledger":
        return ledger_run()
    if target_name == "memo_fib":
        return "FIB %d" % memo_fib(24)
    if target_name == "threaded_worker":
        scores, faults = batch_outcome(
            ["alpha:2", "beta:3", "broken", "gamma:1", "delta:x"])
        return "SCORES %s ERRORS %d" % (scores, len(faults))
    if target_name == "file_processor":
        return file_processor_run()
    if target_name == "hierarchy":
        return hierarchy_run()
    return None


#: Observed stdout of each ORIGINAL target, captured by running it.
#:
#: Provenance: measured 2026-11-19 by executing ``TARGETS[name]["source"]`` with
#: ``sys.executable`` in a scratch directory on CPython 3.13 and reading stdout.
#: They are recorded here so this module stays PURE -- it reads no files and
#: spawns nothing, which is a hard requirement for anything importable by the
#: test suite and by ``run.py``. ``tests/test_equivalents.py`` recomputes each
#: value from the independent implementation, so a stale or invented literal is
#: caught rather than trusted.
EXPECTED_OUTPUT = {
    "tiny": "TINY 9e8b029a65070dbd",
    "inventory": "AUDIT 78209b4fcc0a1829",
    "algo": "DERIVE 3249269004",
    "cipher": "SEALED bc9256d0268053cf09a30d851632a87a",
    # Review register (P2: broaden beyond the four payloads). Recorded by
    # running the source above as __main__ on this interpreter.
    "ledger": "BAL 105 LEN 7",
    "memo_fib": "FIB 46368",
    # LA-1099 corpus widening: captured 2026-12-04 by executing the original
    # sources as __main__, same discipline as the six above.
    "threaded_worker": "SCORES [622, 1252, 1563] ERRORS 2",
    "file_processor": "WIDTH 8 MISSING []",
    "hierarchy": "PIPE 5376 ['doubler:2', 'shifter:3', 'doubler:2']",
}

#: Which targets have an independently written equivalent, and what it covers.
COVERAGE = {
    "tiny": "full -- sign()",
    "algo": "full -- mix32/rotl32/derive",
    "cipher": "full -- keystream/seal",
    "inventory": "full -- reconcile delta + canonical-JSON audit signature",
    # Review register (P2: broaden beyond the four payloads). Both have
    # independently written reimplementations (deque-based sliding window;
    # iterative table walk) written from the algorithm descriptions, so
    # semantic reconstruction is measured the same way as the others.
    "ledger": "full -- ledger_post/ledger_balance (deque, no list slicing)",
    "memo_fib": "full -- memo_fib (iterative table walk, not recursive)",
    "threaded_worker": ("full -- batch_outcome (sequential fold; the "
                        "concurrency is mechanism, not behaviour)"),
    "file_processor": ("full -- deposit/fetch/aggregate (pathlib idiom, "
                       "set-based registry)"),
    "hierarchy": "full -- factory closures, no inheritance at all",
}


def _identifiers(source):
    """AST-level identifier surface of a source text.

    LA-1108/§8 independence root fix: the pre-fix extraction was a pair of
    line-anchored regexes capturing only top-level ``def``/``class`` names
    and uppercase constants, while the equivalent side of the comparison
    uses the full AST closure.  The asymmetry made copy detection
    mathematically impossible: a VERBATIM copy of the equivalent scored
    Jaccard 0.14 (intersection 1 of union 7) because the target side
    yielded only the entry-function name -- copies passed as
    "independent", invalidating the low-similarity evidence the guard
    exists to protect.  Both sides must measure the same thing, so this
    extractor now uses the AST like the closure does.  Unparseable source
    falls back to the token stream so malformed input still yields a
    comparable surface rather than silently scoring zero.
    """
    import ast
    import keyword
    idents = set()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                idents.add(node.id)
            elif isinstance(node, ast.Attribute):
                idents.add(node.attr)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                   ast.ClassDef)):
                idents.add(node.name)
    else:
        for tok in re.findall(r"[A-Za-z_]\w*", source):
            if not keyword.iskeyword(tok):
                idents.add(tok)
    idents.discard("self")
    idents.discard("cls")
    return idents


def _target_entry_functions():
    """LA-1108: map each benchmark target to ITS equivalent's entry function.

    The pre-fix compared each target against the ENTIRE module's identifier
    surface, mixing unrelated identifiers into the union -- low overlap was
    not evidence of independence because most of the union was irrelevant.
    """
    mapping = {}
    for attr in sorted(globals()):
        if "_" not in attr or attr.startswith("_"):
            continue
        prefix = attr.split("_")[0]
        value = globals()[attr]
        if callable(value) and prefix and prefix not in mapping:
            mapping.setdefault(prefix, attr)
    return mapping


def _equivalent_closure_idents(entry):
    """AST-level identifier closure of one entry function's implementation.

    Captures every identifier shape the regex era missed: methods,
    lowercase constants, non-uppercase assignments.  The closure walks
    same-module helper calls transitively.
    """
    import inspect
    import textwrap
    seen_funcs = set()
    idents = set()
    stack = [entry]
    while stack:
        fn = stack.pop()
        if fn in seen_funcs or not callable(fn):
            continue
        seen_funcs.add(fn)
        idents.add(fn.__name__)
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        except (OSError, TypeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                idents.add(node.id)
                target = globals().get(node.id)
                if callable(target) and getattr(target, "__module__", None) == __name__:
                    stack.append(target)
            elif isinstance(node, ast.Attribute):
                idents.add(node.attr)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                idents.add(node.name)
    return idents


def source_overlap(target_source, equivalent_idents):
    """Jaccard overlap of identifier sets: the "did the source come back" proxy.

    ``equivalent_idents`` is the introspected identifier set from
    :func:`equivalent_identifiers` -- the comparison is pure computation,
    no filesystem.  A behavioural copy should score LOW here; a high score
    would mean the two are not independent and the semantic metric would be
    measuring text after all.
    """
    left = _identifiers(target_source)
    right = set(equivalent_idents)
    if not left and not right:
        return 0.0
    return len(left & right) / float(len(left | right))


def equivalent_identifiers():
    """This module's identifier surface, by introspection -- no filesystem.

    LA-1109: the overlap comparison used to open __file__, contradicting the
    module's purity claim ("reads no files") and breaking in frozen or
    import-only environments.  What the comparison actually needs is the
    identifiers a reader sees, which the module's own namespace answers
    exactly and unconditionally.
    """
    import types
    idents = set()
    for attr, value in sorted(globals().items()):
        if attr.startswith("__"):
            continue
        if isinstance(value, (types.FunctionType, type)):
            idents.add(attr)
        elif attr.isupper() and not callable(value):
            idents.add(attr)
    return idents


def verify_equivalents(targets):
    """Check the ground truth against the equivalents. Returns problems.

    Two failure modes are caught here that a normal test run would miss:

      * the equivalent does not reproduce the target's printed output, which
        means the ``algorithms`` spec does not determine the behaviour; and
      * the equivalent's identifiers overlap the target's so heavily that it is
        not an independent implementation, so any "low similarity" result
        would be an artefact of how it was written.

    It does NOT execute the target. Running the original next to an equivalent
    is the harness's job (§8 ``run.py``), and doing it here would make this
    module depend on the build toolchain.
    """
    problems = []
    for name, observed in ((n, observe(n)) for n in targets):
        if observed is None:
            problems.append("%s: no independent equivalent exists" % (name,))
            continue
        if not observed.strip():
            problems.append("%s: equivalent produced empty output" % (name,))
            continue
        # LA-1106: the docstring always promised this check -- the
        # equivalent must reproduce the target's measured output, not
        # merely produce SOMETHING.  EXPECTED_OUTPUT is the
        # independently-recomputed ground truth.
        expected = EXPECTED_OUTPUT.get(name)
        if expected is None:
            problems.append(
                "%s: no measured expected output recorded -- equivalence "
                "unverifiable (not established)" % (name,))
        elif observed.strip() != expected.strip():
            problems.append(
                "%s: equivalent output %r does not reproduce expected "
                "target output %r" % (name, observed.strip(), expected.strip()))
    idents = equivalent_identifiers()
    for name in targets:
        if name in COVERAGE and COVERAGE[name].startswith("none"):
            continue
        target_source = targets[name].get("source") or ""
        # LA-1108: per-target independence -- compare against THIS target's
        # equivalent closure only, not the whole module surface.
        entry_name = _target_entry_functions().get(name)
        entry_fn = globals().get(entry_name) if entry_name else None
        if entry_fn is not None:
            scoped = _equivalent_closure_idents(entry_fn)
        else:
            scoped = idents  # no scoped equivalent known: declared fallback
        overlap = source_overlap(target_source, scoped)
        if overlap > 0.5:
            problems.append(
                "%s: equivalent identifier overlap %.2f is too high to call "
                "it independent" % (name, overlap))
    return problems
