"""LA-401/402 regression pins: client operates without the server object;
fragment decryption is authenticated."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.distributed.remote_unlock import (  # noqa: E402
    RemoteUnlockClient, RemoteUnlockServer,
    encrypt_fragment_payload, open_fragment_payload)


# ---- LA-401 ----

def test_client_connects_without_server_object():
    server = RemoteUnlockServer(token_ttl=5.0)
    port = server.start()
    try:
        # a client on "another host": only the configuration values,
        # never the server object
        client = RemoteUnlockClient(
            enrollment_token=server.enrollment_token,
            transport_key=server.transport_key)
        client.connect("127.0.0.1", port)  # no server argument
        token = client.request_unlock(7)
        assert token is not None
        assert token.fragment_id == 7
    finally:
        server.stop()


def test_connect_without_any_config_fails_before_network():
    client = RemoteUnlockClient()
    client._enrollment_token = None
    client._transport_key = None
    with pytest.raises(ValueError, match="transport configuration"):
        client.connect("127.0.0.1", 1)  # never reaches the network


def test_server_object_still_works_as_convenience():
    server = RemoteUnlockServer(token_ttl=5.0)
    port = server.start()
    try:
        client = RemoteUnlockClient()
        client.connect("127.0.0.1", port, server)
        assert client.request_unlock(3) is not None
    finally:
        server.stop()


def test_env_configures_independent_client(monkeypatch):
    monkeypatch.setenv("NIXON_REMOTE_UNLOCK_ENROLL", "enroll-secret")
    monkeypatch.setenv("NIXON_REMOTE_UNLOCK_TRANSPORT", "transport-secret")
    client = RemoteUnlockClient()
    assert client._enrollment_token == b"enroll-secret"
    assert client._transport_key == b"transport-secret"


# ---- LA-402 ----

def _client_with_token():
    server = RemoteUnlockServer(token_ttl=30.0)
    client = RemoteUnlockClient()
    client.bind_server(server)
    token = client.request_unlock(0)
    assert token is not None
    key = client.derive_key(0, token)
    client.request_unlock = lambda fragment_id: token
    return client, key


def test_roundtrip_authenticated():
    client, key = _client_with_token()
    blob = encrypt_fragment_payload(key, b"real fragment")
    assert client.unlock_fragment(0, blob) == b"real fragment"


def test_tampered_ciphertext_returns_none_not_garbage():
    client, key = _client_with_token()
    blob = bytearray(encrypt_fragment_payload(key, b"real fragment"))
    blob[-1] ^= 0x01
    assert client.unlock_fragment(0, bytes(blob)) is None


def test_wrong_key_returns_none_not_garbage():
    client, key = _client_with_token()
    blob = encrypt_fragment_payload(os.urandom(32), b"real fragment")
    assert client.unlock_fragment(0, blob) is None


def test_open_rejects_short_blob():
    with pytest.raises(ValueError):
        open_fragment_payload(os.urandom(32), b"\x00" * 10)


def test_no_unauthenticated_xor_remains():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed",
                            "remote_unlock.py")).read()
    body = src.split("def unlock_fragment", 1)[1]
    assert "keystream" not in body
