"""LA-350 regression pins: the fail-closed E2E check must treat only
selection-returns-None or SelectionError-taxonomy raises as closed
behavior — arbitrary implementation exceptions are test failures."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

E2E = os.path.join(os.path.dirname(__file__), "..", "scripts", "ci",
                   "e2e_protected_app.py")


def test_broad_exception_no_longer_recorded_as_success():
    src = open(E2E).read()
    # the defect shape: any exception -> closed = True
    assert "except Exception:" not in src or "closed = True  #" not in src
    # specifically the old unconditional success branch must be gone
    assert "closed = True  # taxonomy errors are fail-closed behavior" not in src


def test_non_taxonomy_exception_is_failure_shape():
    src = open(E2E).read()
    assert "closed = False" in src
    assert "non-taxonomy exception" in src


def test_taxonomy_covers_full_selection_error_hierarchy():
    """Behavioral witness: the check keys on SelectionError, so every
    documented taxonomy error (not just NativeUnavailable) counts as
    fail-closed, and nothing else does."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from obfuscator.cibuild import selection
    for name in ("NativeUnavailable", "NativeIncompatible", "NativeCorrupted",
                 "RemoteBuildUnavailable", "AuthenticationFailure",
                 "CIWorkflowFailure", "ArtifactDownloadError"):
        assert issubclass(getattr(selection, name), selection.SelectionError), name
    # and implementation bugs are NOT in the taxonomy
    assert not issubclass(TypeError, selection.SelectionError)
    assert not issubclass(AttributeError, selection.SelectionError)


def test_selection_contract_simulation():
    """Simulate the check logic: None and taxonomy raises are closed,
    arbitrary raises are not."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from obfuscator.cibuild import selection

    def check(fn):
        try:
            sel = fn()
            return sel is None
        except selection.SelectionError:
            return True
        except Exception:
            return False

    assert check(lambda: None) is True
    assert check(lambda: object()) is False  # a binary was selected!
    def _raise_tax():
        raise selection.NativeUnavailable("nope")
    assert check(_raise_tax) is True
    def _raise_bug():
        raise TypeError("corrupted implementation")
    assert check(_raise_bug) is False  # LA-350: not fail-closed evidence
