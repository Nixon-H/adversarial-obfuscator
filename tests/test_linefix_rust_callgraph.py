"""LA-792/793 regression pins: tree-sitter extraction, no comment/string/test false evidence."""
import sys

sys.path.insert(0, ".")
from scripts.reachability import rust_callgraph as cg


def test_la792_string_braces_do_not_break_blocks():
    evil = (
        "pub mod realmod;\n"
        "pub fn init_runtime() {\n"
        "    let s = \" } { }{ \";\n"
        "    if config.enable_x {\n"
        "        realmod::go();\n"
        "    }\n"
        "}\n"
    )
    assert "realmod" in cg.reachable_modules(evil)


def test_la792_comment_refs_not_counted():
    src = (
        "pub mod realmod;\n"
        "pub fn init_runtime() {\n"
        "    // realmod::commented();\n"
        "}\n"
    )
    assert "realmod" not in cg.reachable_modules(src)


def test_la792_use_alias_references_count():
    src = (
        "pub mod realmod;\n"
        "use realmod::go;\n"
        "pub fn init_runtime() {\n"
        "    go();\n"
        "}\n"
    )
    assert "realmod" in cg.reachable_modules(src)


def test_la793_comment_enablement_not_counted():
    assert cg.flags_set_true_elsewhere("// enable_x: true\n") == set()


def test_la793_test_cfg_enablement_not_counted():
    src = (
        "#[cfg(test)]\n"
        "mod tests {\n"
        "    fn setup() {\n"
        "        let c = RuntimeConfig { enable_x: true };\n"
        "    }\n"
        "}\n"
    )
    assert cg.flags_set_true_elsewhere(src) == set()


def test_la793_real_enablement_counts():
    src = (
        "fn configure() {\n"
        "    let c = RuntimeConfig { enable_x: true, ..Default::default() };\n"
        "}\n"
    )
    assert "enable_x" in cg.flags_set_true_elsewhere(src)


def test_la792_crate_paths_resolve():
    src = (
        "pub mod realmod;\n"
        "pub fn init_runtime() {\n"
        "    crate::realmod::go();\n"
        "}\n"
    )
    assert "realmod" in cg.reachable_modules(src)
