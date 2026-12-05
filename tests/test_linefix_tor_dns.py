"""LA-204 regression pins: Tor mode never rewrites the API base URL to a
DoH-resolved bare IP (TLS-incompatible, and redundant — socks5h already
resolves at the exit node)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_no_resolve_doh_remnant():
    from obfuscator.core.utils import GitHubBuildFarm
    assert not hasattr(GitHubBuildFarm, "_resolve_doh")


def test_tor_mode_keeps_hostname_base_url():
    import inspect
    from obfuscator.core.utils import GitHubBuildFarm
    src = inspect.getsource(GitHubBuildFarm.__init__)
    assert "_resolve_doh" not in src
    assert "socks5h" in src


def test_proxies_use_socks5h():
    from obfuscator.core.utils import tor_proxies
    proxies = tor_proxies("127.0.0.1:9050")
    assert proxies["https"].startswith("socks5h://"), proxies
    assert proxies["http"].startswith("socks5h://"), proxies
