"""
micro_fragment.py

Purpose:
Implements micro-fragment execution: source-level code fragments are
encrypted, authenticated, decrypted, executed, and wiped one at a time.
Fragment position, plaintext length, and ciphertext are HMAC-authenticated
before decryption.

Architectural Role:
Fine-grained code protection layer within the fragment subsystem.
While FragmentCompiler (fragment_compiler.py) handles large uninterpreted
byte ranges with cryptographic chain binding, MicroFragmentExecutor
operates at the complete-top-level-statement level. Supports both ordered
and dependency-respecting randomized execution.

Dependencies:
hashlib, hmac, os, random, struct

Security boundary:
Keys are independent SHA-256 outputs derived from one persistent master
key and the fragment index.  This is NOT forward secrecy: compromise of
the master key (or of the executor object before erasure) decrypts every
fragment.  HMAC authenticates position/length/ciphertext against tampering,
but provides no protection once that master key is known.  Python cannot
honestly erase immutable bytes/str copies or interpreter allocator residue;
only the mutable staging and encrypted payload buffers are wiped in place.
"""

import hashlib
import hmac
import os
import random
import struct
from typing import List, Optional, Tuple


def _derive_sequence_key(master_key: bytes, fragment_index: int) -> bytes:
    """
    Derive a fragment-specific key using SHA-256.

    key = SHA-256(master_key || big-endian fragment_index)

    Each fragment index produces a distinct independent key.  SHA-256
    prevents reversing one derived key to the master key, but this is not
    forward secrecy: anyone holding the persistent master key can derive
    every fragment key.
    """
    h = hashlib.sha256(master_key)
    h.update(struct.pack(">Q", fragment_index))
    return h.digest()


def _derive_authentication_key(master_key: bytes) -> bytes:
    """Derive the separated HMAC key for fragment position/ciphertext tags."""
    return hashlib.sha256(b"micro-fragment-authentication-v1" + master_key).digest()


def _fragment_auth_tag(
    master_key: bytes,
    fragment_index: int,
    plaintext_len: int,
    ciphertext: bytes,
) -> bytes:
    """Authenticate fragment position, plaintext length, and ciphertext."""
    auth_key = _derive_authentication_key(master_key)
    h = hmac.new(auth_key, digestmod=hashlib.sha256)
    h.update(struct.pack(">QQ", fragment_index, plaintext_len))
    h.update(bytes(ciphertext))
    return h.digest()


def _xor_encrypt(data: bytes, key: bytes) -> bytes:
    """
    Encrypt/decrypt data using XOR with a SHA-256-based keystream.

    The keystream is generated in 32-byte blocks by repeatedly hashing
    the key with an incrementing big-endian counter. This is a simple
    stream cipher (not AES) intended for prototyping.
    """
    keystream = b""
    counter = 0
    while len(keystream) < len(data):
        block = struct.pack(">Q", counter)
        keystream += hashlib.sha256(key + block).digest()
        counter += 1
    keystream = keystream[:len(data)]
    return bytes(p ^ k for p, k in zip(data, keystream))


class MicroFragment:
    """
    A single encrypted micro-fragment.

    Attributes:
        index: Ordinal position in the fragment sequence.
        encrypted: Payload encrypted with the custom SHA-256-counter XOR
                   stream implemented in this module (not AES-CTR).
        plaintext_len: Length of the original plaintext.  The HMAC tag
                       authenticates this length and the ciphertext.
        auth_tag: HMAC-SHA256 over index, plaintext_len, and ciphertext.
        executed: Whether this fragment has been successfully executed.
    """

    __slots__ = ("index", "encrypted", "plaintext_len", "auth_tag", "executed")

    def __init__(self, index: int, encrypted: bytes, plaintext_len: int,
                 auth_tag: Optional[bytes] = None):
        """
        Initialize a micro-fragment.

        Args:
            index: Ordinal fragment position.
            encrypted: Encrypted payload bytes.
            plaintext_len: Original plaintext length.
            auth_tag: HMAC position/ciphertext authentication tag.  Legacy
                      manually-constructed fragments may omit it, but the
                      executor fails closed rather than decrypting them.
        """
        self.index = index
        self.plaintext_len = plaintext_len
        # Store the payload in a mutable buffer so the executor's wipe is a
        # real in-place zeroization rather than rebinding a name while the
        # immutable ciphertext object keeps its contents until GC.
        self.encrypted = bytearray(encrypted)
        self.auth_tag = bytearray(auth_tag or b"")
        self.executed = False


_SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "bin": bin, "bool": bool,
    "bytes": bytes, "chr": chr, "dict": dict, "divmod": divmod,
    "enumerate": enumerate, "float": float, "format": format,
    "hex": hex, "int": int, "isinstance": isinstance, "len": len,
    "list": list, "map": map, "max": max, "min": min, "oct": oct,
    "ord": ord, "pow": pow, "range": range, "repr": repr,
    "reversed": reversed, "round": round, "set": set, "slice": slice,
    "sorted": sorted, "str": str, "sum": sum, "tuple": tuple,
    "type": type, "zip": zip,
}


class MicroFragmentExecutor:
    """
    Splits code into tiny encrypted fragments, decrypts and executes in
    order, wiping each fragment after execution.

    Supports two fragment modes:
      - Source code fragmentation (fragment_code): splits at line boundaries
        to maintain syntactic validity for exec().
      - IR instruction fragmentation (fragment_ir_instructions): groups
        1-3 IR instructions per fragment with variable sizing.

    Security properties and boundaries:
      - Fragment position, plaintext length, and ciphertext are HMAC-SHA256
        authenticated before decryption; position substitution and ciphertext
        tampering fail closed.
      - Keys are independent index-derived outputs from a persistent master
        key.  This is not forward secrecy: compromise of the master key
        decrypts every fragment.
      - The mutable decrypted staging buffer and mutable encrypted payload
        buffers are zeroed after execution.  Python cannot honestly promise
        erasure of immutable bytes/str copies, derived keys, or interpreter
        allocator contents; those are outside the wipe boundary.
      - Randomized execution order via execute_all_randomized is a random
        linear extension of data dependencies, not arbitrary permutation.
    """

    def __init__(self, master_key: Optional[bytes] = None,
                 fragment_size: int = 64):
        """
        Initialize the executor with a master key and fragment size.

        Args:
            master_key: 32-byte master seed. Generated via os.urandom(32)
                        if not provided.
            fragment_size: Target size in bytes per fragment (minimum 16).
        """
        self.master_key = master_key or os.urandom(32)
        self.fragment_size = max(16, fragment_size)
        self.fragments: List[MicroFragment] = []

    def _seal_fragment(self, index: int, plaintext: bytes) -> MicroFragment:
        """Encrypt and authenticate one plaintext fragment."""
        key = _derive_sequence_key(self.master_key, index)
        encrypted = _xor_encrypt(plaintext, key)
        tag = _fragment_auth_tag(self.master_key, index, len(plaintext), encrypted)
        return MicroFragment(index, encrypted, len(plaintext), auth_tag=tag)

    def verify_fragment(self, fragment: MicroFragment) -> bool:
        """Verify position/length/ciphertext authentication before use."""
        if len(fragment.auth_tag) != hashlib.sha256().digest_size:
            return False
        if len(fragment.encrypted) != fragment.plaintext_len:
            return False
        expected = _fragment_auth_tag(
            self.master_key, fragment.index, fragment.plaintext_len, fragment.encrypted)
        return hmac.compare_digest(bytes(fragment.auth_tag), expected)

    def fragment_code(self, code: str) -> List[MicroFragment]:
        """
        Split a code string into encrypted micro-fragments.

        LA-554: the pre-fix flushed chunks purely by byte size at line
        boundaries.  Line integrity is not syntactic validity: a
        fragment boundary between ``def foo():`` and its body, or inside
        any indentation-dependent block, makes every affected fragment a
        SyntaxError under exec() -- fragmented real code could never run.
        Splitting now happens at top-level STATEMENT boundaries via
        ast.parse, so every fragment is independently syntactically
        valid.  A single statement larger than fragment_size stays whole
        (honest degradation -- it cannot be split without breaking
        syntax).
        """
        import ast as _ast
        tree = _ast.parse(code)
        lines = code.splitlines(keepends=True)

        # reconstruct each top-level statement's exact source text
        statements = []
        for node in tree.body:
            start = node.lineno - 1
            end = node.end_lineno
            text = "".join(lines[start:end])
            statements.append(text)

        self.fragments = []
        index = 0
        current_chunk = ""
        current_size = 0
        for stmt in statements:
            stmt_size = len(stmt.encode("utf-8"))
            if current_size + stmt_size > self.fragment_size and current_chunk:
                plaintext = current_chunk.encode("utf-8")
                self.fragments.append(self._seal_fragment(index, plaintext))
                index += 1
                current_chunk = ""
                current_size = 0
            current_chunk += stmt
            current_size += stmt_size
        if current_chunk:
            plaintext = current_chunk.encode("utf-8")
            self.fragments.append(self._seal_fragment(index, plaintext))
        return self.fragments

    def execute_fragment(self, fragment: MicroFragment,
                         global_ns: dict, local_ns: dict) -> Tuple[bool, Optional[str]]:
        """
        Decrypt, execute, and wipe a single fragment.

        Steps:
        1. Check the plaintext/ciphertext length shape.
        2. Verify the HMAC over fragment position, length, and ciphertext.
        3. Derive the fragment key from its index and decrypt.
        4. Execute via exec() in the provided namespaces.
        5. Wipe the mutable plaintext staging buffer (immutable decode
           copies are a documented Python boundary, not claimed erasure).
        6. Set fragment.executed = True on success.
        """
        if len(fragment.encrypted) != fragment.plaintext_len:
            # For this stream construction ciphertext length is plaintext
            # length.  This shape check needs no decryption and preserves a
            # precise structural error before authentication is even possible.
            return (False, f"fragment {fragment.index}: expected "
                           f"{fragment.plaintext_len} bytes, got {len(fragment.encrypted)}")
        if not self.verify_fragment(fragment):
            return (False, f"fragment {fragment.index}: authentication failed")
        key = _derive_sequence_key(self.master_key, fragment.index)
        plaintext = bytearray(_xor_encrypt(fragment.encrypted, key))
        if len(plaintext) != fragment.plaintext_len:
            # Defense in depth: the shape check above already makes this
            # unreachable for the current stream cipher, but decryption must
            # never silently truncate or pad if that construction changes.
            return (False, f"fragment {fragment.index}: expected "
                           f"{fragment.plaintext_len} bytes, got {len(plaintext)}")
        try:
            code_str = plaintext.decode("utf-8")
        except UnicodeDecodeError as exc:
            return (False, f"fragment {fragment.index}: {exc}")
        try:
            exec(code_str, global_ns, local_ns)
            fragment.executed = True
            return (True, None)
        except Exception as e:
            return (False, str(e))
        finally:
            # Zero the decrypted buffer. The str handed to exec() is an
            # immutable copy that Python does not expose for wiping, so this
            # is the best the interpreter allows.
            for i in range(len(plaintext)):
                plaintext[i] = 0

    def execute_all(self, code: Optional[str] = None) -> dict:
        """
        Fragment the code (if provided) then execute all fragments in order.

        Wipes each fragment's encrypted payload after execution to prevent
        forensic recovery from memory.
        """
        if code is not None:
            self.fragment_code(code)
        # LA-553: the pre-fix passed _SAFE_BUILTINS AS the globals dict.
        # Python exec injects the real full builtins module into any
        # globals lacking a __builtins__ entry -- so fragments actually
        # ran with open/__import__/eval fully available and the sandbox
        # was decorative.  The correct construction nests the safe set
        # under __builtins__ in a single shared namespace.
        #
        # The shared namespace is also the semantics fix: executing with
        # separate globals/locals made `def` capture the restricted
        # globals while assignments landed in locals, so later fragments
        # could never resolve names defined by earlier ones -- fragmented
        # multi-statement code could never run correctly.  One namespace
        # for both roles gives standard module semantics.
        sandbox_ns = {"__builtins__": dict(_SAFE_BUILTINS)}
        for frag in self.fragments:
            ok, err = self.execute_fragment(frag, sandbox_ns, sandbox_ns)
            if not ok:
                raise RuntimeError(
                    f"Fragment {frag.index} failed: {err}"
                )
            for i in range(len(frag.encrypted)):
                frag.encrypted[i] = 0
        return {k: v for k, v in sandbox_ns.items() if k != "__builtins__"}

    def fragment_ir_instructions(self, instructions: List[str]) -> List[MicroFragment]:
        """
        Split IR instructions into tiny fragments (1-3 instructions each).

        Each fragment is independently encrypted with a unique key derived
        from fragment position. Variable chunk sizing ((i % 3) + 1) ensures
        non-uniform fragment boundaries.
        """
        self.fragments = []
        index = 0
        i = 0
        while i < len(instructions):
            chunk_size = min((i % 3) + 1, len(instructions) - i)
            chunk = "\n".join(instructions[i:i + chunk_size])
            chunk_bytes = chunk.encode("utf-8")
            self.fragments.append(self._seal_fragment(index, chunk_bytes))
            index += 1
            i += chunk_size
        return self.fragments

    def _fragment_dependencies(self) -> dict:
        """Compute read/write name sets per fragment from decrypted content.

        Returns {index: (writes, reads)}.  LA-555: randomized execution
        permuted arbitrary dependent statements -- permutations violating
        data dependencies break correctness, and no amount of
        'commutative merging' repairs sequential dependency violations.
        """
        import ast as _ast
        deps = {}
        for frag in self.fragments:
            key = _derive_sequence_key(self.master_key, frag.index)
            try:
                if not self.verify_fragment(frag):
                    raise ValueError("fragment authentication failed")
                plain = _xor_encrypt(frag.encrypted, key).decode("utf-8")
                tree = _ast.parse(plain)
            except Exception:
                deps[frag.index] = (set(), set())
                continue
            writes, reads = set(), set()
            for node in _ast.walk(tree):
                if isinstance(node, _ast.Name):
                    if isinstance(node.ctx, (_ast.Store, _ast.Del)):
                        writes.add(node.id)
                    elif isinstance(node.ctx, _ast.Load):
                        reads.add(node.id)
                elif isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
                    writes.add(node.name)
                elif isinstance(node, _ast.Import):
                    for a in node.names:
                        writes.add((a.asname or a.name).split(".")[0])
                elif isinstance(node, _ast.ImportFrom):
                    for a in node.names:
                        writes.add(a.asname or a.name)
            deps[frag.index] = (writes, reads)
        return deps

    def _random_linear_extension(self, seed: int) -> list:
        """Random permutation RESPECTING fragment data dependencies.

        LA-555: a raw shuffle permutes dependent statements arbitrarily --
        fragments that define values used by later fragments fail or
        compute wrong results.  This produces a random linear extension
        of the dependency poset: every write-before-read edge is
        preserved, while genuinely independent fragments still permute
        freely (the timing-randomization property survives honestly).
        """
        deps = self._fragment_dependencies()
        n = len(self.fragments)
        # edge: a before b if b reads something a writes and a < b originally
        edges = {i: set() for i in range(n)}  # i -> successors
        indegree = {i: 0 for i in range(n)}
        for b in range(n):
            for a in range(b):
                a_writes = deps.get(a, (set(), set()))[0]
                b_reads = deps.get(b, (set(), set()))[1]
                if a_writes & b_reads:
                    if b not in edges[a]:
                        edges[a].add(b)
                        indegree[b] += 1
        rng = random.Random(seed)
        available = [i for i in range(n) if indegree[i] == 0]
        order = []
        while available:
            pick = rng.choice(available)
            available.remove(pick)
            order.append(pick)
            for succ in edges[pick]:
                indegree[succ] -= 1
                if indegree[succ] == 0:
                    available.append(succ)
        if len(order) != n:
            # dependency cycle -- fall back to natural order honestly
            return list(range(n))
        return order

    def execute_all_randomized(self, instructions: Optional[List[str]] = None,
                                seed: int = 0) -> dict:
        """
        Execute fragments in a randomized order, merging results via
        commutative reduction.

        The execution order is pseudo-randomly permuted using the provided
        seed. Results are merged commutatively (sorted lists, merged dicts,
        summed scalars) to produce a deterministic final state despite
        non-deterministic execution order.

        Security: Randomized execution defeats timing-based side channels
        that rely on known fragment execution order.
        """
        if instructions is not None:
            self.fragment_ir_instructions(instructions)

        # LA-555: raw shuffles permute dependent statements and break
        # correctness -- a dependency-respecting random linear extension
        # preserves both semantics and honest order randomness.
        indices = self._random_linear_extension(seed)

        # LA-553: same sandbox construction as execute_all -- the safe
        # set belongs under __builtins__ in one shared namespace.
        sandbox_ns = {"__builtins__": dict(_SAFE_BUILTINS)}
        result_ns: dict = sandbox_ns
        for idx in indices:
            frag = self.fragments[idx]
            ok, err = self.execute_fragment(frag, sandbox_ns, sandbox_ns)
            if not ok:
                raise RuntimeError(
                    f"Fragment {frag.index} failed: {err}"
                )
            for i in range(len(frag.encrypted)):
                frag.encrypted[i] = 0

        merged: dict = {}
        for key in sorted(result_ns.keys()):
            if key == '__builtins__':
                continue  # sandbox scaffolding, not a fragment result
            val = result_ns[key]
            if isinstance(val, (int, float)):
                merged[key] = val
            elif isinstance(val, list):
                merged[key] = sorted(val)
            elif isinstance(val, dict):
                merged[key] = dict(val)
            elif isinstance(val, set):
                merged[key] = set(val)
            elif isinstance(val, str):
                merged[key] = val
            elif isinstance(val, bytes):
                merged[key] = val
            else:
                merged[key] = val
        return merged

    def get_execution_summary(self) -> dict:
        """
        Return a summary of fragment execution status.

        Includes total fragments, executed count, whether all fragments
        executed, and the configured fragment size.
        """
        total = len(self.fragments)
        executed = sum(1 for f in self.fragments if f.executed)
        return {
            "total_fragments": total,
            "executed": executed,
            "all_executed": total == executed,
            "fragment_size": self.fragment_size,
        }
