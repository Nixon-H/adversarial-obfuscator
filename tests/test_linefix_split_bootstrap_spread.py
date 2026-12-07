"""LA-1579 pins: fragment line-spread is cosmetic; extraction is measured.

The security-relevant property introduced by LA-1577 is representation
independence: neither the XOR-share half nor the Shamir-carried mask alone is
key material.  The older line-distance test was not evidence of extraction
resistance.  These pins measure both sides honestly: the independent-half
property holds, while a static analyst can still collect every assignment
from the same artifact in one regex pass.
"""

import ast
import base64
import hashlib
import inspect
import re
from pathlib import Path

import obfuscator.split_bootstrap as split_bootstrap
from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.key_emit import derive_effective_key
from obfuscator.split_bootstrap import recover_bootstrap_key

_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))
_BUILD_ID = "la1579-spread-pin"
_ASSIGNMENT_RE = re.compile(
    r'^(_BLOB_S0|_BLOB_S1|_NX_SB_HEAD|_NX_SB_TRAIL|_NX_SB_THIRD) = "([^"]+)"',
    re.MULTILINE,
)


def _split_loader():
    return generate_hybrid_loader_script(
        dict(_BLANKS), b"", _RAW_KEY.hex(),
        build_id=_BUILD_ID, split_bootstrap=True)[0]


def _parts(loader):
    assignments = dict(_ASSIGNMENT_RE.findall(loader))
    expected = {"_BLOB_S0", "_BLOB_S1", "_NX_SB_HEAD", "_NX_SB_TRAIL", "_NX_SB_THIRD"}
    assert set(assignments) == expected
    share_half = bytes(
        a ^ b for a, b in zip(
            base64.b64decode(assignments["_BLOB_S0"]),
            base64.b64decode(assignments["_BLOB_S1"]),
        )
    )
    mask = recover_bootstrap_key([
        assignments["_NX_SB_HEAD"],
        assignments["_NX_SB_TRAIL"],
        assignments["_NX_SB_THIRD"],
    ], 2)
    return share_half, mask


def test_single_static_pass_collects_everything_needed_for_the_raw_key():
    """Boundary measurement: line spacing inside one artifact is not separation.

    This test intentionally records the current limitation. If a future
    deployment architecture externalizes a share, the failure of this test is
    the signal to re-measure and upgrade the documented boundary rather than
    silently keep the old claim.
    """
    share_half, mask = _parts(_split_loader())
    recovered = bytes(a ^ b for a, b in zip(share_half, mask))
    assert recovered == _RAW_KEY, (
        "the one-pass static extraction model no longer reconstructs the key; "
        "re-measure the split-bootstrap boundary before changing the documentation")


def test_independent_representations_remain_the_achievable_property():
    """Positive control: either representation alone is not key material."""
    share_half, mask = _parts(_split_loader())
    effective = derive_effective_key(_RAW_KEY, _BUILD_ID)
    assert share_half != _RAW_KEY
    assert share_half != effective
    public_salt = hashlib.sha256(_BUILD_ID.encode()).digest()
    salted_share_half = bytes(
        value ^ public_salt[index % len(public_salt)]
        for index, value in enumerate(share_half)
    )
    assert salted_share_half != effective
    assert mask != _RAW_KEY
    assert mask != effective


def test_implementation_and_user_docs_call_spacing_cosmetic():
    module_doc = re.sub(
        r"\s+", " ", inspect.getdoc(split_bootstrap) or "")
    assert "cosmetic layout spacing" in module_doc
    assert "single regex pass" in module_doc
    assert "no meaningful spatial separation" in module_doc

    user_doc = re.sub(
        r"\s+", " ", Path("docs/SECURITY_FEATURES.md").read_text(encoding="utf-8"))
    assert "cosmetic layout noise" in user_doc
    assert "single regex pass can collect all five literals" in user_doc
    assert "no meaningful spatial separation" in user_doc
    assert "True threshold secrecy would require externalizing at least one share" in user_doc


def test_spread_test_is_explicitly_not_security_evidence():
    """The retained line-gap test is a layout invariant, not a security witness."""
    path = Path("tests/test_split_bootstrap.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    candidates = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "test_fragment_spread_positions_are_layout_noise_not_security_evidence"
    ]
    assert len(candidates) == 1, "the cosmetic spread test was renamed or removed"
    docstring = ast.get_docstring(candidates[0]) or ""
    assert "not an extraction-resistance claim" in docstring
    assert "do not provide meaningful spatial separation" in docstring
