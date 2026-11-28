"""Licence-chain transport policy: local simulation allowed, production HTTPS.

The on-chain licence check needs a node. Production must speak HTTPS, because a
plaintext RPC endpoint would let a network attacker rewrite the `eth_call`
result and the ownership check would mean nothing.

But a local chain speaks PLAIN HTTP (Anvil: http://127.0.0.1:8545), and the
previous rule was literally `rpc_url.startswith("https://")`. That made the
entire on-chain path untestable without spending real gas -- so it went
unbenchmarked, and the benchmark requirement ("simulate the chain locally")
could not be met at all.

The fix admits plain HTTP ONLY for a loopback LITERAL. These tests pin both
directions, because a policy that only gets tested in the permissive direction
is how an SSRF-shaped hole gets introduced.
"""
import io
import json
import os
import sys
import urllib.request as urllib_request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from obfuscator.licensing import chain_owner_of  # noqa: E402

ADDR = "0x" + "ab" * 20


def _rpc_response(result):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.close()
            return False

    return Response(json.dumps(
        {"jsonrpc": "2.0", "id": 1, "result": result}
    ).encode("utf-8"))


def _owner_word():
    return "0x" + "0" * 24 + "cd" * 20


# ── the loopback policy, tested through the real entry point ──────────────

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8545",
    "http://127.0.0.5:8545",
    "http://127.1.2.3:8545",
    "http://[::1]:8545",
])
def test_loopback_http_is_accepted_for_simulation(url, monkeypatch):
    """Loopback literals must reach the RPC layer, not be refused on scheme.

    The assertion is about the TRANSPORT POLICY, not about whether a node
    happens to be listening. The gate must pass both ways:

      * no node running -> the call fails with a connection error, which
        proves the policy admitted it (a policy refusal raises ValueError with
        a different message);
      * a node running (a developer's local chain, or the benchmark stub) ->
        the call succeeds or fails on the node's answer, which also proves the
        policy admitted it.

    An earlier version asserted the call must FAIL, and broke the moment a
    local stub was running -- an assumption about the environment dressed up as
    a policy test.
    """
    # Hermetic transport double: reaching urlopen proves that the transport
    # policy admitted the loopback URL. No live node or network state is
    # involved, so this cannot pass merely because nobody is listening.
    requested = []

    def fake_urlopen(req, timeout):
        requested.append((req.full_url, timeout))
        return _rpc_response(_owner_word())

    monkeypatch.setattr(urllib_request, "urlopen", fake_urlopen)
    assert chain_owner_of(url, ADDR, 1) == "0x" + "cd" * 20
    assert requested == [(url, 20)]


@pytest.mark.parametrize("url", [
    "http://ethereum-rpc.publicnode.com",
    "http://10.0.0.1:8545",
    "http://192.168.1.1:8545",
    "http://172.16.0.1:8545",
    "http://localhost:8545",
    "http://127.evil.com",
    "http://127.0.0.1.example.com",
    "http://evil.com/127.0.0.1",
    "http://[::1].evil.com:8545",
    "ftp://example.com",
    "file:///etc/passwd",
])
def test_non_loopback_plain_http_is_refused(url):
    """Everything that is not a loopback literal must still be refused.

    `localhost` is included deliberately: it resolves through the resolver and
    can point anywhere, whereas 127.0.0.0/8 and ::1 are checked as literals.
    `127.evil.com` and `127.0.0.1.example.com` are included because a
    string-prefix test would pass them.
    """
    with pytest.raises(ValueError) as exc:
        chain_owner_of(url, ADDR, 1)
    assert "must use HTTPS" in str(exc.value), (
        "%r was refused for the wrong reason: %s" % (url, exc.value))


def test_https_is_always_accepted(monkeypatch):
    """HTTPS must never be refused on transport grounds."""
    url = "https://ethereum-rpc.publicnode.com"
    requested = []

    class Opener:
        def open(self, req, timeout):
            requested.append((req.full_url, timeout))
            return _rpc_response(_owner_word())

    monkeypatch.setattr(urllib_request, "build_opener", lambda *_h: Opener())
    assert chain_owner_of(url, ADDR, 1) == "0x" + "cd" * 20
    assert requested == [(url, 20)]


def test_a_bad_contract_address_is_still_refused():
    with pytest.raises(ValueError) as exc:
        chain_owner_of("http://127.0.0.1:8545", "0xdeadbeef", 1)
    assert "20-byte hex address" in str(exc.value)
