"""LA-264 regression pin: in-product remediation guidance must name
--verify spellings the parser actually accepts.  A skip message pointing
at `self-audit`/`independent-audit` sends the operator to an
'unknown name' rejection — guidance that cannot be followed."""
import re

import pytest


def _src():
    return open("scripts/build.py", encoding="utf-8").read()


def _catalog_keys(src):
    cat_block = src.split("_VERIFY_CATALOG = ", 1)[1].split("}", 1)[0]
    return set(re.findall(r"'([a-z0-9-]+)':\s*'[a-z_]+'", cat_block))


def test_every_verify_spelling_in_messages_is_accepted():
    src = _src()
    keys = _catalog_keys(src)
    used = set(re.findall(r"use --verify ([a-z0-9-]+)", src))
    missing = sorted(used - keys)
    assert not missing, (
        "skip messages reference --verify spellings the parser rejects: "
        + ", ".join(missing))


def test_the_two_audited_spellings_are_correct():
    src = _src()
    assert "--verify self-check" in src
    assert "--verify independent-review" in src
    # the rejected spellings must not reappear in guidance
    assert "--verify self-audit" not in src
    assert "--verify independent-audit" not in src


def test_rejected_spelling_actually_raises():
    """Witness the defect mechanism: the parser really does reject the
    spellings the old messages quoted."""
    import sys
    sys.path.insert(0, "scripts")
    import build as build_mod

    class _O:
        pass

    opts = _O()
    opts.verify = ["self-audit"]
    for attr, val in dict(skip=None, exclude=None, audit=None,
                          research=None, package=None, transforms=None,
                          access=None).items():
        setattr(opts, attr, val)
    with pytest.raises(SystemExit, match="unknown name"):
        build_mod._apply_build_namespaces(opts)
