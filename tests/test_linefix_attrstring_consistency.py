"""LA-250 completion pin: the consistent member-renaming commitment must
cover the attribute-string interface of getattr/setattr/hasattr/delattr.
A setter writing the original name while readers look up the renamed one
is the same AttributeError breakage one level down."""
import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rewrite(source):
    spec = importlib.util.spec_from_file_location(
        "aio_pin", os.path.join(REPO, "ai-obfuscator.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.deobfuscate_offline_ascii(source)


def _roundtrip(source):
    namespace = {}
    exec(compile(_rewrite(source), "<renamed>", "exec"), namespace)
    return namespace["result"]


def test_setattr_string_and_dotted_access_rename_together():
    source = """\
class 类:
    属性 = 5
对象 = 类()
setattr(对象, "属性", 42)
result = 对象.属性
"""
    assert _roundtrip(source) == 42


def test_getattr_string_and_dotted_write_rename_together():
    source = """\
class 类:
    pass
对象 = 类()
对象.属性 = 9
result = getattr(对象, "属性")
"""
    assert _roundtrip(source) == 9


def test_hasattr_string_renames_consistently():
    source = """\
class 类:
    属性 = 5
对象 = 类()
result = hasattr(对象, "属性")
"""
    assert _roundtrip(source) is True


def test_collision_on_unproven_receiver_roundtrips():
    """The pre-existing semantic pin that exposed the gap: a duck-typed
    object whose attribute is both written and read through the
    attribute-string interface must survive the rename."""
    source = """\
import types
class 类:
    属性 = 5
对象 = 类()
外部 = types.SimpleNamespace()
setattr(外部, "属性", 9)
result = (对象.属性, 外部.属性)
"""
    assert _roundtrip(source) == (5, 9)


def test_non_member_attribute_strings_are_untouched():
    """Feature preservation: strings naming NO class member are pure data
    for this transform and must not be rewritten."""
    source = """\
import types
x = types.SimpleNamespace()
setattr(x, "普通", 7)
result = x.普通
"""
    assert _roundtrip(source) == 7
    rewritten = _rewrite(source)
    assert '"普通"' in rewritten or "'普通'" in rewritten
