"""Optional local-EVM dependencies must be exact and hash-locked."""
import ast
from pathlib import Path


def test_requirements_evm_exact_pins_and_hash_lock():
    req = Path("requirements-evm.txt").read_text(encoding="utf-8")
    lock = Path("requirements-evm.lock").read_text(encoding="utf-8")
    direct = [line.strip() for line in req.splitlines()
              if line.strip() and not line.lstrip().startswith("#")]
    assert direct == [
        "eth-tester==0.14.0b1",
        "py-evm==0.12.1b1",
        "py-solc-x==2.1.0",
    ]
    for package in direct:
        name, version = package.split("==", 1)
        assert f"{name}=={version}" in lock
    assert "--generate-hashes" in lock
    assert lock.count("--hash=sha256:") >= 100
    records = []
    current = ""
    for line in lock.splitlines():
        if not line or line.startswith("#"):
            continue
        if not line.startswith(" "):
            if current:
                records.append(current)
            current = line.strip()
        else:
            current += " " + line.strip()
    if current:
        records.append(current)
    bad = [line for line in records if "==" in line and "--hash=sha256:" not in line]
    assert bad == []


def test_real_evm_tests_are_dependency_gated():
    src = Path("tests/test_chain_real_evm.py").read_text(encoding="utf-8")
    tree = ast.parse(src)

    # LA-1501 made the dependency boundary more precise than module-level
    # importorskip: transport-policy and emitted-helper tests must still run
    # without py-evm, while every test whose name enters the real EVM lane is
    # individually skip-gated.  A module-level importorskip would incorrectly
    # skip that dependency-independent fail-closed coverage too.
    assert "EVM_DEPS_AVAILABLE = True" in src
    assert "EVM_DEPS_AVAILABLE = False" in src
    assert "except ImportError" in src
    assert "requires_evm = pytest.mark.skipif(" in src
    assert "not EVM_DEPS_AVAILABLE" in src

    def dotted_name(node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = dotted_name(node.value)
            return (base + "." if base else "") + node.attr
        if isinstance(node, ast.Call):
            return dotted_name(node.func)
        return ""

    module_scope_importorskips = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for node in ast.walk(stmt):
            if isinstance(node, ast.Call) and dotted_name(node.func).endswith("importorskip"):
                module_scope_importorskips.append(node.lineno)
    assert module_scope_importorskips == []

    real_evm_tests = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_real_evm")
    ]
    assert len(real_evm_tests) >= 5
    for node in real_evm_tests:
        decorators = {dotted_name(dec) for dec in node.decorator_list}
        assert "requires_evm" in decorators, (
            "%s reaches the optional py-evm lane without its dependency gate"
            % node.name)

    dependency_independent = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in {
            "test_rpc_transport_policy_is_enforced_without_evm_dependencies",
            "test_emitted_loader_helper_is_available_without_evm_dependencies",
        }
    ]
    assert len(dependency_independent) == 2
    for node in dependency_independent:
        decorators = {dotted_name(dec) for dec in node.decorator_list}
        assert "requires_evm" not in decorators

    assert "ERC721_SOURCE" in src
    assert "transferFrom(address,address,uint256)" in src
    assert "licence chain owner mismatch" in src
    assert "non-canonical ABI address word" in src
