"""Every emitted source block must be valid Python.

The loader is assembled from dozens of `*_SOURCE` templates in
``obfuscator/core/sources.py``.  Each is a string with ``{PLACEHOLDER}``
names that are substituted at build time.  A template whose indentation is
wrong still renders — it just renders into code that does not parse, and
the artifact dies at import with a SyntaxError.

That is not hypothetical: ``ANTMAN_SOURCE`` had an ``except`` clause at
the wrong indent level, so the *pipeline* loader
(``obfuscator/core/pipeline.py::build_project``) emitted a file that
could not be parsed at all.  Nothing caught it because no test rendered a
template and parsed the result.

This test renders each template (placeholders -> dummy identifiers) and
parses it.
"""
import ast
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import obfuscator.core.sources as sources
from obfuscator.core.sources import apply_vars

#: Placeholders that are not plain identifiers (f-string braces, dict
#: literals, numeric formats).  They are neutralised before parsing.
_DUMMY = "_nx_dummy_"

#: Placeholders that expand to whole statements rather than an identifier.
#: They sit at column 0 in the template and the build renders them empty when
#: the gate is disabled, so the test does the same -- substituting an
#: identifier there would leave a bare name at column 0 in the middle of an
#: indented block and the parse would fail on the test's own scaffolding.
_BLOCK_PLACEHOLDERS = (
    "blockchain_gate_code", "key_shard_gate_code", "geofence_gate_code",
)


def _render(text):
    """Substitute placeholders position-aware.

    LA-1298: uniform `_nx_dummy_` substitution misrepresented expansion
    shapes -- a placeholder expanding to a STATEMENT BLOCK (line-initial
    position) became an invalid bare-name expression statement or
    concatenated garbage, while one expanding to an argument LIST inside
    parentheses became a single-identifier call that can hide arity
    errors.  Position-aware substitution: line-initial placeholders
    expand to a statement (`pass`), all others to an identifier.  Still
    an approximation -- documented rather than hidden."""
    text = apply_vars(text)
    for _name in _BLOCK_PLACEHOLDERS:
        text = text.replace("{%s}" % _name, "")
    # str.format-style escapes first, then any remaining {name}.
    text = text.replace("{{", "{").replace("}}", "}")

    def _sub(m):
        # line-initial (only whitespace before it on the line): statement slot
        line_start = text.rfind("\n", 0, m.start()) + 1
        prefix = text[line_start:m.start()]
        if prefix.strip() == "":
            return "pass"
        return _DUMMY

    # re.sub with a function needs positions; do it manually.  A
    # line-initial placeholder is a STATEMENT slot only when bracket depth
    # is zero at its position -- continuation lines inside a parenthesized
    # call are expression positions regardless of indentation.
    out = []
    pos = 0
    depth = 0
    for m in re.finditer(r"\{[^{}]*\}", text):
        chunk = text[pos:m.start()]
        depth += chunk.count("(") + chunk.count("[") + chunk.count("{") \
                 - chunk.count(")") - chunk.count("]") - chunk.count("}")
        out.append(chunk)
        line_start = text.rfind("\n", 0, m.start()) + 1
        prefix = text[line_start:m.start()]
        # statement slot requires: line-initial, zero bracket depth, AND no
        # trailing continuation (.method, (call, operators) -- those mean
        # the placeholder is an object expression, not a block.
        # first non-space character decides: a placeholder followed by = or
        # a continuation operator is a name/expression, not a block.
        rest = text[m.end():m.end() + 8]
        first = rest.lstrip()[:1]
        if (prefix.strip() == "" and depth == 0
                and first not in ".([+-*/%@&|^=,<>"):
            out.append("pass")
        else:
            out.append(_DUMMY)
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _is_cython(text):
    """True for Cython/C source blocks, which are not Python."""
    return ("cimport " in text) or ("cdef " in text) or ("#include <" in text)


def _source_constants():
    names = [n for n in dir(sources)
             if n.endswith("_SOURCE") or n.endswith("_SOURCE_BODY")]
    # Guard against a vacuous zero-parameter parametrization and against the
    # security-critical templates disappearing silently.  New templates do not
    # need to update this test; removing one of these load-bearing ones does.
    required = {
        "ANTMAN_SOURCE",
        "INTEGRITY_CHECK_SOURCE",
        "KEY_SHARD_SOURCE",
        "LOADER_HEAD",
        "LOADER_BODY",
    }
    present = set(names) | {"LOADER_HEAD", "LOADER_BODY"}
    missing = required - present
    assert not missing, "required emitted-source templates missing: %s" % sorted(missing)
    assert len(names) >= 90, "only %d source templates discovered" % len(names)
    return sorted(names)


@pytest.mark.parametrize("name", _source_constants())
def test_emitted_source_block_parses(name):
    block = getattr(sources, name)
    if not isinstance(block, str):
        pytest.skip("%s is not a string" % (name,))
    if _is_cython(block):
        pytest.skip("%s is a Cython/C block, not Python" % (name,))
    rendered = _render(block)
    try:
        ast.parse(rendered)
    except SyntaxError as exc:
        pytest.fail("%s renders to invalid Python: %s (line %s)\n%s"
                    % (name, exc.msg, exc.lineno, _excerpt(rendered, exc.lineno)))


def _excerpt(text, lineno, span=3):
    lines = text.splitlines()
    lo = max(0, (lineno or 1) - span - 1)
    hi = min(len(lines), lo + span * 2 + 1)
    return "\n".join("    %4d | %s" % (i + 1, lines[i])
                     for i in range(lo, hi))


def test_loader_body_renders_to_valid_python():
    """The two loader templates must render into parseable code."""
    from obfuscator.core.sources import LOADER_BODY, LOADER_HEAD
    for name, block in (("LOADER_HEAD", LOADER_HEAD), ("LOADER_BODY", LOADER_BODY)):
        rendered = _render(block)
        try:
            ast.parse(rendered)
        except SyntaxError as exc:
            pytest.fail("%s renders to invalid Python: %s (line %s)\n%s"
                        % (name, exc.msg, exc.lineno,
                           _excerpt(rendered, exc.lineno)))
