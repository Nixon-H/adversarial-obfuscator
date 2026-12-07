"""Pins MIMOSA-INTAKE-002: keystream reuse when a seed repeats under one key.

Found by the maintainer on 2026-11-23 while attacking the v3 construction just
written. `split_sealed` derives section nonces deterministically from
`nonce_seed`, so two packs built with the same key AND the same seed reuse the
keystream and the XOR of their ciphertexts reveals the XOR of their plaintexts.

Severity is `low` because the shipped call path derives the key and the nonce
seed from the same per-build input, so a colliding nonce implies a colliding
key. That argument is ASSERTED here rather than asserted in prose: the last
test in this module reconstructs the shipped derivation and checks it.

The row stays OPEN because the fix is a nonce-derivation change (wire format)
and belongs with the independent review already examining this construction.
"""
import hashlib
import os
import sys


HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from obfuscator.section_split import split_sealed  # noqa: E402

KEY = b"\x11" * 32
FILED = os.path.join(REPO, "docs", "security", "REVIEW_FINDINGS_FILED.md")


def test_seed_reuse_under_one_key_is_a_two_time_pad():
    """MIMOSA-INTAKE-002's core claim, measured.

    The tag does NOT save us: it differs between the two packs because the
    contexts differ, so the 32-byte prefix is noise while the body is a clean
    plaintext XOR. That distinction is the whole finding -- someone could
    reasonably assume "the tag protects it" and be wrong.
    """
    a = split_sealed(b"A" * 16, sections=4, key=KEY, nonce_seed=b"reused")
    b = split_sealed(b"B" * 16, sections=4, key=KEY, nonce_seed=b"reused")

    # Preconditions: same key, same nonces, same pack id.
    assert a["key_hint"] == b["key_hint"], "precondition: one session key"
    assert a["pack_nonce"] == b["pack_nonce"], (
        "the pack identity is also seed-derived, so it collides too")
    assert a["sections"][0]["nonce"] == b["sections"][0]["nonce"]

    ct_a = bytes.fromhex(a["sections"][0]["data"])
    ct_b = bytes.fromhex(b["sections"][0]["data"])
    xor = bytes(p ^ q for p, q in zip(ct_a, ct_b))

    # Section 0 holds 4 plaintext bytes; they are the trailing 4 of the body.
    expected_plain_xor = bytes(p ^ q for p, q in zip(b"AAAA", b"BBBB"))
    assert xor[-4:] == expected_plain_xor, (
        "the trailing bytes are not a plaintext XOR; the finding's mechanism "
        "has changed and the row needs rewriting")
    # And the prefix is the TAG difference, not plaintext.
    assert xor[:32] != expected_plain_xor * 8, (
        "the tag prefix should NOT cancel; if it does, the finding is worse "
        "than reported because the body would be recoverable from offset 0")


def test_a_different_seed_does_not_collide():
    """The hazard needs the seed to repeat -- it is not a general weakness."""
    a = split_sealed(b"A" * 16, sections=4, key=KEY, nonce_seed=b"one")
    b = split_sealed(b"B" * 16, sections=4, key=KEY, nonce_seed=b"two")
    assert a["sections"][0]["nonce"] != b["sections"][0]["nonce"]
    assert a["pack_nonce"] != b["pack_nonce"]


def test_the_default_path_uses_urandom_not_a_derived_nonce():
    """No seed means fresh randomness; two packs must not share nonces."""
    a = split_sealed(b"A" * 16, sections=4, key=KEY)
    b = split_sealed(b"A" * 16, sections=4, key=KEY)
    assert a["pack_nonce"] != b["pack_nonce"], (
        "two unseeded builds shared a pack nonce -- the default path is not "
        "random, which is a far more serious defect than the seeded one")
    assert a["sections"][0]["nonce"] != b["sections"][0]["nonce"]


def test_the_shipped_derivation_collision_parameters():
    """The severity argument, pinned as what it actually is.

    MIMOSA-INTAKE-002 is graded `low` because honesty.pipeline derives the
    honey pack's KEY from build_id where build_id = f(seed). LA-1310: the
    old version of this test sampled five inputs and claimed that as
    evidence collisions cannot happen -- five samples prove nothing about
    collision freedom. What CAN be pinned honestly:

    * the collision-resistance parameters: build_id is 128 bits of a
      SHA-256 digest (birthday bound ~2**64) and the key is the full
      256-bit HMAC-SHA256 output -- the severity grading rests on these
      widths, so a narrowing of either is the regression that matters;
    * the implementation actually depends on its inputs: distinct seeds
      produce distinct keys across a few hundred samples (a constant or
      input-ignoring derivation fails this outright);
    * determinism: the same input reproduces the same pair.
    """
    def shipped_ids(section_pack_val):
        from obfuscator.honeypayload import decoy_key

        seed = hashlib.sha256(section_pack_val.encode("utf-8")).digest()
        build_id = seed[:16].hex()
        key = decoy_key(build_id, "test-only-honey-secret")
        return seed, build_id, key

    # Collision WIDTH pins -- the actual substance of the severity grading.
    seed, build_id, key = shipped_ids("pack-width")
    assert len(build_id) == 32, (  # 16 bytes hex-encoded = 128 bits
        "build_id narrowed below 128 bits; the collision-resistance "
        "reasoning in the severity grading no longer holds")
    assert len(key) == 32, (
        "decoy key narrowed below 256 bits; severity grading invalid")

    # Input-dependence pins across enough samples that a constant or
    # truncated-width derivation cannot pass by luck: 512 distinct keys
    # from distinct inputs. This is an implementation regression oracle,
    # NOT a collision-resistance proof -- collision freedom is a
    # probabilistic property of the widths pinned above.
    keys = {shipped_ids("pack-%d" % i)[2] for i in range(512)}
    assert len(keys) == 512, (
        "distinct seeds produced colliding keys at a sample size where "
        "even a weakly input-dependent HMAC cannot collide; the "
        "derivation is broken or input-independent")
    ids = {shipped_ids("pack-%d" % i)[1] for i in range(512)}
    assert len(ids) == 512, (
        "distinct seeds produced colliding build_ids at a sample size "
        "where a correct SHA-256 truncation cannot collide; the build-id "
        "derivation is broken")

    # Key depends on the operator secret, not only the public build id.
    from obfuscator.honeypayload import decoy_key
    k1 = decoy_key(build_id, "test-only-honey-secret")
    k2 = decoy_key(build_id, "a-different-test-secret")
    assert k1 != k2, "decoy key ignores the operator secret"

    # Reproducibility: the same input gives the same pair -- the property
    # nonce_seed exists to provide.
    assert shipped_ids("pack-0")[1:] == shipped_ids("pack-0")[1:]


def test_the_row_is_filed_with_the_fields_and_stays_open():
    with open(FILED, encoding="utf-8") as fh:
        text = fh.read()
    assert "MIMOSA-INTAKE-002" in text
    for field in ("package:", "reviewer:", "received:", "severity:", "claim:",
                  "evidence:", "reproducible:", "affects:",
                  "maintainer-response:", "resolution:", "reviewed-by:"):
        assert field in text, "the row is missing the %r field" % (field,)
    assert "OPEN" in text, (
        "the fix is a wire-format change deferred to the independent review; "
        "the row must not read as resolved")
    assert "self-reported" in text
    assert "NOBODY" in text, (
        "the row must record that no independent reviewer has seen it")
