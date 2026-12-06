"""LA-069 regression pins: the runtime manifest must never carry the
build seed in cleartext — it is the root of runtime key derivation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import hashlib
import json

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_generate_manifest():
    """Load runtime/gen_manifest.py hermetically, by file path.

    The product's loader-test infrastructure mutates sys.path in dozens
    of places (emitted loaders, build harnesses, cwd insertions), so no
    test can rely on ambient import resolution: once any path entry makes
    `runtime` resolve to scripts/runtime (a real regular package), the
    namespace lookup never reaches the repo-root runtime/ directory and
    the import fails depending on which tests ran first in the session.
    Loading by explicit path removes the ordering dependency entirely."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "nx_gen_manifest", os.path.join(REPO, "runtime", "gen_manifest.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.generate_manifest


def test_generated_manifest_has_no_cleartext_seed():
    generate_manifest = _load_generate_manifest()
    seed = "ab" * 32
    m = generate_manifest(build_seed=seed)
    assert "build_seed" not in m
    assert seed not in json.dumps(m)


def test_fingerprint_is_one_way_and_verifiable():
    generate_manifest = _load_generate_manifest()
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
