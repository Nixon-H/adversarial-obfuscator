import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.survivability import SurvivabilityIndex, SurvivabilityResult


WATERMARKED = """# watermark: nx_test
def main():
    x = __watermark__
    return x
"""

CFG_SRC = """def func_a():
    x = 1
    if x > 0:
        return 1
    return 0
"""


class TestSurvivabilityIndexExtended:
    """
    TestSurvivabilityIndexExtended
    
    Positive test cases for survivabilityindexextended.
    """
    def test_watermark_survival(self):
        index = SurvivabilityIndex()
        # LA-1280/LA-509: the pre-fix pins expected 0.6 for comment/identifier
        # text patterns -- they pinned the fabrication LA-509 eliminated.
        # Post-fix semantics: survival requires structural payload slots
        # carrying coherent encoded content; comments and bare references
        # are not evidence.
        structural = ('_nx_wm_a1b2 = "aGVsbG8td29ybGQtd2F0ZXJtYXJrLXBheWxvYWQ"\n'
                      '__watermark__ = "c2Vjb25kLXNsb3QtcGF5bG9hZC1lbmNvZGVk"\n')
        assert index.measure_watermark_survival(structural) == 1.0
        # the WATERMARKED fixture carries only a comment and a bare name
        # reference -- no payload slots, so honest survival is zero.
        assert index.measure_watermark_survival(WATERMARKED) == 0.0
        assert index.measure_watermark_survival("def main():\n    return 1\n") == 0.0

    def test_vm_recovery(self):
        index = SurvivabilityIndex()
        # LA-1280/LA-510: name-novelty pins measured nothing.  Post-fix the
        # measurement is structural dispatch recoverability: a literal
        # opcode->handler table is trivially recoverable (0.0); computed
        # dispatch through runtime-derived indices resists (1.0); bare
        # opcode names without any dispatch structure are not evidence (0.0).
        static_table = ("OP_ADD = 1\nOP_SUB = 2\nOP_MUL = 3\n"
                        "DISPATCH = {OP_ADD: lambda a, b: a + b,\n"
                        "            OP_SUB: lambda a, b: a - b,\n"
                        "            OP_MUL: lambda a, b: a * b}\n")
        computed = ("import os\n"
                    "opcode_seed = int.from_bytes(os.urandom(4), 'little')\n"
                    "def dispatch(op, a, b):\n"
                    "    idx = (op ^ opcode_seed) % 3\n"
                    "    handlers = [lambda a, b: a + b, lambda a, b: a - b, lambda a, b: a * b]\n"
                    "    return handlers[idx](a, b)\n")
        assert index.measure_vm_opcode_recovery(static_table) == 0.0
        assert index.measure_vm_opcode_recovery(computed) == 1.0
        assert index.measure_vm_opcode_recovery("OP_X1 = 1\nOP_X2 = 2\n") == 0.0
        assert index.measure_vm_opcode_recovery("no opcode table here") == 0.0

    def test_cfg_reconstruction(self):
        index = SurvivabilityIndex()
        # The plain fixture is fully reconstructible, so resistance is zero;
        # an input with no measurable blocks must fail closed to zero rather
        # than receiving a neutral score.
        assert index.measure_cfg_reconstruction(CFG_SRC) == 0.0
        assert index.measure_cfg_reconstruction("") == 0.0

    def test_fragment_isolation(self):
        index = SurvivabilityIndex()
        # LA-1280/LA-511: textual `frag_start_N` markers measured nothing.
        # Post-fix isolation is structural: real `_frag*` definitions whose
        # bodies do not reference sibling fragments.
        isolated = ("def _frag_alpha():\n    return 1\n"
                    "def _frag_beta():\n    return 2\n"
                    "def _frag_gamma():\n    return 3\n")
        assert index.measure_fragment_isolation(isolated) == 1.0
        assert index.measure_fragment_isolation("def main(): pass") == 0.0

    def test_combined_index(self):
        index = SurvivabilityIndex()
        result = index.measure(WATERMARKED, {'layers': {'watermark': True, 'vm_opcode': False, 'cfg': False, 'fragment': False}})
        assert isinstance(result, SurvivabilityResult)
        assert result.active_layers == ["watermark"]
        # WATERMARKED is comment-only: no structural payload slots survive,
        # so the honest combined index over the watermark layer is zero.
        assert result.watermark_survival == 0.0
        assert result.combined_index == 0.0

    def test_combined_all_layers(self):
        index = SurvivabilityIndex()
        result = index.measure("test")
        assert isinstance(result, SurvivabilityResult)
        assert 0.0 <= result.combined_index <= 1.0

    def test_no_active_layers_zero(self):
        index = SurvivabilityIndex()
        result = index.measure("test", {'layers': {'watermark': False, 'vm_opcode': False, 'cfg': False, 'fragment': False}})
        assert result.combined_index == 0.0
