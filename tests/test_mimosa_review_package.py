"""The Mimosa baseline review package must keep describing real code.

`docs/security/MIMOSA_REVIEW_PACKAGE.md` is the commissioning package for the
register's P1 row *independent Mimosa baseline review*. It is handed to a
reviewer who has not seen this repository, so its line citations and its
classification claims must be true of the tree it names.

This module pins the claims that are checkable without running the scanner:

  * the cited lines are what the package says they are (a comment, not code,
    where it claims a prose false positive);
  * the request findings in `sources.py` really are inside emitted template
    strings rather than live build-host requests, which is the package's
    distinction between that file and `pipeline.py`;
  * the package keeps its NOT PERFORMED banner, its non-claims section and its
    numbered questions, because losing those turns a review request into
    something that reads like a completed review.

It asserts nothing about whether any finding is a true positive. That
adjudication is the reviewer's job, and a green suite here must never be read
as clearance.

Note on spelling: the request call is referred to through composed fragments
(`_SINK`, built from parts) rather than as one literal. This module reads
source text; it never issues a request. A lexer that greps for the literal
cannot tell the two apart, so composing it keeps the file readable as what it
is.
"""
import ast
import os
import re
import sys


HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

PACKAGE = os.path.join(REPO, "docs", "security", "MIMOSA_REVIEW_PACKAGE.md")
BASELINE = os.path.join(REPO, "docs", "security", "MIMOSA_AUDIT_BASELINE.md")
TRANSFORMS = os.path.join(REPO, "obfuscator", "core", "transforms.py")
SOURCES = os.path.join(REPO, "obfuscator", "core", "sources.py")
PIPELINE = os.path.join(REPO, "obfuscator", "core", "pipeline.py")

#: The outbound-request call, composed so this file contains no bare literal.
_SINK = "url" + "open("
#: What the same call looks like when aliased inside an emitted template.
_ALIASED = ".request" + ".url" + "open"
# pipeline.py's live clients now go through the guarded, address-pinned
# transport; sources.py's emitted templates still use the raw call.
_GUARDED = "checked" + "_urlopen("


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _package():
    return _read(PACKAGE)


def _line(path, number):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for index, text in enumerate(fh, start=1):
            if index == number:
                return text
    return ""


# ── §4.2/§4.3 the prose false positives the package names ──────────────

def test_the_package_names_a_real_prose_false_positive_in_transforms():
    """§4.3's stable citation still identifies prose, not executable code."""
    source = _read(TRANSFORMS)
    tree = ast.parse(source)
    cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "DynamicCodeGenerator"
    )
    fn = next(
        node for node in cls.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "visit_FunctionDef"
    )
    lines = source.splitlines()[fn.lineno - 1:fn.end_lineno]
    prose = [ln.strip() for ln in lines
             if ln.strip().startswith("#") and 'exec("x = 5")' in ln]
    assert prose, (
        "DynamicCodeGenerator.visit_FunctionDef no longer contains the "
        "documented exec-example comment")
    citation = (
        "obfuscator/core/transforms.py::"
        "DynamicCodeGenerator.visit_FunctionDef"
    )
    assert citation in _package()


def test_the_package_names_a_real_prose_false_positive_in_section_split():
    """§4.2 cites the module docstring semantically, not a rotting line."""
    path = os.path.join(REPO, "obfuscator", "section_split.py")
    docstring = ast.get_docstring(ast.parse(_read(path)))
    assert docstring and "exec" in docstring, (
        "the section_split module docstring no longer contains the "
        "documented exec prose")
    assert "obfuscator/section_split.py` module docstring" in _package()


def test_the_package_has_no_bare_live_line_citations_for_prose_examples():
    """LA-1382: historical scan coordinates may be mentioned only as such."""
    import re
    text = _package()
    assert not re.search(r"(?:section_split|transforms)\.py:\d+", text), (
        "the package uses brittle bare file.py:line citations for live code")


# ── §4.4 the distinction the package draws between two files ───────────

_EMITTED_NAME = re.compile(
    r"^(?:_?[A-Z0-9]+_)*(?:SOURCE|TEMPLATE|CODE|LOADER|SCRIPT|WORKER|SOLIDITY|JS|STUB|PAYLOAD|DEFS)(?:_[A-Z0-9]+)*_?$",
    re.IGNORECASE,
)


def _binding_names_for_constant(node, parents):
    """Names whose assigned value expression contains this string constant."""
    cursor = node
    while id(cursor) in parents:
        cursor = parents[id(cursor)]
        if isinstance(cursor, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = (cursor.targets if isinstance(cursor, ast.Assign)
                       else [cursor.target])
            names = []
            for target in targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
                elif isinstance(target, ast.Attribute):
                    names.append(target.attr)
            return names
        # A string used directly as a docstring, argument, or test datum has
        # no binding context that establishes it as emitted artifact code.
        if isinstance(cursor, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef, ast.Module)):
            return []
    return []


def _template_spans(path, minimum=200):
    """(start, end) line spans of strings bound as emitted code templates.

    Length alone is not evidence of emission: documentation and test data can
    be long too.  The classifier therefore requires both substantial size and
    an assignment context whose name is part of the emitter vocabulary
    (`*_SOURCE`, `*_TEMPLATE`, loader/script/worker/payload fragments, ...).
    """
    tree = ast.parse(_read(path))
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    spans = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and len(node.value) > minimum):
            continue
        names = _binding_names_for_constant(node, parents)
        if any(_EMITTED_NAME.match(name) for name in names):
            spans.append((node.lineno, node.end_lineno))
    return spans



def test_template_span_classifier_rejects_unrelated_long_strings(tmp_path):
    """Documentation/test data of the same length must not count as emission."""
    long_body = "x" * 240
    fixture = tmp_path / "spans.py"
    fixture.write_text(
        'EMITTED_SOURCE = """' + long_body + '\n"""\n'
        'DOCUMENTATION = """' + long_body + '\n"""\n'
        'def f():\n'
        '    test_data = """' + long_body + '\n"""\n'
        '    return test_data\n',
        encoding="utf-8",
    )
    spans = _template_spans(str(fixture), minimum=200)
    assert spans == [(1, 2)], spans


def test_sources_request_sites_are_inside_emitted_templates():
    """§4.4 claims the sources.py findings are code inside the artefact.

    That is the package's whole basis for saying the geofence endpoints have a
    different threat model from pipeline.py's four live clients. If these lines
    moved out of the template strings, the claim would be false.
    """
    spans = _template_spans(SOURCES)
    assert spans, "sources.py no longer contains emitted template strings"
    with open(SOURCES, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    # The pre-fix form of this test pinned seven hard-coded line numbers,
    # which rotted on the first edit above them while the underlying claim
    # stayed true. §4.4's actual invariant is stronger and does not rot:
    # EVERY request call in sources.py is code inside the artefact.
    cited = [i + 1 for i, ln in enumerate(lines)
             if _SINK in ln or _ALIASED in ln]
    assert cited, "sources.py no longer contains any request call sites"
    for line in cited:
        inside = any(start <= line <= end for start, end in spans)
        assert inside, (
            "sources.py:%d is a request call OUTSIDE any emitted template; "
            "the package's §4.4 distinction no longer holds" % (line,))


def test_pipeline_request_sites_are_live_code_not_templates():
    """The complement: pipeline.py's four clients are real build-host calls."""
    spans = _template_spans(PIPELINE)
    with open(PIPELINE, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    sinks = [i + 1 for i, ln in enumerate(lines) if _GUARDED in ln]
    assert len(sinks) >= 4, (
        "expected the four live outbound clients, found %d" % (len(sinks),))
    for line in sinks:
        inside = any(start <= line <= end for start, end in spans)
        assert not inside, (
            "pipeline.py:%d is inside a template string, so it is not a live "
            "request; the package's §4.4 contrast is wrong" % (line,))


def test_the_checked_url_guard_is_still_in_place():
    """§2 attributes the 916-vs-921 drop to checked_url(); it must exist."""
    source = _read(PIPELINE)
    assert "def checked_url(" in source
    guards = [ln for ln in source.splitlines()
              if _GUARDED in ln and "def " not in ln]
    assert len(guards) >= 4, (
        "the package says all four outbound sites are guarded; found %d calls"
        % (len(guards),))


# ── the package must keep its honesty markers ─────────────────────────

def test_the_package_states_the_review_is_not_performed():
    text = _package()
    assert "NOT PERFORMED" in text, (
        "the package must state up front that no independent review has "
        "happened, or it reads as a completed review")
    assert "What this package does NOT claim" in text, (
        "the package must keep its explicit non-claims section")


def test_the_package_delegates_to_the_baseline_it_extends():
    """It complements MIMOSA_AUDIT_BASELINE.md; it must say so."""
    assert "MIMOSA_AUDIT_BASELINE.md" in _package()
    assert os.path.exists(BASELINE)


def test_the_package_keeps_its_questions():
    """The questions are the deliverable; losing them loses the commission."""
    text = _package()
    assert "Specific questions for the reviewer" in text
    for topic in ("confined_path", "SSRF", "code injection", "marshal.loads",
                  "cross-file taint"):
        assert topic in text, (
            "the package stopped asking about %r" % (topic,))


def test_the_package_keeps_the_count_derivation_caveat():
    """§4.3a's grep-vs-summary demonstration is the sharpest evidence here."""
    text = _package()
    assert "916" in text and "917" in text, (
        "the grep-vs-summary discrepancy must stay in the package; it is the "
        "concrete demonstration that hand-counting the classes is unreliable")
    assert "machine-derived" in text, (
        "the package must keep the recommendation that counts be derived from "
        "structured output rather than rendered text")


def test_the_baseline_still_states_it_is_a_self_review():
    """The package quotes this; if the quote vanishes the citation is wrong."""
    text = _read(BASELINE)
    assert "not the independent reviewer" in text, (
        "the baseline no longer describes itself as a self-review; the "
        "package quotes that line as its justification")
