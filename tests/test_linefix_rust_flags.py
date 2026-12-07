"""LA-793 regression pins: flag-enablement tree-sitter honesty."""
import sys

sys.path.insert(0, ".")
from scripts.reachability.rust_callgraph import flags_set_true_elsewhere

LIB = """
fn init() {
    let cfg = RuntimeConfig { enable_feature_x: true, ..Default::default() };
}
#[cfg(test)]
mod tests {
    fn t() {
        let cfg = RuntimeConfig { enable_test_only_flag: true };
    }
}
impl Default for RuntimeConfig {
    fn default() -> Self {
        RuntimeConfig { enable_default_flag: true }
    }
}
"""


def test_la793_real_init_counted():
    assert "enable_feature_x" in flags_set_true_elsewhere(LIB)


def test_la793_test_only_excluded():
    assert "enable_test_only_flag" not in flags_set_true_elsewhere(LIB)


def test_la793_default_impl_excluded():
    assert "enable_default_flag" not in flags_set_true_elsewhere(LIB)


def test_la793_comment_mentions_never_count():
    lib = "// enable_comment_only: true\nfn init() { let x = 1; }\n"
    assert "enable_comment_only" not in flags_set_true_elsewhere(lib)
