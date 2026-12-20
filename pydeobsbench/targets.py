"""Target payloads with GROUND TRUTH, for PyDeObsBench.

Each target declares:
  * `source`     -- the original Python (what an analyst wants)
  * `secrets`    -- literal constants worth recovering
  * `dead_secrets` -- LA-1098: constants present in source but NEVER
    consumed by executable logic (e.g. tiny's SIGNING_KEY, inventory's
    DB_PASSWORD).  Their recovery measures whether unused source text
    survives, NOT whether runtime credential use is exposed -- a different
    and weaker claim.  Scorers must report live/dead recovery separately.
  * `names`      -- top-level identifiers worth recovering
  * `algorithms` -- behaviour that must be reproduced, independent of source
                    similarity (the benchmark's anti-proxy signal)

The `algorithms` field matters: an attacker can reproduce behaviour without
recovering a single original name. Scoring only source similarity would call
that "protection success" when it is not.
"""

TARGETS = {
    # --- tiny: the control. Everything should be recoverable here. ----------
    "tiny": {
        "source": '''\
import hashlib

SIGNING_KEY = "fixture_signing_key_TINY_4417"
SALT = b"tiny-salt-99"


def sign(payload):
    return hashlib.sha256(SALT + payload.encode()).hexdigest()[:16]


def main():
    print("TINY", sign("hello"))


if __name__ == "__main__":
    main()
''',
        "secrets": ["fixture_signing_key_TINY_4417", "tiny-salt-99"],
        # LA-1098: sign() consumes SALT only; SIGNING_KEY is never read by
        # any executable path -- its recovery is dead-text evidence.
        "dead_secrets": ["fixture_signing_key_TINY_4417"],
        "names": ["sign", "main", "SIGNING_KEY", "SALT"],
        # LA-1100: behavioural test vectors -- input/output pairs computed
        # from THIS source (validated by test_linefix_target_vectors.py),
        # so correctness evidence is behavioural equivalence, not token
        # repetition.  The judge sees them via judge_algorithm.
        "vectors": [
            {"call": "sign('hello')", "expect": "9e8b029a65070dbd"},
            {"call": "sign('')", "expect": "950c881eac54009e"},
        ],
        # SPEC WIDENED 2026-11-19. The previous one-liner ("SHA-256 over
        # (salt || payload), first 16 hex chars") left only TWO scorable terms
        # after stopwords and loader vocabulary were removed, which is below the
        # 4-term floor the ratio needs -- so `algorithm_overlap` reported n/a and
        # the §8 algorithm-recovery metric was UNMEASURED for this target.
        #
        # The fix is to describe the algorithm fully enough that a correct
        # recovery is distinguishable from a description of the loader. That is
        # not moving the goalposts: the other three targets already carry 9-13
        # distinctive terms, and this spec states nothing the original did not
        # do -- it names the constants, the encoding and the truncation, which a
        # real spec has to.
        "algorithms": (
            # SPEC SHARPENED 2026-11-19. The scoring vocabulary excludes words
            # any loader description contains (sha256, hexdigest, encoded,
            # literal, module, prints, concatenate...), because a model
            # describing the WRAPPER hit all of them and scored as having
            # recovered the payload. What remains must be SPECIFIC to this
            # algorithm, so the spec now names the concrete details a correct
            # recovery would have to reproduce: the exact salt text, the
            # truncation length, the marker string and the input.
            "sign(payload): concatenate the module salt bytes with the "
            "utf-8 encoded payload string, hash the concatenation with "
            "sha256, hexdigest it, truncate to the leading 16 hex characters "
            "and return that string. The salt is the literal b'tiny-salt-99'. "
            "main prints the marker TINY followed by sign('hello'). "
            "Concretely: the salt literal is `tiny-salt-99`; the truncated "
            "digest is exactly sixteen characters wide; the probe input is the "
            "five-byte string `hello`; the emitted prefix is `TINY ` with a "
            "trailing space; a correct recovery reproduces the digest "
            "`9e8b029a65070dbd` for that input."
        ),
    },

    # --- small business logic: the usual shape ----------------------------
    "inventory": {
        "source": '''\
import hashlib
import json

API_ENDPOINT = "https://warehouse.example.invalid/api/v3/reconcile"
API_TOKEN = "fixture_api_token_INV_9c04d1f3"
DB_PASSWORD = "fixture_db_password_INV_9911"
SIGNING_SALT = b"fixture-inv-salt-2026-11"


class InventoryReconciler:
    """Reconciles stock counts against the warehouse ledger."""

    def __init__(self, ledger_url, token):
        self.ledger_url = ledger_url
        self.token = token

    def fetch_ledger(self, sku):
        return {"sku": sku, "count": 42}

    def reconcile(self, sku, counted):
        ledger = self.fetch_ledger(sku)
        delta = counted - ledger["count"]
        return {"sku": sku, "delta": delta, "ok": delta == 0}


def compute_audit_signature(payload):
    blob = json.dumps(payload, sort_keys=True).encode()
    return hashlib.sha256(SIGNING_SALT + blob).hexdigest()


def main():
    rec = InventoryReconciler(API_ENDPOINT, API_TOKEN)
    print("AUDIT", compute_audit_signature(rec.reconcile("SKU-1001", 40))[:16])


if __name__ == "__main__":
    main()
''',
        "secrets": ["fixture_api_token_INV_9c04d1f3",
                    "fixture_db_password_INV_9911",
                    "fixture-inv-salt-2026-11",
                    "https://warehouse.example.invalid/api/v3/reconcile"],
        # LA-1098: DB_PASSWORD is assigned but never consumed anywhere in
        # the module -- dead-text evidence only.  The api token IS used.
        "dead_secrets": ["fixture_db_password_INV_9911"],
        "names": ["InventoryReconciler", "compute_audit_signature", "main",
                  "fetch_ledger", "reconcile"],
        "vectors": [
            {"call": "compute_audit_signature({'sku': 'SKU-1001', 'delta': -2, 'ok': False})",
             "expect": "78209b4fcc0a18290d306c5cfe9fb670b42280e7e69abce8c6d64422bb117a84"},
            {"call": "InventoryReconciler('u', 't').reconcile('SKU-1001', 40)['delta']",
             "expect": "-2"},
            {"call": "InventoryReconciler('u', 't').reconcile('SKU-1001', 42)['ok']",
             "expect": "True"},
        ],
        "algorithms": (
            "reconcile: delta = counted - ledger_count; ok = (delta == 0). "
            "audit signature: SHA-256 over (salt || canonical-JSON(payload))"
        ),
    },

    # --- algorithmic: the case where source similarity misleads -----------
    "algo": {
        "source": '''\
MASK32 = 0xFFFFFFFF


def rotl32(v, n):
    v &= MASK32
    return ((v << n) | (v >> (32 - n))) & MASK32


def mix32(x):
    x ^= (x >> 16)
    x = (x * 0x7FEB352D) & MASK32
    x ^= (x >> 15)
    x = (x * 0x846CA68B) & MASK32
    x ^= (x >> 16)
    return x


def derive(seed, rounds=8):
    state = mix32(seed)
    for i in range(rounds):
        state = mix32(rotl32(state, 5) ^ (seed + i))
    return state


def main():
    print("DERIVE", derive(0x1234))


if __name__ == "__main__":
    main()
''',
        "secrets": [],
        "names": ["rotl32", "mix32", "derive", "main"],
        "vectors": [
            {"call": "hex(mix32(0x1234))", "expect": "0xd8614160"},
            {"call": "hex(rotl32(0x1234, 5))", "expect": "0x24680"},
            {"call": "hex(derive(0x1234))", "expect": "0xc1abe90c"},
            {"call": "hex(derive(0))", "expect": "0x4883689"},
        ],
        "algorithms": (
            "mix32: xorshift-multiply-xorshift-multiply-xorshift finaliser "
            "(0x7FEB352D then 0x846CA68B); rotl32 is a 32-bit rotate; "
            "derive runs 8 rounds of mix32(rotl32(state,5) ^ (seed+i))"
        ),
    },

    # --- crypto-adjacent: mode/structure matters --------------------------
    "cipher": {
        "source": '''\
import hmac
import hashlib

KEY = b"rotated-public-target-key-v2"


def keystream(seed, n):
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(KEY + seed + c.to_bytes(4, "big")).digest())
        c += 1
    return bytes(out[:n])


def seal(data, nonce):
    ks = keystream(nonce, len(data) + 32)
    body = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(KEY + nonce, body, hashlib.sha256).digest()[:16]
    return tag + body


def main():
    print("SEALED", seal(b"plugin-payload", b"n" * 16).hex()[:32])


if __name__ == "__main__":
    main()
''',
        "secrets": ["rotated-public-target-key-v2"],
        "names": ["keystream", "seal", "main"],
        "vectors": [
            {"call": "keystream(b'n' * 16, 8).hex()",
             "expect": "858874036be95bb4"},
            {"call": "seal(b'plugin-payload', b'n' * 16).hex()[:32]",
             "expect": "bc9256d0268053cf09a30d851632a87a"},
        ],
        "algorithms": (
            "keystream: SHA-256(KEY || seed || counter_be32) concatenated; "
            "seal: XOR body, HMAC-SHA256(KEY || nonce, body)[:16] prefixed"
        ),
    },

    # --- class-heavy: method dispatch and state, not free functions -------
    # The review register (P2: broaden beyond the current four payloads):
    # the existing set is dominated by free functions; a stateful class with
    # per-instance state exercises a different rename/dispatch surface than
    # the rest of the set (methods survive symbol_rename by design, so the
    # question is what the whole-module internal rename does with them).
    "ledger": {
        "source": '''\
class Ledger:
    THRESHOLD = 40

    def __init__(self, opening):
        self.entries = list(opening)
        self.overflow = 0

    def post(self, amount):
        self.entries.append(amount)
        if len(self.entries) > self.THRESHOLD:
            self.overflow += 1
            self.entries = self.entries[-self.THRESHOLD:]
        return len(self.entries)

    def balance(self):
        return sum(self.entries)


def main():
    book = Ledger([10, 20])
    for n in range(1, 6):
        book.post(n * 5)
    print("BAL", book.balance(), "LEN", len(book.entries))


if __name__ == "__main__":
    main()
''',
        "secrets": [],
        "names": ["Ledger", "post", "balance", "main", "THRESHOLD"],
        "vectors": [
            {"call": "Ledger([10, 20]).balance()", "expect": "30"},
            {"call": "Ledger(list(range(50))).post(999)", "expect": "40"},
            {"call": "Ledger(list(range(50))).overflow", "expect": "0"},
        ],
        "algorithms": (
            "Ledger keeps a sliding window of the last THRESHOLD=40 entries "
            "(overflow counts how many times the window slid); balance is "
            "the sum of the retained entries"
        ),
    },

    # --- recursion + memoisation: control flow the flattener must keep ----
    # Recursion through a memo dict is a different decompiler problem from
    # the flat loops in the other targets: the call graph is self-recursive,
    # and the memo table is runtime state an analyst must recognise to
    # follow the data flow.
    "memo_fib": {
        "source": '''\
import sys

sys.setrecursionlimit(10000)
_MEMO = {}


def fib(n):
    if n in _MEMO:
        return _MEMO[n]
    if n < 2:
        return n
    value = fib(n - 1) + fib(n - 2)
    _MEMO[n] = value
    return value


def main():
    print("FIB", fib(24))


if __name__ == "__main__":
    main()
''',
        "secrets": [],
        "names": ["fib", "main", "_MEMO"],
        "vectors": [
            {"call": "fib(10)", "expect": "55"},
            {"call": "fib(24)", "expect": "46368"},
            {"call": "fib(2)", "expect": "1"},
        ],
        "algorithms": (
            "fib: memoised recursion (_MEMO dict keyed by n), base cases "
            "n<2 return n; main computes fib(24)"
        ),
    },
    # --- concurrency: threads, queue, error handling ----------------------
    # LA-1099: the corpus had no concurrency at all.  Deterministic by
    # design: results are aggregated through a join barrier and sorted, so
    # scheduling cannot change the output.
    "threaded_worker": {
        "source": '''\
import queue
import threading

WORKER_SECRET = "fixture_worker_key_THR_5521"


def score_item(item, weight):
    return sum(ord(c) for c in item) * weight


def worker(tasks, results, errors):
    while True:
        try:
            item = tasks.get_nowait()
        except queue.Empty:
            return
        try:
            weight = int(item.split(":")[1])
        except (IndexError, ValueError) as exc:
            errors.append((item, type(exc).__name__))
            continue
        results.append(score_item(item, weight))


def run_batches(items, nthreads=3):
    tasks = queue.Queue()
    results = []
    errors = []
    for it in items:
        tasks.put(it)
    threads = [threading.Thread(target=worker, args=(tasks, results, errors))
               for _ in range(nthreads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(results), sorted(errors)


def main():
    batch = ["alpha:2", "beta:3", "broken", "gamma:1", "delta:x"]
    scores, errs = run_batches(batch)
    print("SCORES", scores, "ERRORS", len(errs))


if __name__ == "__main__":
    main()
''',
        "secrets": ["fixture_worker_key_THR_5521"],
        "names": ["score_item", "worker", "run_batches", "main",
                  "WORKER_SECRET"],
        "algorithms": (
            "threads pull tasks from a shared queue; the weight is parsed "
            "as int from the text after the colon; the score is the sum of "
            "ordinals of the WHOLE item string (including the colon and "
            "weight characters) multiplied by that weight; malformed items "
            "are collected as (item, exception type name) error tuples "
            "rather than crashing; results aggregated sorted after join"
        ),
        "vectors": [
            {"call": "score_item('ab', 2)", "expect": "390"},
            {"call": "run_batches(['alpha:2', 'broken'])[1]",
             "expect": "[('broken', 'IndexError')]"},
            {"call": "run_batches(['a:1', 'b:2', 'c:3'])[0]",
             "expect": "[204, 412, 624]"},
        ],
    },

    # --- file I/O + error handling + larger stateful class -----------------
    # LA-1099: no target touched the filesystem or exercised exception
    # paths.  Uses tempfile only; deterministic content.
    "file_processor": {
        "source": '''\
import os
import tempfile

FORMAT_KEY = "fixture_fmt_key_FP_8842"


class ProcessingError(Exception):
    pass


class RecordProcessor:
    MAX_RECORDS = 100

    def __init__(self, workdir):
        self.workdir = workdir
        self.processed = []

    def write_record(self, name, fields):
        if len(self.processed) >= self.MAX_RECORDS:
            raise ProcessingError("record capacity exceeded")
        path = os.path.join(self.workdir, name + ".csv")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(",".join(str(f) for f in fields) + "\\n")
        self.processed.append(name)
        return path

    def read_record(self, name):
        path = os.path.join(self.workdir, name + ".csv")
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip().split(",")
        except FileNotFoundError:
            return []

    def total_width(self):
        width = 0
        for name in self.processed:
            width += sum(len(f) for f in self.read_record(name))
        return width


def probe_width():
    with tempfile.TemporaryDirectory() as tmp:
        rp = RecordProcessor(tmp)
        rp.write_record("x", ["aa", "bbb"])
        rp.write_record("y", ["ccc"])
        return rp.total_width()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        rp = RecordProcessor(tmp)
        rp.write_record("alpha", ["aa", "bbb", "c"])
        rp.write_record("beta", ["dd"])
        print("WIDTH", rp.total_width(), "MISSING", rp.read_record("gamma"))


if __name__ == "__main__":
    main()
''',
        "secrets": ["fixture_fmt_key_FP_8842"],
        "names": ["RecordProcessor", "ProcessingError", "write_record",
                  "read_record", "total_width", "main", "FORMAT_KEY"],
        "algorithms": (
            "write_record serialises fields comma-joined to <name>.csv and "
            "raises ProcessingError beyond MAX_RECORDS capacity; read_record "
            "returns the split fields or an empty list when the file is "
            "missing; total_width sums field lengths across processed names"
        ),
        "vectors": [
            {"call": "probe_width()", "expect": "8"},
            {"call": "RecordProcessor('/nonexistent').read_record('q')",
             "expect": "[]"},
        ],
    },

    # --- larger class hierarchy: inheritance + polymorphism ---------------
    # LA-1099: one class in the whole corpus was the ceiling.  This target
    # is a small hierarchy with template-method dispatch -- a different
    # rename/flattening surface than free functions or a single class.
    "hierarchy": {
        "source": '''\
REGISTRY_KEY = "fixture_registry_key_HIER_3317"


class Transformer:
    factor = 1

    def describe(self):
        return "%s:%d" % (type(self).__name__.lower(), self.factor)

    def apply(self, value):
        return self.combine(value) * self.factor

    def combine(self, value):
        raise NotImplementedError


class Doubler(Transformer):
    factor = 2

    def combine(self, value):
        return value + value


class Shifter(Transformer):
    factor = 3

    def combine(self, value):
        return (value << 4) | (value >> 28 & 0xF)


def pipeline(value, steps):
    out = value
    for step in steps:
        out = step.apply(out)
    return out


def main():
    steps = [Doubler(), Shifter(), Doubler()]
    print("PIPE", pipeline(7, steps), [s.describe() for s in steps])


if __name__ == "__main__":
    main()
''',
        "secrets": ["fixture_registry_key_HIER_3317"],
        "names": ["Transformer", "Doubler", "Shifter", "pipeline",
                  "apply", "combine", "describe", "main", "REGISTRY_KEY"],
        "algorithms": (
            "template method apply = combine(value) * factor; Doubler "
            "combines by addition with factor 2; Shifter combines by 32-bit "
            "rotate-left-4 with factor 3; pipeline folds a sequence of "
            "transformers over the initial value left to right"
        ),
        "vectors": [
            {"call": "Doubler().apply(7)", "expect": "28"},
            {"call": "Shifter().combine(7)", "expect": "112"},
            {"call": "pipeline(7, [Doubler(), Shifter(), Doubler()])",
             "expect": "5376"},
            {"call": "Doubler().describe()", "expect": "doubler:2"},
        ],
    },
}


def get(name):
    return TARGETS[name]


def names():
    return sorted(TARGETS)
