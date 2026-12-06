"""LA-240 regression pin: the farm AST-parity payload must be written through
the module's secure-temp helper (random O_EXCL name, mode 0600, system temp
dir), not to a fixed predictable name beside the operator source."""
import os
import stat

import pytest


def _pipeline_src():
    return open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core",
        "pipeline.py")).read()


def test_fixed_predictable_name_write_shape_is_gone():
    src = _pipeline_src()
    # The vulnerable shape: the temp path derived deterministically from the
    # source directory and written with a plain open(..., "w").  (The
    # explanatory comment in pipeline.py quotes the old filename in prose,
    # so this asserts the code SHAPE is gone, not the string.)
    assert '_farm_tmp = os.path.join(' not in src
    farm_section = src.split("AST layer applied (local parity)", 1)[0]
    assert 'with open(_farm_tmp, "w",' not in farm_section


def test_secure_temp_helper_used_for_farm_payload():
    src = _pipeline_src()
    assert "secure_write_temp" in src
    assert 'prefix="nx_farm_payload_"' in src


def test_secure_write_temp_behavioural_witness(tmp_path, monkeypatch):
    """Witness the properties the fix relies on: distinct unpredictable
    names, mode 0600, content integrity, and no symlink following."""
    from obfuscator.secure_temp import secure_write_temp
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    import tempfile
    # force re-resolution of TMPDIR (monkeypatch restores the original)
    monkeypatch.setattr(tempfile, "tempdir", None)
    p1 = p2 = None
    try:
        p1 = secure_write_temp(b"payload-one", suffix=".py",
                               prefix="nx_farm_payload_")
        p2 = secure_write_temp(b"payload-two", suffix=".py",
                               prefix="nx_farm_payload_")
        # random unique names in the temp dir, not beside any source
        assert p1 != p2
        assert os.path.dirname(p1) == str(tmp_path)
        assert os.path.basename(p1).startswith("nx_farm_payload_")
        # mode 0600 and correct content
        mode = stat.S_IMODE(os.stat(p1).st_mode)
        assert mode == 0o600, oct(mode)
        with open(p1, "rb") as fh:
            assert fh.read() == b"payload-one"
        # not a symlink and refuses to clobber: a planted symlink at a
        # guessed path can never be followed because names are random and
        # creation is O_EXCL -- demonstrate O_EXCL semantics directly.
        victim = tmp_path / "victim.txt"
        victim.write_text("precious")
        link = tmp_path / "nx_farm_payload_planted.py"
        os.symlink(str(victim), str(link))
        fdflags = os.O_EXCL | os.O_CREAT | os.O_WRONLY
        with pytest.raises(FileExistsError):
            os.open(str(link), fdflags, 0o600)
        assert victim.read_text() == "precious"
    finally:
        for p in (p1, p2):
            if p:
                try:
                    os.unlink(p)
                except OSError:
                    pass
