"""LA-035/036 regression pins: function matching must accept valid LLVM
identifiers; body scanning must not count braces in strings/comments."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_dotted_function_names_matched():
    """LA-035: @compute.v2 is a valid LLVM name that silently escaped
    instrumentation under the \\w+-only pattern."""
    from irgen.port_entangle import _FUNC_PATTERN
    m = _FUNC_PATTERN.search('define i32 @compute.v2(i32 %x) {\nentry:\n  ret i32 %x\n}\n')
    assert m is not None and m.group(2) == 'compute.v2'


def test_quoted_function_names_matched():
    from irgen.port_entangle import _FUNC_PATTERN
    m = _FUNC_PATTERN.search('define i32 @"weird.name$"(i32 %x) {\nentry:\n  ret i32 %x\n}\n')
    assert m is not None and m.group(2) == '"weird.name$"'


def test_dollar_dash_names_matched():
    from irgen.port_entangle import _FUNC_PATTERN
    m = _FUNC_PATTERN.search('define i32 @llvm.ssa-copy$v1-2() {\nentry:\n  ret i32 0\n}\n')
    assert m is not None


def test_plain_names_unchanged():
    """Feature preservation."""
    from irgen.port_entangle import _FUNC_PATTERN
    assert _FUNC_PATTERN.search('define i32 @plain() {\nentry:\n  ret i32 0\n}\n').group(2) == 'plain'


def test_brace_in_string_constant_not_structural():
    """LA-036: a } inside an LLVM string constant must not close the body."""
    from irgen.port_entangle import _function_body_span
    text = ('define void @f() {\n'
            '  %s = private unnamed_addr constant [4 x i8] c"a}bc"\n'
            '  ret void\n}\n'
            'define void @g() { ret void }')
    start = text.index('{') + 1
    s, e = _function_body_span(text, start)
    assert text[e] == '}'
    assert e == text.index('\n}\n') + 1


def test_brace_in_comment_not_structural():
    from irgen.port_entangle import _function_body_span
    text = 'define void @f() {\n  ; comment with } brace\n  ret void\n}\ntrailing'
    start = text.index('{') + 1
    s, e = _function_body_span(text, start)
    assert text[e] == '}' and text[e + 1] == '\n'


def test_escaped_quote_in_string_not_terminating():
    """LLVM \\XX escapes inside strings must not end the string early."""
    from irgen.port_entangle import _function_body_span
    # \22 is an escaped quote byte — the string continues after it
    text = 'define void @f() {\n  %s = constant [6 x i8] c"a\\22}bc\\00"\n  ret void\n}\nx'
    start = text.index('{') + 1
    s, e = _function_body_span(text, start)
    assert text[e] == '}' and text[e + 1] == '\n'


def test_normal_body_span_unchanged():
    """Feature preservation: simple bodies span exactly as before."""
    from irgen.port_entangle import _function_body_span
    text = 'define void @f() {\nentry:\n  ret void\n}\n'
    start = text.index('{') + 1
    s, e = _function_body_span(text, start)
    assert text[start:e].strip().endswith('ret void')
