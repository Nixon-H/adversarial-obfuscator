"""LA-256 regression pin: bare `--validate` must mean NON-FATAL validation
per the documented CLI contract ("'fail' also aborts"); only the explicit
'fail' value may set validate_fail."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts import build as build_mod  # noqa: E402


class _Opts:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def _namespaced(**kw):
    base = dict(skip=None, exclude=None, audit=None, research=None,
                package=None, transforms=None, validate=None, access=None)
    base.update(kw)
    return build_mod._apply_build_namespaces(_Opts(**base))


def test_bare_validate_is_non_fatal():
    """argparse const for the bare form must not be the fatal spelling."""
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    line = next(ln for ln in src.splitlines()
                if '"--validate"' in ln and "const=" in ln)
    assert 'const="fail"' not in line, \
        "bare --validate must not silently mean fail-strict validation"


def test_bare_spelling_resolves_non_fatal():
    # the value argparse now produces for the bare form
    opts = _namespaced(validate="true")
    assert opts.validate is True
    assert opts.validate_fail is False


def test_explicit_fail_is_fatal():
    opts = _namespaced(validate="fail")
    assert opts.validate is True
    assert opts.validate_fail is True


def test_explicit_boolean_negation_accepted():
    for spelling in ("false", "no", "0"):
        opts = _namespaced(validate=spelling)
        assert opts.validate is False
        assert opts.validate_fail is False


def test_garbage_value_still_refused():
    with pytest.raises(SystemExit):
        _namespaced(validate="2")


def test_package_all_still_fatal_validates():
    """Feature preservation: --package all deliberately pulls in
    fail-strict validation; that is independent of the bare-form fix."""
    opts = _namespaced(package=["all"])
    assert opts.validate is True
    assert opts.validate_fail is True
