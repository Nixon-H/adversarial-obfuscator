"""Regression: licence key separation invariant (benchmark finding 2026-12-03).

The openkodo deepseek benchmark lane, given an UNBOUND maximal artifact,
correctly reported that self-keying artifacts are statically decryptable in
principle: every share needed to rebuild the payload key travels inside the
artifact.  That is the documented unbound architecture, not a defect — but it
pins why the deployed configuration must be licence-bound, and it demands a
regression test for the separation property that makes binding meaningful:

  1. the loader template never substitutes raw licence ``key_material`` into
     the artifact — the runtime mask is read from the customer's token file
     at execution time (``_nx_licence_key``), so the artifact alone cannot
     decrypt offline;
  2. token-bound artifacts embed only the token HASH for pinning, never the
     token's key material;
  3. the customer-mask composition is ordered salt → licence mask → operator
     shard exactly as the build-side seal composition, or runtime decryption
     diverges from build-time encryption.
"""
import inspect
import re

from obfuscator.core import pipeline


def _template_src():
    # the loader template is assembled inside the pipeline build path; the
    # substitution map and template text live in module constants/functions.
    src = inspect.getsource(pipeline)
    return src


def test_no_key_material_substitution_exists():
    """The template substitution surface must not include licence key material.

    If a ``{key_material}``-style placeholder ever appears, bound artifacts
    silently revert to self-keying — the exact weakness the benchmark lane
    demonstrated on unbound builds.  Pin the substitution vocabulary.
    """
    src = _template_src()
    # gather every template placeholder the pipeline substitutes
    placeholders = set(re.findall(r'"\{([a-zA-Z_0-9]+)\}"', src))
    assert "key_material" not in placeholders
    assert "licence_key" not in placeholders
    # the pinning substitution is a hash, never the material itself
    assert "licence_token_hash" in placeholders


def test_customer_mask_reads_licence_at_runtime_not_build():
    """``_nx_customer_mask`` must derive the bound mask from the runtime token."""
    src = _template_src()
    i = src.find("def _nx_customer_mask")
    assert i > 0, "customer mask missing from loader template"
    body = src[i:i + 3000]
    # runtime derivation: the mask input comes from _nx_licence_key() —
    # evaluated inside the executing artifact, not baked at build time
    assert "_nx_licence_key()" in body


def test_licence_key_reader_consumes_token_key_material():
    """``_nx_licence_key`` must extract key_material from the token payload —
    proving the material lives in the token file, not the artifact."""
    src = _template_src()
    i = src.find("_km = _pay.get")
    assert i > 0, "licence key reader missing"
    assert 'get("key_material")' in src[i:i + 120]


def test_unbound_mask_is_documented_identity():
    """Unbound artifacts are self-keying BY DESIGN (documented); the identity
    path must remain explicit so the self-keying property is a conscious
    deployment choice, never an accident of wiring."""
    src = _template_src()
    i = src.find("def _nx_customer_mask")
    body = src[i:i + 3000]
    # identity path: empty salt + not licence-bound -> mask input stays empty
    assert "_NX_CUSTOMER_SALT" in body
    assert "_NX_LICENCE_BOUND" in body
