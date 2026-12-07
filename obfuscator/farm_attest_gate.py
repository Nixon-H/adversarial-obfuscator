"""§7.9 farm-attestation gate: the controller-side orchestration.

The verification DECISIONS live in :mod:`obfuscator.runner_attest` (a pure
module by design).  This module owns the orchestration the pipeline
controller performs around them: scanning the downloaded-artifact directory,
pairing every native blob with its per-artifact ``runner-attestation-*.json``
record, recomputing the hardening verdict from the downloaded bytes, and
aggregating problems into the fail-closed gate verdict.

The logic was extracted verbatim from the inline controller block in
``obfuscator/core/pipeline.py`` because inline extraction was the only way
the controller could be EXECUTED against forged, missing and mismatched
attestation fixtures (LA-1485): the pre-extraction tests pinned source
substrings and statement ordering in pipeline.py, so a broken integration
passed as long as the expected text survived.
"""
from __future__ import annotations

import json
import os
import sys

from obfuscator import native_harden as _ra_nh
from obfuscator.build_manifest import _sha256_file as _ra_sha
from obfuscator.runner_attest import verify as _ra_verify

#: Native-blob suffixes the farm produces, exactly as the controller matched.
BLOB_SUFFIXES = (".so", ".pyd", ".dylib")

#: Mach-O magic values the controller recognises for independent verdicts.
_MACHO_MAGICS = (
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
)


def load_attestation_docs(blob_dir):
    """Parse every runner-attestation-*.json in the download directory.

    An unparseable record is kept as None rather than skipped: the verifier
    treats it as "no attestation", which is the fail-closed reading -- a
    runner whose record does not parse has attested to nothing.
    """
    docs = {}
    for name in os.listdir(blob_dir):
        if name.startswith("runner-attestation-") and name.endswith(".json"):
            try:
                with open(os.path.join(blob_dir, name), encoding="utf-8") as rf:
                    docs[name] = json.load(rf)
            except Exception:
                docs[name] = None
    return docs


def independent_hardening_verdict(blob_path):
    """Recompute the platform hardening verdict from the object bytes.

    Returns None when the object is neither PE nor Mach-O -- the Linux ELF
    case, where there is no independent ground truth and the attestation's
    own claim is the fallback exactly as the inline controller did.
    """
    try:
        blob_bytes = open(blob_path, "rb").read()
        if blob_bytes[:2] == b"MZ":
            return _ra_nh.check(_ra_nh.verify_pe_bytes(blob_bytes), sys.platform)
        if blob_bytes[:4] in _MACHO_MAGICS:
            return _ra_nh.check(_ra_nh.verify_macho_bytes(blob_bytes), sys.platform)
    except Exception:
        return None
    return None


def collect_farm_attestation_problems(blob_dir, expected_upload_sha):
    """Verify every downloaded blob against its runner attestation.

    ``expected_upload_sha`` is the digest of the exact bytes the controller
    uploaded to the farm.  Returns ``{"ok", "problems", "doc_count"}``; a
    missing, unparseable or mismatched attestation is always a problem,
    never a pass.
    """
    docs = load_attestation_docs(blob_dir)
    downloaded = []
    for name in sorted(os.listdir(blob_dir)):
        if name.endswith(BLOB_SUFFIXES):
            downloaded.append((name, _ra_sha(os.path.join(blob_dir, name))))
    problems = []
    for name, have_hash in downloaded:
        doc = docs.get("runner-attestation-" + name + ".json")
        ind = independent_hardening_verdict(os.path.join(blob_dir, name))
        one = _ra_verify(
            doc, expected_upload_sha, [(name, have_hash)],
            require_artifacts=True,
            independent_verdict=ind,
            # §3: the platform header check must PASS, not merely be
            # present -- the evidence is a gate, not a log line.
            require_hardening=True,
        )
        problems.extend(name + ": " + problem for problem in one["problems"])
    return {"ok": not problems, "problems": problems, "doc_count": len(docs)}


def enforce_farm_attestation(blob_dir, expected_upload_sha):
    """The fail-closed gate form: raise SystemExit on any problem.

    Verification errors are not pass conditions either -- they propagate as
    exceptions, which the controller converts into the same refusal rather
    than a silent pass.
    """
    res = collect_farm_attestation_problems(blob_dir, expected_upload_sha)
    if not res["ok"]:
        raise SystemExit(
            "farm runner attestation failed; unverified farm output is refused"
        )
    return res
