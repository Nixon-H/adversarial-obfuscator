import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

def _assert_cargo_selected_tests(result):
    """LA-1309: cargo exits 0 even when the filter matches ZERO tests, so a
    renamed or deleted Rust test would leave this wrapper green forever.
    Parse the summary line and require that at least one test actually ran.
    """
    import re as _re
    m = _re.search(r"test result: \w+\. (\d+) passed", result.stdout)
    assert m is not None, (
        "cargo output carries no test-result summary; the harness shape "
        "changed:\n%s" % result.stdout[-500:])
    assert int(m.group(1)) >= 1, (
        "cargo filter matched ZERO tests -- the Rust test this wrapper "
        "exists to run was renamed or deleted:\n%s" % result.stdout[-500:])


class TestROP:
    """ROP-chain tests. The Rust-side implementation was archived as
    dead code in c47e023d -- the live implementation is Python-side
    (irgen.rop_compiler), and the cargo wrappers that pretended to
    run Rust tests matched zero tests (LA-1309) and were removed.
    """

    def test_rop_python_compiler_compile_simple_add(self):
        from irgen.rop_compiler import RopFunctionCompiler
        gadgets = {
            "0x401000": {"address": 0x401000, "signature": "pop rax; ret"},
            "0x401002": {"address": 0x401002, "signature": "pop rdi; ret"},
            "0x401004": {"address": 0x401004, "signature": "add rax, rdi; ret"},
        }
        compiler = RopFunctionCompiler(gadgets)
        ir_func = {
            "name": "@test_add",
            "return_type": "i32",
            "params": [],
            "blocks": [
                {
                    "label": "entry",
                    "instructions": [
                        {"result": "%0", "opcode": "add", "type": "i32",
                         "operands": ["3", "4"]},
                        {"result": "", "opcode": "ret", "void": False,
                         "type": "i32", "value": "%0"},
                    ],
                    "terminator": None,
                }
            ],
        }
        chain = compiler.compile_ir_function(ir_func)
        assert isinstance(chain, list)
        assert len(chain) > 0

    def test_rop_stack_pivot_stub_generation(self):
        from irgen.rop_compiler import RopFunctionCompiler
        compiler = RopFunctionCompiler({})
        chain = [0x401000, 0x42, 0x401002]
        stub = compiler.emit_stack_pivot(chain, 0x7ffff000)
        assert isinstance(stub, bytes)
        assert len(stub) > 0
        assert stub[:2] == bytes([0x48, 0xBC])

    def test_rop_python_encrypt_decrypt_roundtrip(self):
        from irgen.rop_compiler import RopFunctionCompiler
        compiler = RopFunctionCompiler({})
        chain = [0x401000, 0x42, 0x401002]
        key = [0xAB, 0xCD, 0xEF, 0x01, 0x23, 0x45, 0x67, 0x89,
               0xAB, 0xCD, 0xEF, 0x01, 0x23, 0x45, 0x67, 0x89,
               0xAB, 0xCD, 0xEF, 0x01, 0x23, 0x45, 0x67, 0x89,
               0xAB, 0xCD, 0xEF, 0x01, 0x23, 0x45, 0x67, 0x89]
        encrypted = compiler.generate_encrypted_rop_blob(chain, key)
        assert len(encrypted) == len(chain) * 8
        raw = b"".join(v.to_bytes(8, 'little') for v in chain)
        expected = bytes(raw[i] ^ key[i % 32] for i in range(len(raw)))
        assert encrypted == expected

    def test_rop_chain_builder_simple_chain(self):
        from irgen.rop_compiler import RopFunctionCompiler
        gadgets = {
            "0x401000": {"address": 0x401000, "signature": "xor rax, rax; ret"},
            "0x401002": {"address": 0x401002, "signature": "pop rax; ret"},
        }
        compiler = RopFunctionCompiler(gadgets)
        ir_func = {
            "name": "@test_xor",
            "return_type": "i32",
            "params": [],
            "blocks": [
                {
                    "label": "entry",
                    "instructions": [
                        {"result": "%0", "opcode": "xor", "type": "i32",
                         "operands": ["42", "42"]},
                        {"result": "", "opcode": "ret", "void": False,
                         "type": "i32", "value": "%0"},
                    ],
                    "terminator": None,
                }
            ],
        }
        chain = compiler.compile_ir_function(ir_func)
        assert isinstance(chain, list)
        assert len(chain) > 0

    def test_rop_generate_gadget_database_from_binary(self):
        from irgen.rop_compiler import generate_gadget_database
        import os
        test_binary = "/bin/ls"
        if os.path.exists(test_binary):
            db = generate_gadget_database(test_binary)
            assert isinstance(db, dict)

    # test_rop_all_rust_tests_pass was removed on 2026-10-23: runtime/src/rop.rs
    # is archived (it had no call path from init_runtime — see
    # archive/rust-runtime/README.md), so its unit tests went with it. The
    # live ROP compiler is scripts/rop/ (Python), covered by the tests above.
