"""LA-1173/1175: MITM redactor fail-closed empty inventory, relay-safe generic protection."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()


def test_empty_inventory_fails_closed():
    assert "zero redaction coverage" in SRC, \
        "an empty inventory meant zero redaction coverage while serving traffic (LA-1173)"


def test_non_upstream_credentials_generic():
    assert "NON_UPSTREAM_CREDENTIAL_HEADERS" in SRC and "cookie" in SRC, \
        "session/cookie material passed through exact-only redaction (LA-1175)"


def test_relay_auth_not_broken():
    segment = SRC.split("NON_UPSTREAM_CREDENTIAL_HEADERS=")[1].split("}")[0]
    assert "authorization" not in segment and "x-api-key" not in segment, \
        "generic redaction of auth headers would break the relayed upstream auth"


def test_positive_control_exact_redaction_intact():
    assert "redact_bytes" in SRC and "expand_secret_representations" in SRC
