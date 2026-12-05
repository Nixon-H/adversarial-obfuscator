"""LA-186 regression pins: non-escaping instance proof must be alias-sound."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _qualifies(src, name="rec"):
    from obfuscator.internal_rename import _local_instance_names
    return name in _local_instance_names(ast.parse(src))


def test_plain_method_calls_still_qualify():
    """Feature preserved: the documented qualifying pattern must survive."""
    assert _qualifies("""
class InventoryReconciler:
    def reconcile(self, sku, n): pass
def main():
    rec = InventoryReconciler("u", "t")
    rec.reconcile("SKU-1", 40)
""")


def test_plain_alias_blocks():
    """The core LA-186 gap: aliasing copies the reference into a name the
    proof cannot track — the object may reach external code."""
    assert not _qualifies("""
class C:
    def m(self): pass
def main():
    rec = C()
    alias = rec
    alias.m()
""")


def test_dict_value_smuggling_blocks():
    assert not _qualifies("""
class C:
    def m(self): pass
def main():
    rec = C()
    d = {"k": rec}
    rec.m()
""")


def test_call_argument_still_blocks():
    assert not _qualifies("""
class C:
    def m(self): pass
def main():
    rec = C()
    print(rec)
    rec.m()
""")


def test_bound_method_value_blocks():
    """`x = rec.method` — a bound method carries the instance with it."""
    assert not _qualifies("""
class C:
    def m(self): pass
def main():
    rec = C()
    x = rec.m
    rec.m()
""")
