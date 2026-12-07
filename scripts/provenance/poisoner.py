import ast
import random

from .storylines import get_all_storylines


class ProvenancePoisoner:

    CATEGORIES = [
        "fake_call_graphs",
        "fake_apis",
        "fake_protocol_parsers",
        "believable_dead_paths",
        "misleading_imports",
    ]

    @classmethod
    def categories_for_level(cls, level: int) -> list:
        """The production level-to-categories mapping.

        LA-1452: the test suite used to rebuild this mapping by hand, so
        the documented progression existed nowhere in production. Level N
        enables the first N categories in declaration order -- escalating
        decoy sophistication with the protection level."""
        level = max(0, min(int(level), len(cls.CATEGORIES)))
        return list(cls.CATEGORIES[:level])

    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed) if seed is not None else random.Random()
        self._salt_var = "_NX_POISON_SALT_%08x" % self._rng.getrandbits(32)
        self._salt_value = self._rng.randint(0, 2**32)
        self._injected_func_names: set[str] = set()

    def poison(self, tree: ast.AST, config: dict) -> ast.AST:
        if not isinstance(tree, ast.Module):
            return tree
        categories = config.get("categories", self.CATEGORIES)
        for cat in categories:
            if cat not in self.CATEGORIES:
                continue
            getattr(self, f"_generate_{cat}")(tree)
        ast.fix_missing_locations(tree)
        return tree

    def add_storyline(self, tree: ast.Module, storyline: dict) -> ast.Module:
        for func_name, func_source in storyline["functions"]:
            try:
                parsed = ast.parse(func_source)
                for stmt in parsed.body:
                    if isinstance(stmt, ast.FunctionDef):
                        tree.body.append(stmt)
                        self._injected_func_names.add(func_name)
            except SyntaxError:
                continue
        # LA-781: two hazards fixed.  (1) insertion at index 0 preceded
        # the module docstring, silently changing __doc__/AST metadata --
        # insertion now follows any docstring.  (2) imports EXECUTED:
        # packages actually installed (cryptography, requests, telemetry
        # SDKs) ran real import-time side effects in every artifact
        # before failure was suppressed.  Narrative imports are now
        # textually present but never execute: the provably-false
        # evenness predicate guards them, so no real dependency import
        # can ever run regardless of what is installed.
        docstring_offset = 0
        if (tree.body and isinstance(tree.body[0], ast.Expr)
                and isinstance(tree.body[0].value, ast.Constant)
                and isinstance(tree.body[0].value.value, str)):
            docstring_offset = 1
        insert_at = docstring_offset
        for imp_stmt in storyline["imports"]:
            try:
                parsed = ast.parse(imp_stmt)
                for stmt in parsed.body:
                    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                        never = ast.Compare(
                            left=ast.BinOp(
                                left=ast.Constant(value=2),
                                op=ast.Mod(),
                                right=ast.Constant(value=2),
                            ),
                            ops=[ast.Eq()],
                            comparators=[ast.Constant(value=1)],
                        )
                        guarded = ast.If(
                            test=never,
                            body=[ast.Try(
                                body=[stmt],
                                handlers=[
                                    ast.ExceptHandler(
                                        type=ast.Name(id="Exception", ctx=ast.Load()),
                                        name=None,
                                        body=[ast.Pass()],
                                    )
                                ],
                                orelse=[],
                                finalbody=[],
                            )],
                            orelse=[],
                        )
                        tree.body.insert(insert_at, guarded)
                        insert_at += 1
            except SyntaxError:
                continue
        for s in storyline["strings"]:
            # LA-780: hash() of a str is process-randomized, so the
            # generated variable names -- and therefore the artifact --
            # differed across processes even with identical seeds.
            # sha256-derived names are deterministic everywhere.
            import hashlib as _hl
            stable = int(_hl.sha256(s.encode()).hexdigest()[:8], 16)
            tree.body.append(
                ast.Assign(
                    targets=[ast.Name(id=f"_nx_str_{stable:08x}", ctx=ast.Store())],
                    value=ast.Constant(value=s),
                )
            )
        ast.fix_missing_locations(tree)
        return tree

    def poison_with_storylines(self, tree: ast.Module, names: list[str] | None = None) -> ast.Module:
        if names is None:
            names = [sl["name"] for sl in get_all_storylines()]
        for sl in get_all_storylines():
            if sl["name"] in names:
                self.add_storyline(tree, sl)
        return tree

    def _nx_name(self, prefix: str = "nx") -> str:
        # Seeded RNG, not secrets: the poisoner advertises seed
        # determinism (ProvenancePoisoner(seed=N) must produce identical
        # trees), and secrets.token_hex made every decoy name
        # irreproducible.  The salt below keeps the unseeded build path
        # random exactly as before.
        return f"_{prefix}_{self._rng.getrandbits(24):06x}"

    def _generate_fake_call_graphs(self, tree: ast.Module) -> None:
        # Every name gets a per-build suffix.  These fixed names collided
        # with the loader template's own decoys: the template defines
        # `_nx_decoy_validate_license(license_key, hardware_id)` and this
        # pass injected `_nx_decoy_validate_license(key)`, so the lowered
        # module carried two `define`s of one symbol and llc rejected it
        # ("invalid redefinition of function").  That killed the native
        # stage on every payload.  A random suffix keeps the decoys
        # plausible while making the collision impossible.
        _sfx = "%06x" % self._rng.getrandbits(24)
        # LA-778: two of these edges targeted functions that are never
        # defined -- validate_license called "_nx_decoy_check_" and
        # check_integrity called "_nx_decoy_report_", but the definitions
        # are "_nx_decoy_check_integrity_" and "_nx_decoy_report_status_".
        # Every decoy invocation failed through the globals() lookup with
        # KeyError -- the fake call graph's edges were uncallable.  The
        # targets now name real definitions, forming the genuine cycle
        # validate_license -> check_integrity -> report_status ->
        # verify_signature -> validate_license.
        funcs_data = [
            (f"_nx_decoy_validate_license_{_sfx}", ["key"], f"_nx_decoy_check_integrity_{_sfx}"),
            (f"_nx_decoy_check_integrity_{_sfx}", ["data"], f"_nx_decoy_report_status_{_sfx}"),
            (f"_nx_decoy_verify_signature_{_sfx}", ["sig"], f"_nx_decoy_validate_license_{_sfx}"),
            (f"_nx_decoy_report_status_{_sfx}", ["status"], f"_nx_decoy_verify_signature_{_sfx}"),
        ]

        # Define CALLEES before CALLERS.  Cython resolves names at compile
        # time, so a function that calls one defined later in the file is
        # rejected with "undeclared name not builtin" -- Python only
        # tolerated the order because the call never ran at import.  The
        # chain is validate_license -> check -> check_integrity -> report ->
        # report_status -> verify_signature -> validate_license, so reversing
        # the list puts every callee ahead of its caller.
        for func_name, params, target in reversed(funcs_data):
            self._injected_func_names.add(func_name)
            self._injected_func_names.add(target)
            params_ast = [
                ast.arg(arg=p, annotation=None)
                for p in params
            ]
            body = [
                ast.Assign(
                    targets=[ast.Name(id="_nx_tmp", ctx=ast.Store())],
                    value=ast.BinOp(
                        left=ast.Call(
                            func=ast.Name(id="hash", ctx=ast.Load()),
                            args=[ast.Call(
                                func=ast.Name(id="str", ctx=ast.Load()),
                                args=[ast.Name(id=params[0], ctx=ast.Load())],
                                keywords=[],
                            )],
                            keywords=[],
                        ),
                        op=ast.Mod(),
                        right=ast.Constant(value=1000000),
                    ),
                ),
                ast.Assign(
                    targets=[ast.Name(id="_nx_result", ctx=ast.Store())],
                    value=ast.BinOp(
                        left=ast.Constant(value=self._rng.randint(1000, 9999)),
                        op=ast.BitXor(),
                        right=ast.Name(id="_nx_tmp", ctx=ast.Load()),
                    ),
                ),
                # Resolve the callee at CALL time through globals().  A
                # direct `return target(x)` makes Cython resolve the name at
                # compile time, and these decoys are merged into a much
                # larger loader, so the definition order across that merge
                # is not something this pass controls -- Cython rejected the
                # file with "undeclared name not builtin".  A globals()
                # lookup is order-independent, still a real call, and keeps
                # the fake call graph intact for an analyst to find.
                ast.Return(
                    value=ast.Call(
                        func=ast.Subscript(
                            value=ast.Call(
                                func=ast.Name(id="globals", ctx=ast.Load()),
                                args=[], keywords=[],
                            ),
                            slice=ast.Constant(value=target),
                            ctx=ast.Load(),
                        ),
                        args=[ast.Name(id="_nx_result", ctx=ast.Load())],
                        keywords=[],
                    )
                ),
            ]

            func_def = ast.FunctionDef(
                name=func_name,
                args=ast.arguments(
                    posonlyargs=[],
                    args=params_ast,
                    kwonlyargs=[],
                    kw_defaults=[],
                    defaults=[],
                ),
                body=body,
                decorator_list=[],
                returns=None,
            )
            tree.body.append(func_def)

    def _generate_fake_apis(self, tree: ast.Module) -> None:
        api_defs_source = r'''
import secrets as _nx_api_secrets

def _nx_fake_http_request(url, headers):
    status = 200
    body = '{"status":"ok"}'
    return type('_nx_fake_response', (), {'status': status, 'body': body, 'headers': headers})()

def _nx_fake_api_verify(endpoint, token):
    url = "https://api.verify.com/check/" + str(endpoint)
    headers = {"Authorization": "Bearer " + str(token)}
    response = _nx_fake_http_request(url, headers)
    if response.status == 200:
        return True
    return False

def _nx_fake_api_decrypt(ciphertext, key_id):
    url = "https://api.example.invalid/decrypt/v2/" + str(key_id)
    payload = {"data": str(ciphertext)}
    # No credential-shaped literal, even in a decoy: the value is random per
    # call and the header NAME carries the meaning. A literal with a real
    # provider prefix ("sk_live_...") is indistinguishable from a leaked key
    # to any scanner or reviewer.
    headers = {"X-Api-Credential": "decoy-" + _nx_api_secrets.token_hex(16)}
    response = _nx_fake_http_request(url, headers)
    return response.body

def _nx_fake_api_attest(challenge):
    url = "https://attest.nx/verify"
    nonce = _nx_api_secrets.token_hex(8)
    headers = {"X-Nonce": nonce}
    response = _nx_fake_http_request(url, headers)
    return response.status == 200
'''
        try:
            parsed = ast.parse(api_defs_source)
            for stmt in parsed.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._injected_func_names.add(stmt.name)
                tree.body.append(stmt)
        except SyntaxError:
            pass

    def _generate_fake_protocol_parsers(self, tree: ast.Module) -> None:
        proto_source = r'''
import secrets as _nx_proto_secrets
import struct as _nx_proto_struct

def _nx_proto_crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = (crc << 1) ^ 0x1021
            else:
                crc <<= 1
        crc &= 0xFFFF
    return crc

def _nx_proto_parse(packet):
    if len(packet) < 24:
        return None, None
    version = packet[0] >> 4
    msg_type = packet[0] & 0x0F
    flags = packet[1]
    sequence = (packet[2] << 8) | packet[3]
    payload_len = (packet[4] << 8) | packet[5]
    checksum = packet[-4:]
    if payload_len > len(packet) - 24:
        return None, None
    computed = _nx_proto_crc16(packet[:-4])
    expected = (checksum[0] << 24) | (checksum[1] << 16) | (checksum[2] << 8) | checksum[3]
    if computed != (expected & 0xFFFF):
        raise ValueError("Checksum mismatch")
    payload = packet[6:6+payload_len]
    return msg_type, payload

def _nx_proto_handshake(peer_id):
    state = 0
    buf = []
    while state < 3:
        if state == 0:
            buf.append(peer_id)
            state = 1
        elif state == 1:
            challenge = _nx_proto_secrets.token_bytes(32)
            buf.append(challenge)
            state = 2
        elif state == 2:
            response = _nx_proto_crc16(b"".join(buf))
            if response > 0:
                state = 3
    return state

def _nx_proto_decapsulate(session):
    header = session[:8]
    msg_len = (header[4] << 24) | (header[5] << 16) | (header[6] << 8) | header[7]
    if msg_len > 65535:
        return None
    ciphertext = session[8:8+msg_len]
    tag = session[8+msg_len:8+msg_len+16]
    return ciphertext, tag
'''
        try:
            parsed = ast.parse(proto_source)
            for stmt in parsed.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._injected_func_names.add(stmt.name)
                tree.body.append(stmt)
        except SyntaxError:
            pass

    def _generate_believable_dead_paths(self, tree: ast.Module) -> None:
        salt_stmt = ast.Assign(
            targets=[ast.Name(id=self._salt_var, ctx=ast.Store())],
            value=ast.Call(
                func=ast.Attribute(
                    value=ast.Name(id="__import__", ctx=ast.Load()),
                    attr="__import__",
                    ctx=ast.Load(),
                ),
                args=[],
                keywords=[],
            ),
        )
        salt_stmt = ast.Assign(
            targets=[ast.Name(id=self._salt_var, ctx=ast.Store())],
            value=ast.Constant(value=self._salt_value),
        )
        inserted = False
        for i, stmt in enumerate(tree.body):
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                continue
            tree.body.insert(i, salt_stmt)
            inserted = True
            break
        if not inserted:
            tree.body.insert(0, salt_stmt)

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name in self._injected_func_names:
                continue
            if not node.body:
                continue

            dead_var = "_nx_check_%08x" % self._rng.getrandbits(32)

            # LA-780: the pre-fix compared hash(str(dead_var)) % 2**32
            # against the salt -- Python string-hash randomization made
            # the test PROCESS-DEPENDENT, and it had nonzero probability
            # of being true, so the "dead" path was occasionally live.
            # Replacement: the classic evenness opaque predicate.  For
            # every integer x, x*(x+1) is always even, so
            # (x*(x+1)) % 2 == 1 is false for ALL inputs in ALL
            # processes -- deterministic, provably dead, and still
            # nontrivial to pattern-match as a constant.
            opaque_test = ast.Compare(
                left=ast.BinOp(
                    left=ast.BinOp(
                        left=ast.Name(id=dead_var, ctx=ast.Load()),
                        op=ast.Mult(),
                        right=ast.BinOp(
                            left=ast.Name(id=dead_var, ctx=ast.Load()),
                            op=ast.Add(),
                            right=ast.Constant(value=1),
                        ),
                    ),
                    op=ast.Mod(),
                    right=ast.Constant(value=2),
                ),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=1)],
            )

            dead_body = [
                ast.Assign(
                    targets=[ast.Name(id=dead_var, ctx=ast.Store())],
                    value=ast.Constant(value=self._rng.randint(0, 2**32)),
                ),
                ast.If(
                    test=opaque_test,
                    body=[
                        ast.Assign(
                            targets=[ast.Name(id=self._nx_name("decrypt"), ctx=ast.Store())],
                            value=ast.Call(
                                func=ast.Attribute(
                                    value=ast.Call(
                                        func=ast.Name(id="__import__", ctx=ast.Load()),
                                        args=[ast.Constant(value="hashlib")],
                                        keywords=[],
                                    ),
                                    attr="sha256",
                                    ctx=ast.Load(),
                                ),
                                args=[ast.Constant(value=b"dead")],
                                keywords=[],
                            ),
                        ),
                        ast.Assign(
                            targets=[ast.Name(id=self._nx_name("result"), ctx=ast.Store())],
                            value=ast.BinOp(
                                left=ast.Name(id=dead_var, ctx=ast.Load()),
                                op=ast.BitXor(),
                                right=ast.Constant(value=self._rng.randint(1, 255)),
                            ),
                        ),
                    ],
                    orelse=[],
                ),
            ]

            node.body = dead_body + node.body

    def _generate_misleading_imports(self, tree: ast.Module) -> None:
        misleading_imports = [
            "cryptography",
            "cryptography.hazmat.primitives.ciphers",
            "cryptography.hazmat.primitives.asymmetric",
            "socket",
            "ssl",
            "requests",
            "http.client",
            "json",
            "base64",
            "struct",
            "ctypes",
            "nacl",
            "hmac",
        ]

        # Root fix (pre-existing red-on-master): the pre-fix emitted LIVE
        # try/except imports at module top level -- they executed at
        # runtime (real cost: a present library actually gets imported)
        # and were correctly invisible to the honest metric, because live
        # imports are legitimate engineering, not narrative deception.
        # The deception design is cost-free narrative: imports an analyst
        # sees in the source but the runtime never executes. Emit them
        # inside never-true constant-comparison guards -- the exact shape
        # the confusion metric attributes to injection.
        def _never_true():
            a = self._rng.randint(2, 9)
            # a % a is always 0, so comparing it against a NONZERO constant
            # is constant-false for every a. The comparator must never be
            # zero -- an even operand once made a guard constant-TRUE and
            # the "dead" import executed (caught in verification).
            nonzero = self._rng.randint(1, 9)
            return ast.Compare(
                left=ast.BinOp(
                    left=ast.Constant(value=a),
                    op=ast.Mod(),
                    right=ast.Constant(value=a),
                ),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=nonzero)],
            )

        for imp in misleading_imports:
            if self._rng.random() < 0.7:
                parts = imp.split(".")
                if len(parts) == 1:
                    imp_node = ast.Import(names=[ast.alias(name=imp, asname=None)])
                else:
                    imp_node = ast.ImportFrom(
                        module=".".join(parts[:-1]),
                        names=[ast.alias(name=parts[-1], asname=None)],
                        level=0,
                    )
                guarded = ast.If(
                    test=_never_true(),
                    body=[imp_node],
                    orelse=[],
                )
                tree.body.insert(0, guarded)
