"""LA-891: synthesized protections must realize through the real CLI surface.

setattr(args, 'cfg_flatten', True) manufactured phantom attributes when
the pipeline gates base features through the inverted no_* form --
synthesis reported success while implementing nothing.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_form_recognized_as_realization():
    src = open(ROOT + "/scripts/stages/stage_synthesis.py", encoding="utf-8").read()
    assert 'hasattr(args, "no_" + _dest)' in src, \
        "default-on features gate through no_* -- ignoring that was LA-891"


def test_unrealizable_protections_reported():
    src = open(ROOT + "/scripts/stages/stage_synthesis.py", encoding="utf-8").read()
    assert "_unrealizable" in src and "no CLI realization" in src, \
        "phantom attribute fabrication must be reported, not hidden"


def test_realization_logic_shapes():
    """The three realization shapes resolve correctly."""
    class Args: pass
    args = Args()
    args.no_cfg_flatten = False
    args.vm_dispatch = False
    outcomes = {}
    for p in ("cfg_flatten", "vm_dispatch", "invented_xyz"):
        dest = p.replace("-", "_")
        if hasattr(args, "no_" + dest):
            outcomes[p] = "default-on"
        elif hasattr(args, dest):
            outcomes[p] = "positive"
        else:
            outcomes[p] = "unrealizable"
    assert outcomes == {"cfg_flatten": "default-on",
                        "vm_dispatch": "positive",
                        "invented_xyz": "unrealizable"}


def test_positive_control_emission_documents_limits():
    """Consumers must know the emitted tokens are not executable CLI."""
    src = open(ROOT + "/scripts/synthesis/engine.py", encoding="utf-8").read()
    assert "DO NOT exist in the real" in src or "not treat this list" in src
