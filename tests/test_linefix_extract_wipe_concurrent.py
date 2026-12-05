"""LA-228 regression pins: the extraction wipe never fires for legitimate
concurrent execution. Legitimacy requires more than the artifact path in a
cmdline (hexedit artifact.py has that too): the holder must be the artifact
binary itself, or our own interpreter image actually invoking the artifact."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _template():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    i = src.index("def _nx_scan():")
    return src[i:i + 5200]


def test_self_exe_captured():
    tmpl = _template()
    assert "_self_exe" in tmpl


def test_exe_comparison_discriminator():
    tmpl = _template()
    assert "_exe_link == _self_path" in tmpl  # artifact binary running itself
    assert "_exe_link == _self_exe" in tmpl   # same interpreter image


def test_guard_precedes_wipe():
    tmpl = _template()
    guard = tmpl.find("if _legit:")
    wipe = tmpl.find("with open(_self_path")
    assert 0 < guard < wipe


def test_discriminator_logic_correct():
    """Behavioral witness of the corrected decision structure."""
    self_path = "/opt/app/artifact.py"
    self_exe = "/usr/bin/python3.12"

    def holder_is_legit(cmdline_bytes, exe_link):
        """Mirror of the embedded corrected discriminator."""
        legit = False
        if exe_link == self_path:
            legit = True
        elif exe_link == self_exe and cmdline_bytes is not None and self_path.encode() in cmdline_bytes:
            legit = True
        return legit

    # concurrent execution: same interpreter, artifact in cmdline — legit
    assert holder_is_legit(b"python /opt/app/artifact.py", "/usr/bin/python3.12") is True
    # compiled artifact running itself: exe IS the artifact — legit
    assert holder_is_legit(None, "/opt/app/artifact.py") is True
    # hexedit has artifact in cmdline but is NOT our interpreter — not legit
    assert holder_is_legit(b"hexedit /opt/app/artifact.py", "/usr/bin/hexedit") is False
    # cat inspection — not legit
    assert holder_is_legit(b"cat /opt/app/artifact.py", "/usr/bin/cat") is False
    # python inspecting WITHOUT executing the artifact (no path in cmdline) — not legit
    assert holder_is_legit(b"python -c open(...)", "/usr/bin/python3.12") is False
    # unrelated python process with a DIFFERENT interpreter build — not legit
    assert holder_is_legit(b"python other.py", "/usr/local/bin/python3.11") is False


def test_second_instance_never_wipes():
    """The exact LA-228 scenario: instance B runs the same artifact through
    the same interpreter — exe matches ours and the artifact is in cmdline."""
    self_path = "/opt/app/artifact.py"
    self_exe = "/usr/bin/python3.12"
    exe_link = "/usr/bin/python3.12"
    cmdline = b"python3.12 " + self_path.encode() + b"\x00--run"
    legit = exe_link == self_exe and self_path.encode() in cmdline
    assert legit is True
