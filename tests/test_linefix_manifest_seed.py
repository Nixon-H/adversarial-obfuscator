"""LA-069 regression pins: the runtime manifest must never carry the
build seed in cleartext — it is the root of runtime key derivation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import hashlib
import json

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_generated_manifest_has_no_cleartext_seed():
    from runtime.gen_manifest import generate_manifest
    seed = "ab" * 32
    m = generate_manifest(build_seed=seed)
    assert "build_seed" not in m
    assert seed not in json.dumps(m)


def test_fingerprint_is_one_way_and_verifiable():
    from runtime.gen_manifest import generate_manifest
    seed = "cd" * 32
    m = generate_manifest(build_seed=seed)
    assert m["build_seed_sha256"] == hashlib.sha256(seed.encode()).hexdigest()
    # different seed → different fingerprint (operators can distinguish builds)
    m2 = generate_manifest(build_seed="ef" * 32)
    assert m2["build_seed_sha256"] != m["build_seed_sha256"]


def test_checked_in_manifest_carries_no_seed():
    data = json.load(open(os.path.join(REPO, "runtime", "manifest.json")))
    assert "build_seed" not in data
    assert "build_seed_sha256" in data
