"""Advanced Protection - Code Provenance Removal.

Scans source code and removes/replaces identifying provenance markers.
"""

import ast
import hashlib
import json
import os
import random
import re
import struct
from typing import Any

def _import_time_advanced_protection_default() -> bool:
    """Resolve the master gate once, at import time, through the canonical
    layer (shadow_config). Falls back to True -- the historical static
    default of this module -- if the canonical layer itself is
    unavailable, preserving the legacy import-time-snapshot semantics.
    """
    try:
        from shadow_config import advanced_protection_enabled as _canonical
    except ImportError:
        import sys as _sys
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in _sys.path:
            _sys.path.insert(0, _root)
        try:
            from shadow_config import advanced_protection_enabled as _canonical
        except ImportError:
            return True
    try:
        return _canonical()
    except Exception:
        return True


# Module-level snapshot of the canonical master gate. The gates in this
# module historically read a static True constant and tests rebind this
# name, so it stays a plain mutable module global -- but it is now
# INITIALIZED from the canonical resolution layer instead of being
# hard-coded, which is what makes the config file actually govern this
# module (previously it never did).
_ADVANCED_PROTECTION_ENABLED = _import_time_advanced_protection_default()

_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "config", "default.json"
)


def _advanced_protection_enabled() -> bool:
    """Check if advanced protection is enabled in config.

    Delegates to shadow_config.advanced_protection_enabled(), the canonical
    resolution layer shared by every consumer package (union of the
    the advanced_protection master switch; see
    shadow_config.DOCUMENTED_PRECEDENCE). Kept as a module-level
    wrapper: tests and needle tooling patch this name. On any
    resolution failure this falls back to the import-time snapshot
    (_ADVANCED_PROTECTION_ENABLED), preserving this module's historical lenient
    fallback direction.
    """
    try:
        from shadow_config import advanced_protection_enabled as _canonical
    except ImportError:  # direct-script invocation without repo root on sys.path
        import sys as _sys
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in _sys.path:
            _sys.path.insert(0, _root)
        try:
            from shadow_config import advanced_protection_enabled as _canonical
        except ImportError:
            return _ADVANCED_PROTECTION_ENABLED
    try:
        return _canonical()
    except Exception as _e:
        import logging as _lg
        _lg.warning(f"Config load failed, using defaults: {_e}")
        return _ADVANCED_PROTECTION_ENABLED


_ERROR_PATTERNS = re.compile(
    r"(Error|Invalid|Failed|expected|must be|not found|not supported|"
    r"required|missing|unexpected|already exists|permission denied|"
    r"connection refused|timeout|overflow|underflow|assert|exception|"
    r"warning|fatal|critical)",
    re.IGNORECASE,
)

_PROTOCOL_PATTERNS = re.compile(
    r"(AES|SHA|MD5|RSA|HMAC|TLS|SSL|HTTP|HTTPS|FTP|SSH|"
    r"Content-Type|Content-Length|Authorization|Bearer|Basic|"
    r"-----BEGIN |-----END |application/|text/|charset=|"
    r"json|base64|hex|utf-?8|ascii|utf16|urlencoded|"
    r"form-data|multipart|binary|octet-stream)",
    re.IGNORECASE,
)

_ALGORITHMIC_CONSTANTS: dict[int, str] = {
    0x6A09E667: "SHA-256 IV h0",
    0xBB67AE85: "SHA-256 IV h1",
    0x3C6EF372: "SHA-256 IV h2",
    0xA54FF53A: "SHA-256 IV h3",
    0x510E527F: "SHA-256 IV h4",
    0x9B05688C: "SHA-256 IV h5",
    0x1F83D9AB: "SHA-256 IV h6",
    0x5BE0CD19: "SHA-256 IV h7",
    0x9E3779B9: "Golden ratio hash (Knuth)",
    0x61C88647: "ThreadLocalRandom",
    0x517CC1B727220A95: "xxHash prime",
    0xC6A4A7935BD1E995: "MurmurHash3 mixing constant",
    0xC3D2E1F0: "CRC-32 polynomial remainder",
    0xEDB88320: "CRC-32 reversed polynomial",
    0x9E3779B97F4A7C15: "Golden ratio hash 64-bit",
    0xB84CB2FA: "ISAAC stream cipher constant",
    0x6C078965: "MT19937 (Mersenne Twister) constant",
    0x5DEECE66D: "LCG multiplier (java.util.Random)",
    0xB5297A4D: "PCG generator constant",
}

_LIBRARY_ADAPTER_TEMPLATE = """def {adapter_name}({params}):
    return {target_func}({args})
"""


def _load_config() -> dict:
    try:
        with open(_CONFIG_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def scan_error_messages(ast_tree: ast.AST) -> list[dict[str, Any]]:
    """Find all string literals that look like error messages.

    Returns list of {node, message, line, col} for each found.
    """
    results: list[dict[str, Any]] = []
    for node in ast.walk(ast_tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _ERROR_PATTERNS.search(node.value):
                lineno = getattr(node, "lineno", 0)
                col_offset = getattr(node, "col_offset", 0)
                results.append({
                    "node": node,
                    "message": node.value,
                    "line": lineno,
                    "col": col_offset,
                })
    return results


def replace_error_messages(ast_tree: ast.Module,
                           codes_path: str = None) -> ast.Module:
    """Replace error message strings with integer error codes.

    Generates a codes->messages map for dev use only; it is written to
    *codes_path* when given, otherwise next to the build output.

    Error codes: E0001, E0002, etc. Randomly assigned per build.

    The map is deliberately NOT written to ``./error_codes.json``: the
    repository ships a placeholder with that name, so writing the real
    messages there both dirties the working tree and puts back the very
    strings this pass removes from the artifact.
    """
    found = scan_error_messages(ast_tree)
    code_map: dict[str, str] = {}
    error_codes: dict[str, str] = {}

    seen = set()
    for entry in found:
        msg = entry["message"]
        if msg in seen:
            continue
        seen.add(msg)
        code_num = len(code_map) + 1
        code_str = f"E{code_num:04d}"
        code_map[msg] = code_str
        error_codes[code_str] = msg


    class ErrorReplacer(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.AST:
            if isinstance(node.value, str) and node.value in code_map:
                code = code_map[node.value]
                return ast.Constant(value=code)
            return node

    transformer = ErrorReplacer()
    result = transformer.visit(ast_tree)
    ast.fix_missing_locations(result)

    target = codes_path
    if target is None:
        out_dir = os.path.join(os.getcwd(), "build")
        target = (os.path.join(out_dir, "error_codes.json")
                  if os.path.isdir(out_dir) else None)
    if target:
        # The inverse map is the only way to decode the stripped artifact.
        # A write failure must be loud; silently dropping it used to leave a
        # transformed artifact whose E0001-style diagnostics were unreadable.
        with open(target, "w", encoding="utf-8") as f:
            json.dump(error_codes, f, indent=2)

    return result


def scan_protocol_strings(ast_tree: ast.AST) -> list[dict[str, Any]]:
    """Find strings that identify protocols, formats, or standards.

    Returns list of {node, string, line, col} for each found.
    """
    results: list[dict[str, Any]] = []
    for node in ast.walk(ast_tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _PROTOCOL_PATTERNS.search(node.value):
                lineno = getattr(node, "lineno", 0)
                col_offset = getattr(node, "col_offset", 0)
                results.append({
                    "node": node,
                    "string": node.value,
                    "line": lineno,
                    "col": col_offset,
                })
    return results


def _derive_string_key(seed: bytes, index: int, length: int) -> bytes:
    """Derive a per-string XOR key from build seed and index."""
    safe_len = max(1, min(length, 64))
    h = hashlib.blake2b(
        seed + struct.pack(">I", index), digest_size=safe_len
    )
    return h.digest()


def _make_xor_decode_ast(
    encoded_fragments: list[bytes],
    keys: list[bytes],
    var_name: str,
) -> list[ast.AST]:
    """Generate AST for runtime string reconstruction via XOR."""
    body: list[ast.AST] = []

    fragments_var = f"_{var_name}_frags"
    keys_var = f"_{var_name}_keys"

    frag_lists: list[ast.AST] = []
    for frag in encoded_fragments:
        frag_lists.append(
            ast.Constant(value=bytes([b for b in frag]))
        )

    key_lists: list[ast.AST] = []
    for k in keys:
        key_lists.append(
            ast.Constant(value=bytes([b for b in k]))
        )

    body.append(
        ast.Assign(
            targets=[ast.Name(id=fragments_var, ctx=ast.Store())],
            value=ast.List(elts=frag_lists, ctx=ast.Load()),
        )
    )
    body.append(
        ast.Assign(
            targets=[ast.Name(id=keys_var, ctx=ast.Store())],
            value=ast.List(elts=key_lists, ctx=ast.Load()),
        )
    )

    # Single-XOR decode via the module-level helper (the old inline
    # expression double-XORed frag^key^key, yielding the still-encrypted
    # bytes, and bytes^bytes is not valid Python anyway). Decode once
    # after joining so multibyte UTF-8 split across fragments survives.
    body.append(
        ast.Assign(
            targets=[ast.Name(id=var_name, ctx=ast.Store())],
            value=ast.Call(
                func=ast.Name(id="_nx_xor_decode_str", ctx=ast.Load()),
                args=[
                    ast.Name(id=fragments_var, ctx=ast.Load()),
                    ast.Name(id=keys_var, ctx=ast.Load()),
                ],
                keywords=[],
            ),
        )
    )

    return body


_NX_XOR_DECODE_HELPER_SRC = (
    "def _nx_xor_decode_str(frags, keys):\n"
    "    _out = bytearray()\n"
    "    for _f, _k in zip(frags, keys):\n"
    "        _out += bytes(_a ^ _b for _a, _b in zip(_f, _k))\n"
    "    return bytes(_out).decode('utf-8')\n"
)


def _ensure_xor_decode_helper(tree: ast.Module) -> ast.Module:
    """Prepend the ``_nx_xor_decode_str`` helper if not already defined."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_nx_xor_decode_str":
            return tree
    helper = ast.parse(_NX_XOR_DECODE_HELPER_SRC)
    from obfuscator.core.ast_prologue import insert_module_prologue
    insert_module_prologue(tree, helper.body)
    return tree


def encode_sensitive_strings(
    ast_tree: ast.Module, seed: bytes
) -> ast.Module:
    """Replace sensitive strings with runtime-constructed byte sequences.

    Each string is split into fragments, each fragment XOR-encrypted with
    a per-string key derived from the build seed + string index.
    """
    protocol_strings = scan_protocol_strings(ast_tree)
    if not protocol_strings:
        return ast_tree

    string_index = 0
    replacements: dict[ast.Constant, str] = {}
    encoded_map: dict[str, tuple[list[bytes], list[bytes]]] = {}

    # Constants inside an f-string or a match pattern are not ordinary
    # expression positions: replacing one with a Name either makes the AST
    # non-unparsable/non-compilable (JoinedStr) or changes pattern syntax.
    # Leave those literals plaintext rather than miscompiling the payload.
    structurally_protected: set[int] = set()
    pattern_type = getattr(ast, "pattern", None)
    for parent in ast.walk(ast_tree):
        is_pattern = pattern_type is not None and isinstance(parent, pattern_type)
        if isinstance(parent, ast.JoinedStr) or is_pattern:
            for sub in ast.walk(parent):
                if isinstance(sub, ast.Constant):
                    structurally_protected.add(id(sub))

    # Line audit LA-188: docstring positions are structural too — replacing
    # the constant with a Name strips the object of its __doc__ (the string
    # is no longer the first statement) and downstream docstring-aware
    # transforms stop recognizing it. Module/function/class docstrings all
    # keep their literal spelling.
    for scope in ast.walk(ast_tree):
        body = getattr(scope, "body", None)
        if isinstance(body, list) and body:
            first = body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                structurally_protected.add(id(first.value))

    for entry in protocol_strings:
        node = entry["node"]
        s = entry["string"]
        if not isinstance(node, ast.Constant) or id(node) in structurally_protected:
            continue
        _derive_string_key(seed, string_index, len(s))
        # Split BYTES, not str characters, and cap every fragment at the
        # 64-byte maximum blake2b digest. The old character split could make
        # fragments longer than 64 bytes; zip() then silently discarded the
        # tail of every such fragment during both encryption and decryption.
        encoded = s.encode("utf-8")
        frag_size = min(64, max(4, len(encoded) // 3))
        fragments: list[bytes] = []
        frag_keys: list[bytes] = []
        for start in range(0, len(encoded), frag_size):
            frag = encoded[start : start + frag_size]
            frag_key = _derive_string_key(
                seed + struct.pack(">I", string_index), start, len(frag)
            )
            encrypted = bytes(a ^ b for a, b in zip(frag, frag_key))
            fragments.append(encrypted)
            frag_keys.append(frag_key)
        encoded_map[s] = (fragments, frag_keys)
        var_name = f"_nx_str_{string_index}"
        replacements[node] = var_name
        string_index += 1

    class StringEncoder(ast.NodeTransformer):
        def visit_Module(self, node: ast.Module) -> ast.Module:
            decode_stmts: list[ast.AST] = []
            for entry in protocol_strings:
                target_node = entry["node"]
                s = entry["string"]
                if s in encoded_map:
                    fragments, frag_keys = encoded_map[s]
                    var_name = replacements.get(target_node, "")
                    if var_name:
                        decode_stmts.extend(_make_xor_decode_ast(
                            fragments, frag_keys, var_name
                        ))
            # Decode statements define the runtime vars; they go after the
            # module docstring and any __future__ imports (prepending them
            # at body[0] made the module a SyntaxError), and generic_visit
            # must run or visit_Constant never fires.
            from obfuscator.core.ast_prologue import insert_module_prologue
            insert_module_prologue(node, decode_stmts)
            self.generic_visit(node)
            return node

        def visit_Constant(self, node: ast.Constant) -> ast.AST:
            if node in replacements:
                return ast.Name(id=replacements[node], ctx=ast.Load())
            return node

    transformer = StringEncoder()
    result = transformer.visit(ast_tree)
    if replacements:
        # Decode statements reference the runtime helper; ensure it is
        # defined at module top (before its first use).
        result = _ensure_xor_decode_helper(result)
    ast.fix_missing_locations(result)
    return result



def _provenance_seed():
    """The build's seed, resolved through the entropy authority.

    The pre-fix fallback returned the literal ``0`` when no seed was
    configured: every unseeded build produced identical constant masks and
    identical adapter names -- zero diversity exactly where the transform
    exists to provide it, contradicting the "fresh seed" comment below.
    The authority derives reproducibly when seeded and delegates to secrets
    when not, so both halves of the contract now hold.  Both consumers
    intentionally share the one counter-free value, matching the pre-fix
    shared-seed semantics.
    """
    from obfuscator.build_entropy import build_seed_int as _be_seed_int
    return _be_seed_int("provenance.constants-seed", 64)

def scan_algorithmic_constants(
    ast_tree: ast.AST,
) -> list[dict[str, Any]]:
    """Find known cryptographic/mathematical constants.

    Returns list of {node, value, name, line, col} for each found.
    """
    results: list[dict[str, Any]] = []
    for node in ast.walk(ast_tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            for const_val, const_name in _ALGORITHMIC_CONSTANTS.items():
                if node.value == const_val:
                    lineno = getattr(node, "lineno", 0)
                    col_offset = getattr(node, "col_offset", 0)
                    results.append({
                        "node": node,
                        "value": node.value,
                        "name": const_name,
                        "line": lineno,
                        "col": col_offset,
                    })
                    break
    return results


def obfuscate_algorithmic_constants(ast_tree: ast.Module) -> ast.Module:
    """Replace algorithmic constants with runtime-computed expressions.

    Each constant is encoded as: (constant XOR runtime_derived_mask)
    where runtime_derived_mask is computed from build_seed + context.
    """
    found = scan_algorithmic_constants(ast_tree)
    if not found:
        return ast_tree

    # Seeded from the build, not from the OS. An unseeded Random here made two
    # supposedly identical seeded builds differ, silently, for any payload that
    # reached this transform. Falls back to a fresh seed only when the build
    # explicitly has none.
    rand = random.Random(_provenance_seed())
    obfuscations: dict[int, tuple[int, int]] = {}

    unique_values = set(f["value"] for f in found)
    for val in unique_values:
        mask = rand.getrandbits(64)
        encoded = val ^ mask
        obfuscations[val] = (encoded, mask)

    class ConstantObfuscator(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.AST:
            if isinstance(node.value, int) and node.value in obfuscations:
                encoded, mask = obfuscations[node.value]
                # Reconstruct exactly the value that was encoded above:
                # encoded = constant ^ mask, so constant = encoded ^ mask.
                # The former low/high expression cancelled the wrong halves
                # and, for a 32-bit constant, ORed the mask's high half back
                # into the result.
                reconstructed = ast.BinOp(
                    left=ast.Constant(value=encoded),
                    op=ast.BitXor(),
                    right=ast.Constant(value=mask),
                )

                return reconstructed
            return node

    transformer = ConstantObfuscator()
    result = transformer.visit(ast_tree)
    ast.fix_missing_locations(result)
    return result


def _generate_adapter_name(
    prefix: str, rand: random.Random
) -> str:
    """Generate a random adapter function name."""
    adjectives = ["nx", "zx", "qm", "xr", "vt", "kp", "mn", "rw"]
    suffix = f"{rand.randint(1000, 9999):x}"
    return f"_{rand.choice(adjectives)}_{suffix}_{prefix}"


def wrap_library_calls(
    ast_tree: ast.Module, library_patterns: dict[str, str]
) -> ast.Module:
    """Wrap calls to known libraries with generated-name adapters.

    library_patterns: {'chacha20': 'chacha20_poly1305_encrypt', ...}
    """
    # Seeded from the build, not from the OS. An unseeded Random here made two
    # supposedly identical seeded builds differ, silently, for any payload that
    # reached this transform. Falls back to a fresh seed only when the build
    # explicitly has none.
    rand = random.Random(_provenance_seed())
    func_names = set(
        name.lower() for name in library_patterns.values()
    )

    call_sites: list[tuple[ast.Call, str]] = []

    for node in ast.walk(ast_tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            fname = node.func.id.lower()
            if fname in func_names:
                call_sites.append((node, node.func.id))

    if not call_sites:
        return ast_tree

    used: set[str] = set()
    wrappers: list[ast.FunctionDef] = []
    adapter_names: dict[str, str] = {}

    for _, original_name in call_sites:
        if original_name in used:
            continue
        used.add(original_name)

        adapter_name = _generate_adapter_name(
            original_name[:4], rand
        )
        adapter_names[original_name.lower()] = adapter_name

        # *args/**kwargs passthrough: preserves arity for any signature
        # (the old fixed 2-param wrapper broke calls with != 2 args).
        wrapper_body = [
            ast.Return(
                value=ast.Call(
                    func=ast.Name(id=original_name, ctx=ast.Load()),
                    args=[ast.Starred(
                        value=ast.Name(id="_nx_a", ctx=ast.Load()),
                        ctx=ast.Load(),
                    )],
                    keywords=[ast.keyword(
                        arg=None,
                        value=ast.Name(id="_nx_k", ctx=ast.Load()),
                    )],
                )
            )
        ]

        func_def = ast.FunctionDef(
            name=adapter_name,
            args=ast.arguments(
                posonlyargs=[],
                args=[],
                vararg=ast.arg(arg="_nx_a", annotation=None),
                kwonlyargs=[],
                kw_defaults=[],
                kwarg=ast.arg(arg="_nx_k", annotation=None),
                defaults=[],
            ),
            body=wrapper_body,
            decorator_list=[],
            returns=None,
        )
        wrappers.append(func_def)

    class CallWrapper(ast.NodeTransformer):
        def __init__(self, wrap_map: dict[str, str]):
            self.wrap_map = wrap_map

        def visit_Call(self, node: ast.Call) -> ast.AST:
            if isinstance(node.func, ast.Name):
                lower = node.func.id.lower()
                if lower in self.wrap_map:
                    node.func.id = self.wrap_map[lower]
            return self.generic_visit(node)

    # Single generation: rewrite to the actually-emitted adapter names
    # (a second random generation here previously produced undefined names).
    wrap_map = dict(adapter_names)

    transformer = CallWrapper(wrap_map)
    result = transformer.visit(ast_tree)

    if isinstance(result, ast.Module):
        # Wrapper definitions are module prologue code. They must not move
        # ahead of the module docstring or a __future__ import; doing so made
        # otherwise-valid payloads fail to compile.
        from obfuscator.core.ast_prologue import insert_module_prologue
        insert_module_prologue(result, wrappers)

    ast.fix_missing_locations(result)
    return result


def verify_provenance(binary_path: str) -> dict[str, Any]:
    """Scan compiled binary for provenance leaks.

    Returns {pass: bool, warnings: list, errors: list}
    """
    if not _ADVANCED_PROTECTION_ENABLED:
        return {"pass": True, "warnings": [], "errors": []}

    warnings: list[str] = []
    errors: list[str] = []

    if not os.path.exists(binary_path):
        return {"pass": False, "warnings": [], "errors": ["Binary not found"]}

    try:
        with open(binary_path, "rb") as f:
            data = f.read()
    except Exception as e:
        return {"pass": False, "warnings": [], "errors": [f"Cannot read: {e}"]}

    data_lower = data.lower()

    # Line audit LA-189: packing only as 64-bit misses the normal compiler
    # emissions — a 32-bit immediate is stored as 4 bytes, not zero-extended
    # to 8, so real leaks scanned clean. Scan every width the constant fits
    # in, both endiannesses; report each constant once regardless of how
    # many representations match.
    for const_val, const_name in _ALGORITHMIC_CONSTANTS.items():
        hit = False
        for width, fmt in ((8, "Q"), (4, "I"), (2, "H")):
            if hit:
                break
            if const_val >= (1 << (width * 8)):
                continue
            for endian in ("<", ">"):
                try:
                    if struct.pack(endian + fmt, const_val) in data:
                        warnings.append(
                            f"Found constant {const_name} (0x{const_val:X}) in binary"
                        )
                        hit = True
                        break
                except Exception:
                    pass

    protocol_checks = [
        b"application/", b"text/", b"charset=",
        b"base64", b"-----BEGIN ", b"Bearer ",
        b"Content-Type", b"Authorization",
    ]
    for pat in protocol_checks:
        if pat.lower() in data_lower:
            warnings.append(f"Found protocol string: {pat.decode(errors='replace')}")

    error_pattern_checks = [
        b"Invalid", b"Failed", b"Error:", b"Exception",
        b"Traceback", b"Permission denied",
    ]
    for pat in error_pattern_checks:
        if pat.lower() in data_lower:
            warnings.append(f"Found error string: {pat.decode(errors='replace')}")

    known_libs = [
        b"chacha20", b"aes", b"sha256", b"sha512",
        b"hmac", b"openssl", b"libcrypto", b"libssl",
    ]
    for lib in known_libs:
        if lib in data_lower:
            warnings.append(f"Found library reference: {lib.decode(errors='replace')}")

    return {
        "pass": len(errors) == 0,
        "warnings": warnings,
        "errors": errors,
    }


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Nixon Code Provenance Removal Tool"
    )
    sub = parser.add_subparsers(dest="command")

    scan_parser = sub.add_parser("scan", help="Scan source for provenance markers")
    scan_parser.add_argument("input", help="Python source file")

    strip_parser = sub.add_parser(
        "strip", help="Strip provenance markers from source"
    )
    strip_parser.add_argument("input", help="Python source file")
    strip_parser.add_argument("-o", "--output", required=True, help="Output file")

    audit_parser = sub.add_parser("audit", help="Audit binary for provenance leaks")
    audit_parser.add_argument("binary", help="Binary file to scan")

    args = parser.parse_args()

    if not _ADVANCED_PROTECTION_ENABLED:
        print("[Advanced Protection disabled] Set advanced_protection.enabled=true in config/default.json")
        return

    if args.command == "scan":
        with open(args.input) as f:
            source = f.read()
        tree = ast.parse(source)
        errors = scan_error_messages(tree)
        protocols = scan_protocol_strings(tree)
        constants = scan_algorithmic_constants(tree)

        print(f"Error messages found: {len(errors)}")
        for e in errors:
            print(f"  Line {e['line']}:{e['col']} -> {e['message'][:60]}")
        print(f"Protocol strings found: {len(protocols)}")
        for p in protocols:
            print(f"  Line {p['line']}:{p['col']} -> {p['string'][:60]}")
        print(f"Algorithmic constants found: {len(constants)}")
        for c in constants:
            print(f"  Line {c['line']}:{c['col']} -> {c['name']}")

    elif args.command == "strip":
        with open(args.input) as f:
            source = f.read()
        tree = ast.parse(source)

        tree = replace_error_messages(tree)
        seed = hashlib.sha256(b"nixon_provenance_seed").digest()
        tree = encode_sensitive_strings(tree, seed)
        tree = obfuscate_algorithmic_constants(tree)

        # Line audit LA-190: the astor fallback wrote ast.dump() output — a
        # debug s-expression, not Python — so the default stripped artifact
        # was unusable anywhere the optional dependency was missing.
        # ast.unparse is stdlib since 3.9 and round-trips executable source;
        # astor is kept only as a legacy preference when explicitly present.
        try:
            import astor

            output = astor.to_source(tree)
        except ImportError:
            output = ast.unparse(tree)

        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"Stripped source written to {args.output}")

    elif args.command == "audit":
        result = verify_provenance(args.binary)
        status = "PASS" if result["pass"] else "FAIL"
        print(f"Audit result: {status}")
        for w in result.get("warnings", []):
            print(f"  WARNING: {w}")
        for e in result.get("errors", []):
            print(f"  ERROR: {e}")


if __name__ == "__main__":
    main()
