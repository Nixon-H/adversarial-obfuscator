"""LA-207 regression pins: admin_call refuses to transmit the admin
credential over any non-HTTPS channel — before the request is built."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_http_refused():
    from obfuscator.cloudflare_remote import admin_call, RemoteError
    try:
        admin_call("http://evil.example.com/admin", "list", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "cust")
        raise AssertionError("http accepted")
    except RemoteError as exc:
        assert "https" in str(exc)


def test_schemeless_refused():
    from obfuscator.cloudflare_remote import admin_call, RemoteError
    try:
        admin_call("worker.example.com/admin", "list", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "cust")
        raise AssertionError("schemeless accepted")
    except RemoteError:
        pass


def test_ftp_refused():
    from obfuscator.cloudflare_remote import admin_call, RemoteError
    try:
        admin_call("ftp://x/admin", "list", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "cust")
        raise AssertionError("ftp accepted")
    except RemoteError:
        pass


def test_uppercase_https_passes_scheme_gate():
    """HTTPS (any case) must pass the scheme gate itself — network failure
    after the gate is fine, the refusal must not fire."""
    from obfuscator.cloudflare_remote import admin_call, RemoteError
    try:
        admin_call("HTTPS://example.invalid/admin", "list", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "cust")
    except RemoteError as exc:
        # network-layer failure is expected for .invalid; the scheme
        # refusal message must NOT be what we get
        assert "non-TLS" not in str(exc) and "must be https" not in str(exc)
