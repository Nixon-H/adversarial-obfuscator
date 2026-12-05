"""LA-155 regression pins: the repositories command must call a provider
method that exists."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_cli_calls_existing_method():
    import inspect
    from obfuscator.cibuild import cli
    src = inspect.getsource(cli.cmd_repositories)
    assert "list_repos(" not in src.replace("list_repositories(", "")
    assert "list_repositories(" in src


def test_providers_implement_the_method():
    from obfuscator.cibuild.providers import CIProvider
    assert hasattr(CIProvider, "list_repositories")
