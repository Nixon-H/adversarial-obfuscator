"""
stage04_encrypt.py

Purpose:
Encrypts the compiled binary and applies entropy flattening to reduce
statistical distinguishability.  The encryption step wraps the object
file so that it can only be decrypted at runtime by the orbital-relay.

Architectural Role:
Runs after compilation.  Encrypted output is consumed by the native
payload header generation phase.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, sys, ..common, scripts.entropy_flatten

Security Relevance:
Binary encryption prevents static analysis of the compiled payload;
entropy flattening avoids detection via entropy-based malware scanners.
"""

import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
import sys

from ..common import log, run, ROOT


def stage_encrypt_binary(input_o, output_enc):
    """
    Encrypt the compiled .o object file using the encrypt pipeline.

    Args:
        input_o: path to the input .o file
        output_enc: path for the encrypted output
    """
    log("ENCRYPT", f"{input_o} → {output_enc}")
    # The build slot is a shared fixed path: a previous build's encrypted
    # output and its runtime key sit at exactly these names, and the
    # encrypt module's key-file writer deliberately refuses to overwrite
    # (os.link no-clobber publish -- a security property, not a bug).
    # Removing the slot's own intermediates before the stage runs keeps
    # the build idempotent without touching that protection.
    for _stale in (output_enc, output_enc + ".key"):
        try:
            os.unlink(_stale)
        except FileNotFoundError:
            pass
    script = os.path.join(ROOT, "encrypt", "encrypt.py")
    if not os.path.exists(script):
        # This stage only runs when encryption was NOT explicitly skipped,
        # so the user asked for an encrypted artifact.  Shipping the
        # plaintext binary in the encryption slot because the in-repo
        # encryptor is missing is fail-open; refuse the build instead.
        raise SystemExit(
            "encrypt/encrypt.py not found -- refusing to ship an "
            "unencrypted artifact (use --skip encrypt to build without "
            "encryption)")
    # The package is invoked as a MODULE: encrypt/encrypt.py uses a
    # relative import ("from . import aes"), which fails when the file
    # is run as a script ("attempted relative import with no known
    # parent package").  The package CLI is `python -m encrypt`.
    cmd = [sys.executable, "-m", "encrypt", "encrypt", input_o, "-o", output_enc]
    if _rodata_encryption_enabled():
        cmd.append("--rodata")
    # The default 900s subprocess cap in common.run() is calibrated for
    # fast x86 hardware; the encrypt pass is byte-level work over the
    # whole object in pure Python, so its cost scales with payload size
    # and machine speed.  On the shared macOS ARM runners a 128MB
    # entropy-flattened matrix object structurally exceeds 900s while
    # making continuous progress -- the 2026-12-16 round-10 failure of
    # the --optimize macOS matrix lanes, where every ubuntu lane (18-24
    # min total) and windows lane (27-38 min total) passed the identical
    # build, proving slow-not-hung.  3600s fits the measured cost class
    # with margin while still catching a genuine hang inside an hour
    # (same doctrine as the clang-link timeout correction of 2026-12-04).
    run(cmd, timeout=3600)


def _microjit_rewriting_enabled():
    """Resolve the microjit feature through the canonical layer.

    Reads the union of ``features.microjit`` across the main and
    extras feature tables via shadow_config.feature_enabled -- true in
    EITHER table resolves true, so the escape hatch is setting the
    feature false in BOTH tables
    that carries it (see shadow_config.DOCUMENTED_PRECEDENCE, rule R3).

    Defaults to True when no namespace carries the key or the config is
    unreadable: the polymorphic .text rewrite inside the encrypt stage is
    boundary- and length-preserving, so enabling it cannot break the
    artifact layout.  microjit is the explicitly resolved conflict of the
    namespace repair: it is a real, wired, tested transform (irgen/
    microjit.py, encrypt/encrypt.py::_polymorph_text), so the canonical
    answer in the shipped config is enabled (rule R5).
    """
    try:
        from shadow_config import feature_enabled as _canonical_feature
    except ImportError:  # direct-script invocation without repo root on sys.path
        _root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        if _root not in sys.path:
            sys.path.insert(0, _root)
        try:
            from shadow_config import feature_enabled as _canonical_feature
        except ImportError as e:
            log("ENCRYPT", f"  microjit config unreadable ({e}); defaulting to enabled")
            return True
    try:
        return bool(_canonical_feature(None, "microjit", default=True))
    except Exception as e:  # config is optional; never fail the build over it
        log("ENCRYPT", f"  microjit config unreadable ({e}); defaulting to enabled")
        return True


def _rodata_encryption_enabled():
    """Read ``shadow_compiler.encrypt.rodata.enabled`` from the default config.

    Defaults to True: the encryptor itself refuses to touch .rodata when the
    section is missing, empty, or shares a page with .text, so enabling it
    cannot produce an unrunnable binary.
    """
    try:
        with open(os.path.join(ROOT, "config", "default.json"),
                  encoding="utf-8") as f:
            cfg = json.load(f)
        return bool(
            cfg.get("shadow_compiler", {})
            .get("encrypt", {})
            .get("rodata", {})
            .get("enabled", True)
        )
    except Exception as e:  # config is optional; never fail the build over it
        log("ENCRYPT", f"  rodata config unreadable ({e}); defaulting to enabled")
        return True


def stage_entropy_flatten(input_bin, output_bin, config):
    """
    Flatten the binary's entropy profile to avoid statistical detection.

    Analyzes the entropy of .text, targets a median value, and rewrites
    the binary to match the target.

    Args:
        input_bin: path to input binary
        output_bin: path for entropy-flattened output
        config: pipeline config dict with entropy_flatten sub-key
    """
    log("ENTROPY_FLATTEN", f"{input_bin} → {output_bin}")
    script = os.path.join(ROOT, "scripts", "entropy_flatten.py")
    if not os.path.exists(script):
        log("SKIP", "scripts/entropy_flatten.py not found, skipping")
        return
    ef_config = config.get("entropy_flatten", {})
    if not ef_config.get("enabled", False):
        log("SKIP", "Entropy flatten not enabled in config")
        return
    try:
        with open(input_bin, "rb") as _f:
            _magic = _f.read(4)
        if _magic != b"\x7fELF":
            log("ERROR", f"Entropy flatten requires an ELF binary, got {input_bin} (magic={_magic!r})")
            return
        from scripts.entropy_flatten import EntropyAnalyzer, EntropyFlattener
        analyzer = EntropyAnalyzer()
        target = analyzer.target_entropy(input_bin)
        log("ENTROPY_FLATTEN", f"Target entropy (median .text): {target:.4f}")
        flattener = EntropyFlattener(target)
        flattener.flatten_binary(input_bin, output_bin, ef_config)
        size = os.path.getsize(output_bin)
        log("ENTROPY_FLATTEN", f"Done: {size/1024:.1f}KB")
    except ImportError as e:
        log("SKIP", f"entropy_flatten not importable: {e}")
    except Exception as e:
        log("ERROR", f"Entropy flatten failed: {e}")
