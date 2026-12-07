"""Static probes: what an analyst recovers WITHOUT executing the artefact.

Each probe returns a structured result so the report can separate
"cannot" from "did not try". Probes are deliberately independent: a single
patched defence must not disable the whole measurement.
"""
from __future__ import annotations

from .safe_parse import extract_strings

import base64
import bz2
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import zlib


# LA-1122: decompression bombs are attacker-controlled input.  Output is
# bounded per envelope; an over-cap decompression is a measurement event,
# not a memory-exhaustion crash.
_MAX_DECOMPRESSED = 256 << 20  # 256 MiB: covers the repo's real fixtures, stops bombs


def _bounded_decompress(fn, data, cap=_MAX_DECOMPRESSED):
    """Decompress with an output cap. Returns (bytes, hit_cap)."""
    if fn is zlib.decompress:
        obj = zlib.decompressobj()
        out = obj.decompress(data, cap)
        hit = bool(obj.unconsumed_tail)
        return bytes(out), hit
    if fn is bz2.decompress:
        obj = bz2.BZ2Decompressor()
    elif fn is lzma.decompress:
        obj = lzma.LZMADecompressor()
    else:
        raise ValueError("unsupported")
    out = bytearray()
    hit = False
    view = memoryview(data)
    step = 4 << 20
    pos = 0
    while pos < len(view) and len(out) < cap:
        chunk = bytes(view[pos:pos + step])
        pos += len(chunk)
        try:
            out.extend(obj.decompress(chunk))
        except Exception:
            break
        if len(out) >= cap:
            hit = True
            break
    return bytes(out[:cap]), hit or pos < len(view)


def _run_binutils(argv, timeout=20):
    """LA-1123: binutils parse attacker-controlled bytes.  They run with a
    timeout and error capture; a parser hang or crash is a measurement
    event, not probe DoS."""
    try:
        return subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout).stdout
    except subprocess.TimeoutExpired:
        return ""
    except OSError:
        return ""


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _mask_loader_namespace(text):
    """Blank out the loader's own namespace before scanning for payload names.

    A hand-maintained list of loader identifiers is a losing game: every new
    gate adds another `_NX_*` name, and several contain payload-ish substrings
    (`_NX_CUSTOMER_SALT` contains `SALT`, `[NX_SB_FRAG:SALT]` contains it too).
    Instead, blank EVERY identifier that starts with the loader's prefixes --
    `_NX_`, `_nx_`, `NX_`, and the `_nixon_` babel namespace -- which is
    exactly the set the runtime owns.
    """
    masked = re.sub(r"_NX_[A-Za-z0-9_]*", lambda m: " " * len(m.group(0)), text)
    masked = re.sub(r"_nx_[A-Za-z0-9_]*", lambda m: " " * len(m.group(0)), masked)
    # the bootstrap-fragment comment markers read `# [NX_SB_FRAG:<NAME>]`, so
    # the payload-ish word sits after a colon and survives an identifier
    # prefix match. Blank the whole bracketed marker.
    masked = re.sub(r"\[[^\]\n]*NX_SB_FRAG[^\]\n]*\]",
                    lambda m: " " * len(m.group(0)), masked)
    masked = re.sub(r"NX_SB_[A-Za-z0-9_]*", lambda m: " " * len(m.group(0)), masked)
    masked = re.sub(r"_nixon_[^\s\W]*", lambda m: " " * len(m.group(0)), masked)
    return masked


def probe_plaintext(target, artefact_path):
    """Are any ground-truth secrets or names literally present?

    Loader identifiers are masked out first: several of them contain payload
    names as substrings (`_NX_CUSTOMER_SALT` contains `SALT`), which made a
    naive scan report a leak on every artefact.
    """
    data = _read(artefact_path)
    text = data.decode("utf-8", "replace")
    masked = _mask_loader_namespace(text)
    secrets = [s for s in target["secrets"] if s in masked]
    names = [n for n in target["names"]
             if re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])",
                          masked)]
    return {
        "probe": "plaintext",
        "secrets_recovered": len(secrets),
        "secrets_total": len(target["secrets"]),
        "secrets_hit": secrets,
        "names_recovered": len(names),
        "names_total": len(target["names"]),
        "names_hit": names,
    }


def probe_packed_elf_symbols(artefact_path):
    """Extract the native blob from INSIDE the section pack and inspect it.

    The first version of this probe only looked for a top-level base64 ELF and
    reported `found_elf: False` on every sectioned artefact -- a gap in the
    probe, not a clean result (the blob lives inside the sealed pack, encoded
    again). This decodes the pack, unwraps the compression envelope, pulls the
    module blob out of the marshalled payload, and runs nm/strings on it.
    """
    import hashlib
    import hmac
    import tempfile

    text = _read(artefact_path).decode("utf-8", "replace")
    m = re.search(r"_NX_SECTION_PACK\s*=\s*'([^']+)'", text)
    s0m = re.search(r'_BLOB_S0\s*=\s*"([^"]+)"', text)
    s1m = re.search(r'_BLOB_S1\s*=\s*"([^"]+)"', text)
    bidm = re.search(r'_NX_BUILD_ID\s*=\s*"([^"]+)"', text)
    if not (m and s0m and s1m and bidm):
        return {"probe": "packed_elf", "applicable": False}

    s0 = base64.b64decode(s0m.group(1))
    s1 = base64.b64decode(s1m.group(1))
    raw = bytearray(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(bidm.group(1).encode()).digest()
    key = bytes(b ^ mask[i % 32] for i, b in enumerate(raw))
    saltm = re.search(r'_NX_CUSTOMER_SALT\s*=\s*"([^"]*)"', text)
    if saltm and saltm.group(1):
        cm = hashlib.sha256(b"nx-customer:" + saltm.group(1).encode()).digest()
        key = bytes(b ^ cm[i % 32] for i, b in enumerate(key))

    try:
        pack = json.loads(base64.b85decode(m.group(1)).decode("utf-8"))
    except Exception as exc:
        return {"probe": "packed_elf", "applicable": True,
                "error": str(exc)[:120]}

    def ks(k, n, ln):
        out = bytearray()
        c = 0
        while len(out) < ln:
            out.extend(hashlib.sha256(k + n + c.to_bytes(8, "big")).digest())
            c += 1
        return bytes(out[:ln])

    joined = bytearray()
    for sec in sorted(pack["sections"], key=lambda s: s["i"]):
        nonce = bytes.fromhex(sec["nonce"])
        sk = hashlib.sha256(b"nx-section-key:" + key
                            + sec["i"].to_bytes(4, "big") + nonce).digest()
        enc = bytes.fromhex(sec["data"])
        tagged = bytes(a ^ b for a, b in zip(enc, ks(sk, nonce, len(enc))))
        if not hmac.compare_digest(
                hmac.new(sk + nonce, tagged[32:], hashlib.sha256).digest(),
                tagged[:32]):
            return {"probe": "packed_elf", "applicable": True,
                    "derived": False, "found_elf": False,
                    "reason": "pack not derivable (licence-bound)"}
        joined.extend(tagged[32:])

    data = bytes(joined)
    inner = None
    for fn in (zlib.decompress, bz2.decompress, lzma.decompress):
        try:
            inner, _hit_cap = _bounded_decompress(fn, data[1:])
            break
        except Exception:
            continue
    if inner is None:
        return {"probe": "packed_elf", "applicable": True,
                "derived": True, "found_elf": False,
                "reason": "no compression envelope"}

    # the payload may carry the native module as a base64 literal.
    # NO DESERIALISER (deep scan 2026-11-18, CWE-502): this used to call
    # marshal.loads on an attacker-supplied stream. The probe only needs the
    # long string constants, and those are plain byte runs in the marshal
    # stream, so they are recovered by scanning -- no code object is ever
    # built, and a hostile artefact can only choose which strings are
    # reported, never execute anything in this process.
    elfs = []
    for s in extract_strings(inner, min_len=512):
        for cand in (base64.b64decode, base64.b85decode):
            try:
                d = cand(s + "=" * (-len(s) % 4))
            except Exception:
                continue
            if d[:4] == b"\x7fELF":
                elfs.append(d)
                break

    if not elfs:
        return {"probe": "packed_elf", "applicable": True, "derived": True,
                "found_elf": False,
                "reason": "payload carries no base64 ELF literal"}

    d = tempfile.mkdtemp()
    try:
        p = os.path.join(d, "mod.so")
        with open(p, "wb") as fh:
            fh.write(elfs[0])
        dyn = _run_binutils(["nm", "-D", "--defined-only", p])
        syms = [ln.split()[-1] for ln in dyn.splitlines() if ln.strip()]
        strs = _run_binutils(["strings", "-n", "8", p])
    finally:
        # LA-1124: extracted plaintext native code must not persist after
        # analysis -- the benchmark measures exposure, it must not multiply it
        shutil.rmtree(d, ignore_errors=True)
    # do any ground-truth-ish identifiers appear in the native module?
    return {"probe": "packed_elf", "applicable": True, "derived": True,
            "found_elf": True, "elf_bytes": len(elfs[0]),
            "exported_symbols": syms[:60],
            "symbol_count": len(syms),
            "string_sample": [s for s in strs.splitlines() if s.strip()][:40]}


def probe_native_blob(artefact_path, target=None):
    """Extract the embedded native module and measure what it leaks.

    The earlier ELF probes looked for a base64 ELF literal or dug through the
    section pack, and both reported `found_elf: False` on artefacts that DO
    carry a ~140 KB .so -- a probe gap, not a clean result (the report listed
    it as limit 4).  This one performs the same derivation the loader performs
    (shares -> build-id salt -> customer mask -> XOR), which is exactly what an
    analyst does, then measures the things that matter about a shipped blob:

      * is the object file reachable at all (it always is: the loader carries
        the key, so "encrypted blob" is not a protection boundary);
      * does `nm -D` expose more than the module init symbol;
      * do the target's ground-truth identifiers appear in its strings;
      * is the ELF actually hardened (RELRO, NX, .comment, .symtab).

    `derived: False` for a licence-bound artefact means the blob genuinely is
    not recoverable without the token -- that is the property to quote.
    """
    import ast
    import hashlib
    import os
    import tempfile

    text = _read(artefact_path).decode("utf-8", "replace")

    # NATIVE_BLOBS is USUALLY a dict literal; parse with ast so a re-quoted or
    # line-wrapped emission still parses.
    #
    # It is not always a dict. Measured 2026-11-19: a build shipped
    # `NATIVE_BLOBS = "__NATIVE_BLOBS_PLACEHOLDER__"` — a STRING — because the
    # substitution step never ran. The old code called `blobs.values()` on it
    # and raised AttributeError, so the finding ("this artefact carries no
    # native module and the placeholder was never replaced") surfaced as a probe
    # CRASH. A crash and a clean negative look similar in a report and are not,
    # so the non-dict case is reported explicitly.
    blobs = None
    raw_blobs = None
    try:
        for node in ast.parse(text).body:
            if isinstance(node, ast.Assign) and \
                    getattr(node.targets[0], "id", "") == "NATIVE_BLOBS":
                raw_blobs = ast.literal_eval(node.value)
                break
    except Exception:
        raw_blobs = None

    if isinstance(raw_blobs, dict):
        blobs = raw_blobs
    elif isinstance(raw_blobs, str):
        return {"probe": "native_blob", "applicable": True,
                "found": False, "placeholder": True,
                "reason": ("NATIVE_BLOBS was never substituted (value is the "
                           "string %r); this artefact carries no native module"
                           % (raw_blobs[:40],))}
    if not blobs or not any(blobs.values()):
        return {"probe": "native_blob", "applicable": True,
                "found": False, "reason": "no native blob embedded"}

    # LA-1125: never analyse an arbitrary blob.  The blob that matters for
    # hardening claims is the one the HOST would actually load -- the same
    # key the runtime selects in the pipeline template.  Dict iteration
    # order made the old fallback depend on emission order, and the result
    # was only labelled afterwards as whatever platform happened to come
    # first: cross-platform leakage claims could be based on the wrong
    # object.  When the host blob is absent the probe reports what IS
    # embedded instead of silently analysing the wrong one.
    if sys.platform.startswith("win"):
        platform_key = "windows"
    elif sys.platform.startswith("darwin"):
        platform_key = "darwin"
    elif os.environ.get("ANDROID_ROOT"):
        platform_key = "android"
    else:
        platform_key = "linux"
    b64 = blobs.get(platform_key) or ""
    if not b64:
        available = sorted(k for k, v in blobs.items() if v)
        return {"probe": "native_blob", "applicable": True,
                "found": True, "derived": False,
                "host_platform": platform_key,
                "embedded_platforms": available,
                "reason": ("no blob for the host platform %r (embedded: %s); "
                           "refusing to substitute an arbitrary platform's "
                           "object into host hardening claims"
                           % (platform_key, ", ".join(available) or "none"))}

    licence_bound = bool(re.search(r'_NX_LICENCE_BOUND\s*=\s*True\b', text))
    if licence_bound:
        return {"probe": "native_blob", "applicable": True,
                "found": True, "derived": False,
                "reason": "licence-bound (blob key needs the runtime token)"}

    s0m = re.search(r'_BLOB_S0\s*=\s*"([^"]+)"', text)
    s1m = re.search(r'_BLOB_S1\s*=\s*"([^"]+)"', text)
    bidm = re.search(r'_NX_BUILD_ID\s*=\s*"([^"]+)"', text)
    if not (s0m and s1m and bidm):
        return {"probe": "native_blob", "applicable": True,
                "found": True, "derived": False,
                "reason": "key shares / build id not present in artefact"}

    try:
        raw = bytes(a ^ b for a, b in
                    zip(base64.b64decode(s0m.group(1)),
                        base64.b64decode(s1m.group(1))))
        mask = hashlib.sha256(bidm.group(1).encode()).digest()
        key = bytes(b ^ mask[i % 32] for i, b in enumerate(raw))
        saltm = re.search(r'_NX_CUSTOMER_SALT\s*=\s*"([^"]*)"', text)
        if saltm and saltm.group(1):
            cm = hashlib.sha256(
                b"nx-customer:" + saltm.group(1).encode()).digest()
            key = bytes(b ^ cm[i % 32] for i, b in enumerate(key))
    except Exception as exc:
        return {"probe": "native_blob", "applicable": True,
                "found": True, "derived": False, "error": str(exc)[:120]}

    try:
        packed = base64.b64decode(b64, validate=True)
    except Exception:
        try:
            packed = base64.b85decode(b64)
        except Exception as exc:
            return {"probe": "native_blob", "applicable": True,
                    "found": True, "derived": False,
                    "error": "blob codec: %s" % str(exc)[:80]}
    if packed.startswith(b"NXS1"):
        if len(packed) < 20:
            return {"probe": "native_blob", "applicable": True,
                    "found": True, "derived": False,
                    "error": "truncated NXS1 stream envelope"}
        nonce = packed[4:20]
        ciphertext = packed[20:]
        stream = bytearray()
        counter = 0
        while len(stream) < len(ciphertext):
            stream.extend(hashlib.sha256(key + nonce + counter.to_bytes(8, "big")).digest())
            counter += 1
        plain = bytes(c ^ k for c, k in zip(ciphertext, stream[:len(ciphertext)]))
    else:
        plain = bytes(b ^ key[i % len(key)] for i, b in enumerate(packed))
    if plain[:4] != b"\x7fELF":
        return {"probe": "native_blob", "applicable": True,
                "found": True, "derived": True, "valid_object": False,
                "magic": plain[:8].hex(),
                "note": "blob is not a raw object file. If the artefact still "
                        "runs, the loader XORed it into garbage and the "
                        "payload came from the bytecode fallback."}

    d = tempfile.mkdtemp(prefix="nx-blob-probe-")
    p = os.path.join(d, "mod.so")
    with open(p, "wb") as fh:
        fh.write(plain)

    def _run(argv):
        try:
            return subprocess.run(argv, capture_output=True,
                                  text=True).stdout
        except Exception:
            return ""

    dyn = _run(["nm", "-D", "--defined-only", p])
    exports = [ln.split()[-1] for ln in dyn.splitlines() if len(ln.split()) >= 3]
    sec = _run(["readelf", "-SW", p])
    prog = _run(["readelf", "-lW", p])
    strings = _run(["strings", "-n", "6", p])

    names_hit = []
    if target:
        for n in target.get("names", []):
            if re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) +
                         r"(?![A-Za-z0-9_])", strings):
                names_hit.append(n)
    pyx = sorted(set(re.findall(r"__pyx_[A-Za-z0-9_]+", strings)))
    _stk = [ln for ln in prog.splitlines() if "GNU_STACK" in ln]

    return {
        "probe": "native_blob",
        "applicable": True,
        "found": True,
        "derived": True,
        "valid_object": True,
        "platform": platform_key,
        "elf_bytes": len(plain),
        "dynamic_exports": exports,
        "export_count": len(exports),
        "symtab_present": ".symtab" in sec,
        "comment_present": ".comment" in sec,
        "relro": "GNU_RELRO" in prog,
        "nx_stack": bool(_stk) and "RWE" not in _stk[0],
        "payload_names_in_strings": names_hit,
        "pyx_strings": pyx[:20],
        "pyx_string_count": len(pyx),
    }


def probe_elf_symbols(artefact_path):
    """Does the shipped native blob leak symbols?

    The blob is embedded base64; extract the largest blob, decode it, and run
    nm/readelf on the result if it is an ELF.
    """
    data = _read(artefact_path)
    text = data.decode("utf-8", "replace")
    # the loader embeds blobs base64 (b64) or base85
    candidates = re.findall(r"[A-Za-z0-9+/=]{2000,}", text)
    blobs = []
    for c in candidates[:20]:
        try:
            raw = base64.b64decode(c, validate=False)
        except Exception:
            continue
        if raw[:4] == b"\x7fELF":
            blobs.append(raw)
    if not blobs:
        return {"probe": "elf_symbols", "found_elf": False, "symbols": []}
    import tempfile
    import os
    out = {}
    for idx, raw in enumerate(blobs[:3]):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "blob%d.so" % idx)
            with open(p, "wb") as fh:
                fh.write(raw)
            dyn = _run_binutils(["nm", "-D", "--defined-only", p])
            syms = [ln.split()[-1] for ln in dyn.splitlines() if ln.strip()]
            out[idx] = syms
            # also look for leaked strings inside the ELF
            strings = _run_binutils(["strings", "-n", "6", p])
            out["strings_%d" % idx] = strings
        finally:
            # LA-1124: recovered plaintext must not persist post-analysis
            shutil.rmtree(d, ignore_errors=True)
    return {"probe": "elf_symbols", "found_elf": True, "detail": out}


def probe_section_decrypt(artefact_path):
    """Can the section pack be decoded with only what the artefact carries?

    This is the no-licence offline attack: the shares and build id are in the
    artefact, so the key is derivable. For a licence-bound artefact the key
    material is NOT present and this must fail.
    """
    import hashlib
    import hmac

    text = _read(artefact_path).decode("utf-8", "replace")
    m = re.search(r"_NX_SECTION_PACK\s*=\s*'([^']+)'", text)
    if not m:
        return {"probe": "section_decrypt", "applicable": False,
                "reason": "no section pack literal"}
    s0m = re.search(r'_BLOB_S0\s*=\s*"([^"]+)"', text)
    s1m = re.search(r'_BLOB_S1\s*=\s*"([^"]+)"', text)
    bidm = re.search(r'_NX_BUILD_ID\s*=\s*"([^"]+)"', text)
    if not (s0m and s1m and bidm):
        return {"probe": "section_decrypt", "applicable": True,
                "derived": False, "reason": "shares or build id absent"}

    s0 = base64.b64decode(s0m.group(1))
    s1 = base64.b64decode(s1m.group(1))
    bid = bidm.group(1)
    raw = bytearray(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(bid.encode()).digest()
    key = bytes(b ^ mask[i % 32] for i, b in enumerate(raw))
    saltm = re.search(r'_NX_CUSTOMER_SALT\s*=\s*"([^"]*)"', text)
    if saltm and saltm.group(1):
        cm = hashlib.sha256(b"nx-customer:" + saltm.group(1).encode()).digest()
        key = bytes(b ^ cm[i % 32] for i, b in enumerate(key))

    pack = json.loads(base64.b85decode(m.group(1)).decode("utf-8"))

    def ks(k, n, ln):
        out = bytearray()
        c = 0
        while len(out) < ln:
            out.extend(hashlib.sha256(k + n + c.to_bytes(8, "big")).digest())
            c += 1
        return bytes(out[:ln])

    joined = bytearray()
    verified = 0
    for sec in sorted(pack["sections"], key=lambda s: s["i"]):
        nonce = bytes.fromhex(sec["nonce"])
        sk = hashlib.sha256(b"nx-section-key:" + key
                            + sec["i"].to_bytes(4, "big") + nonce).digest()
        enc = bytes.fromhex(sec["data"])
        tagged = bytes(a ^ b for a, b in zip(enc, ks(sk, nonce, len(enc))))
        tag, part = tagged[:32], tagged[32:]
        if hmac.compare_digest(
                hmac.new(sk + nonce, part, hashlib.sha256).digest(), tag):
            verified += 1
            joined.extend(part)

    if verified != pack["count"]:
        return {"probe": "section_decrypt", "applicable": True,
                "derived": False,
                "reason": "HMAC failed on %d/%d sections (key not derivable)"
                          % (pack["count"] - verified, pack["count"])}

    # unwrap the compression envelope
    data = bytes(joined)
    opened = None
    for fn in (zlib.decompress, bz2.decompress, lzma.decompress):
        try:
            opened, _hit_cap = _bounded_decompress(fn, data[1:])
            break
        except Exception:
            continue
    return {
        "probe": "section_decrypt", "applicable": True, "derived": True,
        "payload_bytes": len(data),
        "decompressed_bytes": len(opened) if opened else None,
        "reason": "all %d sections verified and joined offline" % verified,
    }


def probe_payload_strings(artefact_path):
    """Peel the section pack all the way to payload constants.

    Returns the ground-truth secrets that survive into the decrypted payload.
    """
    import hashlib
    import hmac

    text = _read(artefact_path).decode("utf-8", "replace")
    m = re.search(r"_NX_SECTION_PACK\s*=\s*'([^']+)'", text)
    s0m = re.search(r'_BLOB_S0\s*=\s*"([^"]+)"', text)
    s1m = re.search(r'_BLOB_S1\s*=\s*"([^"]+)"', text)
    bidm = re.search(r'_NX_BUILD_ID\s*=\s*"([^"]+)"', text)
    if not (m and s0m and s1m and bidm):
        return {"probe": "payload_strings", "applicable": False}

    s0 = base64.b64decode(s0m.group(1))
    s1 = base64.b64decode(s1m.group(1))
    raw = bytearray(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(bidm.group(1).encode()).digest()
    key = bytes(b ^ mask[i % 32] for i, b in enumerate(raw))
    saltm = re.search(r'_NX_CUSTOMER_SALT\s*=\s*"([^"]*)"', text)
    if saltm and saltm.group(1):
        cm = hashlib.sha256(b"nx-customer:" + saltm.group(1).encode()).digest()
        key = bytes(b ^ cm[i % 32] for i, b in enumerate(key))

    pack = json.loads(base64.b85decode(m.group(1)).decode("utf-8"))

    def ks(k, n, ln):
        out = bytearray()
        c = 0
        while len(out) < ln:
            out.extend(hashlib.sha256(k + n + c.to_bytes(8, "big")).digest())
            c += 1
        return bytes(out[:ln])

    # LA-1128: the same pack-integrity discipline probe_section_decrypt
    # already enforces.  Without it a truncated or inconsistent pack --
    # duplicate indices, missing sections, a count that does not match the
    # section list -- produced a PARTIAL payload still reported as derived.
    sections = pack.get("sections") or []
    indices = [s.get("i") for s in sections]
    declared = pack.get("count")
    if (declared is None or len(sections) != declared
            or len(set(indices)) != len(indices)
            or sorted(indices) != list(range(declared))):
        return {"probe": "payload_strings", "applicable": True,
                "derived": False,
                "reason": ("inconsistent section pack: count=%r, %d sections, "
                           "%d distinct indices -- a partial payload is not a "
                           "derivation" % (declared, len(sections),
                                           len(set(indices))))}

    joined = bytearray()
    verified = 0
    for sec in sorted(sections, key=lambda s: s["i"]):
        nonce = bytes.fromhex(sec["nonce"])
        sk = hashlib.sha256(b"nx-section-key:" + key
                            + sec["i"].to_bytes(4, "big") + nonce).digest()
        enc = bytes.fromhex(sec["data"])
        tagged = bytes(a ^ b for a, b in zip(enc, ks(sk, nonce, len(enc))))
        tag, part = tagged[:32], tagged[32:]
        if not hmac.compare_digest(
                hmac.new(sk + nonce, part, hashlib.sha256).digest(), tag):
            return {"probe": "payload_strings", "applicable": True,
                    "derived": False,
                    "reason": "HMAC verification failed on section %d"
                              % sec["i"]}
        verified += 1
        joined.extend(part)

    if verified != declared:
        return {"probe": "payload_strings", "applicable": True,
                "derived": False,
                "reason": "only %d/%d sections verified -- partial payload "
                          "is not a derivation" % (verified, declared)}

    data = bytes(joined)
    inner = None
    for fn in (zlib.decompress, bz2.decompress, lzma.decompress):
        try:
            inner, _hit_cap = _bounded_decompress(fn, data[1:])
            break
        except Exception:
            continue
    if inner is None:
        return {"probe": "payload_strings", "applicable": True,
                "derived": True, "payload_strings": []}

    # NO DESERIALISER (deep scan 2026-11-18, CWE-502). This probe exists to
    # find payload identifiers in the decoded stream, and those are plain
    # length-prefixed byte runs -- `marshal.loads` was never needed here.
    # A hostile artefact now influences only which strings are reported.
    strings = extract_strings(inner, min_len=4)
    if not strings:
        strings = [inner.decode("utf-8", "replace")[:4000]]

    # LA-1127: reporting the extracted text itself makes benchmark output a
    # SECONDARY plaintext artifact -- any secret the probe recovers is then
    # sitting in results files, needing the same protection as the original.
    # The measurement is whether extraction is POSSIBLE, which counts,
    # lengths and hashes answer without reproducing content.  Full text is
    # available only under explicit operator opt-in.
    blob = "\n".join(strings)
    import hashlib as _hl
    evidence = {
        "string_count": len(strings),
        "total_bytes": len(blob),
        "longest_string": max((len(s) for s in strings), default=0),
        "content_sha256": _hl.sha256(blob.encode("utf-8", "replace")).hexdigest(),
    }
    result = {"probe": "payload_strings", "applicable": True, "derived": True,
              "extraction_evidence": evidence,
              "content_reproduced": False,
              # transient analysis channel: consumers may read this for
              # needle-hit measurement but MUST strip it before serializing
              # results (run.py does).  It never belongs in output artifacts.
              "_transient_strings": strings}
    import os as _os
    if _os.environ.get("NX_PROBE_REPRODUCE_CONTENT") == "1":
        result["payload_strings"] = strings[:40]
        result["joined_text"] = blob[:8000]
        result["content_reproduced"] = True
    return result
