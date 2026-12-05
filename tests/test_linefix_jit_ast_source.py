"""LA-225 regression pins: JIT-AST encryption protects the source itself, not
the ast.dump debug representation — decrypt-then-compile reconstructs the
original program exactly and executes its real semantics."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _jit_class():
    import obfuscator.core.sources as S
    src = S.JIT_AST_SOURCE
    for k, v in {
        "{JIT_AST_CLS}": "JIT",
        "{METHOD_ENCRYPT_AST}": "encrypt_ast",
        "{METHOD_JIT_COMPILE}": "jit_compile",
        "{METHOD_EXEC_JIT}": "exec_jit",
    }.items():
        src = src.replace(k, v)
    for mangled, plain in [
        ("_nixon_アスト추상구문트리", "ast"),
        ("_nixon_ハッシュ해시", "hashlib"),
        ("_nixon_ガベージ가비지", "gc"),
        ("_nixon_シークレット시크릿", "secrets"),
    ]:
        src = src.replace(mangled, plain)
    src = "import ast, hashlib, gc, secrets\n" + src
    ns = {}
    exec(compile(src, "<j>", "exec"), ns)
    return ns["JIT"]


def test_encrypt_compile_roundtrip():
    jit = _jit_class()(b"k" * 16)
    enc = jit.encrypt_ast("result = 6 * 7\n")
    code = jit.jit_compile(enc, randomize_names=False)
    assert code is not None
    ns = {}
    exec(code, ns)
    assert ns["result"] == 42


def test_control_flow_survives():
    jit = _jit_class()(b"k" * 16)
    prog = "def f(n):\n    t = 0\n    for i in range(n):\n        t += i * 2\n    return t\nanswer = f(10)\n"
    code = jit.jit_compile(jit.encrypt_ast(prog), randomize_names=False)
    ns = {}
    exec(code, ns)
    assert ns["answer"] == 90


def test_randomized_exec_preserves_semantics():
    jit = _jit_class()(b"k" * 16)
    out = jit.exec_jit(jit.encrypt_ast("result = 6 * 7\n"))
    assert out is not None
    assert 42 in out.values()


def test_payload_actually_encrypted():
    jit = _jit_class()(b"k" * 16)
    enc = jit.encrypt_ast("result = 6 * 7\n")
    assert b"result" not in enc


def test_invalid_source_fails_closed():
    jit = _jit_class()(b"k" * 16)
    assert jit.encrypt_ast("def broken(:") is None


def test_no_debug_dump_slicing_remains():
    import obfuscator.core.sources as S
    # the functional defect: slicing constructor fragments out of dump text
    assert 'Module(body=' not in S.JIT_AST_SOURCE
    assert 'split("Module' not in S.JIT_AST_SOURCE
    # the encrypt payload is the source itself now
    assert 'source_code.encode' in S.JIT_AST_SOURCE
