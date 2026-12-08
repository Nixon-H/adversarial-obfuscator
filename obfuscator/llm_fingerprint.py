"""
LLM Fingerprinting — embed detectable signatures unique to each AI model.

LLMFingerprinter embeds subtle AST patterns that are invisible to humans
but detectable programmatically.

LA-141 — honest attribution semantics: the pre-fix shipped FIXED PUBLIC
per-model constants and ``detect_fingerprint`` returned whichever model's
constant was present, presenting that as model attribution.  Anyone who
reads this file can embed any constant, so a public constant is evidence
of NOTHING about which model produced the code.  Two modes now exist:

* keyed mode (``secret=`` supplied): the opaque constants are derived
  with HMAC(secret, model) -- only holders of the secret can embed or
  detect them.  Detection then attributes the mark to THIS DEPLOYMENT's
  watermarking of output for the named model lane, which is the strongest
  claim a watermark can honestly make.
* unkeyed legacy mode: the historical public constants.  Detection is
  honestly reported as attribution_basis="public-constant-unverifiable":
  the mark is forgeable by anyone and attribution is nominal only.
"""

import ast
import hashlib
import random
import secrets


_MODEL_SIGNATURES = {
    "gpt": {
        "guard_var": "_nx_fp_a",
        "opaque_constant": 0xDEADBEEF,
        "sentinel_value": "a1b2c3d4",
    },
    "claude": {
        "guard_var": "_nx_fp_b",
        "opaque_constant": 0xCAFEBABE,
        "sentinel_value": "e5f6g7h8",
    },
    "gemini": {
        "guard_var": "_nx_fp_c",
        "opaque_constant": 0xBA5EBA11,
        "sentinel_value": "i9j0k1l2",
    },
    "deepseek": {
        "guard_var": "_nx_fp_d",
        "opaque_constant": 0xD15EA5E5,
        "sentinel_value": "m3n4o5p6",
    },
    "copilot": {
        "guard_var": "_nx_fp_e",
        "opaque_constant": 0xC0DEBABE,
        "sentinel_value": "q7r8s9t0",
    },
}

_MODEL_BY_CONSTANT = {sig["opaque_constant"]: name for name, sig in _MODEL_SIGNATURES.items()}
_MODEL_BY_SENTINEL = {sig["sentinel_value"]: name for name, sig in _MODEL_SIGNATURES.items()}


class LLMFingerprinter:
    """Embeds and detects model-specific fingerprints in ASTs."""

    def __init__(self, seed: int | None = None, secret: bytes | None = None):
        self._rng = secrets.SystemRandom() if seed is None else random.Random(seed)
        # LA-141: with a deployment secret the constants are HMAC-derived,
        # binding embed/detect to holders of the secret.  Without one the
        # public legacy constants are used and detection is unverifiable
        # attribution (see module docstring).
        self._secret = secret
        if secret is not None:
            import hmac as _hmac
            self._signatures = {}
            for name, sig in _MODEL_SIGNATURES.items():
                derived = dict(sig)
                derived["opaque_constant"] = int.from_bytes(
                    _hmac.new(secret, ("nx-fp-const:" + name).encode(),
                              hashlib.sha256).digest()[:4], "big") | 0x80000000
                derived["sentinel_value"] = _hmac.new(
                    secret, ("nx-fp-sentinel:" + name).encode(),
                    hashlib.sha256).hexdigest()[:8]
                self._signatures[name] = derived
        else:
            self._signatures = _MODEL_SIGNATURES
        self._by_constant = {
            sig["opaque_constant"]: name
            for name, sig in self._signatures.items()}
        self.attribution_basis = (
            "deployment-keyed-watermark" if secret is not None
            else "public-constant-unverifiable")

    def embed_fingerprint(self, tree: ast.AST, model_name: str) -> ast.AST:
        """Embed a model-specific fingerprint into an AST."""
        sig = self._signatures.get(model_name.lower())
        if sig is None:
            raise ValueError(f"Unknown model: {model_name}. Choose from: {list(self._signatures.keys())}")

        tag = self._rng.randint(0, 2**32)
        guard_name = f"{sig['guard_var']}_{tag:x}"
        sentinel_name = f"_nx_fp_s_{tag:x}"

        fp_assign = ast.Assign(
            targets=[ast.Name(id=guard_name, ctx=ast.Store())],
            value=ast.Constant(value=sig["opaque_constant"]),
        )

        fp_check = ast.If(
            test=ast.Compare(
                left=ast.Name(id=guard_name, ctx=ast.Load()),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=sig["opaque_constant"])],
            ),
            body=[ast.Pass()],
            orelse=[],
        )

        sentinel_marker = int(hashlib.sha256(sig["sentinel_value"].encode()).hexdigest()[:8], 16)
        sentinel_assign = ast.Assign(
            targets=[ast.Name(id=sentinel_name, ctx=ast.Store())],
            value=ast.Constant(value=sentinel_marker),
        )

        if isinstance(tree, ast.Module):
            import_idx = 0
            for i, stmt in enumerate(tree.body):
                if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                    import_idx = i + 1
            if import_idx < len(tree.body):
                tree.body.insert(import_idx, fp_assign)
                tree.body.insert(import_idx + 1, sentinel_assign)
                tree.body.insert(import_idx + 2, fp_check)
            else:
                tree.body.append(fp_assign)
                tree.body.append(sentinel_assign)
                tree.body.append(fp_check)
        else:
            if hasattr(tree, "body") and isinstance(tree.body, list):
                from obfuscator.core.ast_prologue import insert_module_prologue
                insert_module_prologue(tree, [fp_assign, sentinel_assign, fp_check])

        ast.fix_missing_locations(tree)
        return tree

    def detect_fingerprint(self, code: str) -> str:
        """Detect which model-lane watermark constant is present.

        LA-141: this is watermark detection, NOT proof of model
        provenance.  In keyed mode it attributes the mark to this
        deployment's watermarking; in unkeyed mode the constants are
        public and forgeable -- read self.attribution_basis before
        treating the result as evidence of anything."""
        tree = ast.parse(code)

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                if isinstance(node.targets[0], ast.Name) and node.targets[0].id.startswith("_nx_fp_"):
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, int):
                        if node.value.value in self._by_constant:
                            return self._by_constant[node.value.value]

        return "unknown"

    def supported_models(self) -> list[str]:
        return list(self._signatures.keys())
