"""LA-247 regression pins: genuine deobfuscation (resembling the ORIGINAL
source, not the obfuscated artifact) must escalate, while copy-paste and
truly unrelated output must still be rejected."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from adversarial_loop import is_genuine_deobfuscation

_OBFUSCATED = "\n".join(
    "з%d = lambda x: x ^ %d" % (i, i * 7) for i in range(30))

# a plausible clean original source: defs, imports, assignments, lambdas
_SOURCE = "\n".join([
    "import base64",
    "from typing import Any",
    "def decode_blob(data):",
    "    raw = base64.b64decode(data)",
    "    return raw",
    "def compute_key(x, y):",
    "    mixer = lambda a, b: a ^ b",
    "    value = mixer(x, y)",
    "    return value",
    "def main():",
    "    key = compute_key(1, 2)",
    "    blob = decode_blob(key)",
    "    return blob",
])


def test_genuine_deobfuscation_escalates():
    # the deobfuscated output resembles the original source -- and shares
    # almost nothing with the mangled artifact.  Pre-fix this was rejected
    # as "unrelated" exactly because it succeeded.
    result = {"deobfuscated": _SOURCE}
    assert is_genuine_deobfuscation(result, _OBFUSCATED, _SOURCE)


def test_copy_paste_still_rejected():
    result = {"deobfuscated": _OBFUSCATED}
    assert not is_genuine_deobfuscation(result, _OBFUSCATED, _SOURCE)


def test_unrelated_output_still_rejected():
    unrelated = "\n".join(
        "def weather_report_%d():\n    temp = %d\n    scale = lambda t: t\n    import os\n    return temp" % (i, i)
        for i in range(6))
    result = {"deobfuscated": unrelated}
    assert not is_genuine_deobfuscation(result, _OBFUSCATED, _SOURCE)
