"""LA-1078: no broad secret-key injection into container environments.

docker-compose threaded MASTER_KEY into the builder and tester service
environments, exposing a master key to every child process, crash dump
and diagnostic env print in the lane -- while nothing in those lanes
consumed it (per-build keys are generated inside the pipeline, and the
artifact signing keys are scoped to the exact signing invocation).
The compose file must not put any key material into service-wide
environment blocks.
"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPOSE = os.path.join(ROOT, "docker-compose.yml")

# Names that are key material or seed material: never in a service-wide env.
SECRET_ENV_NAMES = (
    "MASTER_KEY",
    "NIXON_SIGN_KEY",
    "NIXON_ARTIFACT_KEY_HEX",
    "NIXON_ARTIFACT_ED25519_KEY",
    "OPAQUE_SEED",
    "STATE_SEED",
)


def _service_envs():
    with open(COMPOSE, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    out = {}
    for name, svc in (doc.get("services") or {}).items():
        env = svc.get("environment") or []
        if isinstance(env, dict):
            keys = list(env)
        else:
            keys = [str(e).split("=", 1)[0] for e in env]
        out[name] = keys
    return out


def test_no_secret_keys_in_any_service_environment():
    for svc, keys in _service_envs().items():
        for secret in SECRET_ENV_NAMES:
            assert secret not in keys, \
                f"{svc} injects {secret} service-wide -- LA-1078"


def test_compose_file_valid_and_services_present():
    envs = _service_envs()
    assert "builder" in envs and "tester" in envs, \
        "the compose lane must still provide both services"


def test_signing_key_scoping_documented():
    src = open(COMPOSE, encoding="utf-8").read()
    assert "secrets:" in src or "signing invocation" in src, \
        "the scoping rule must be documented where operators will read it"
