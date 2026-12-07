"""Build-driver fatal-error visibility regression tests."""

def test_log_error_is_counted(capsys):
    import scripts.common as common
    old = common.ERROR_COUNT
    try:
        common.ERROR_COUNT = 0
        common.log("ERROR", "forced phase failure")
        assert common.ERROR_COUNT == 1
        common.log("DONE", "not an error")
        assert common.ERROR_COUNT == 1
    finally:
        common.ERROR_COUNT = old
    assert "forced phase failure" in capsys.readouterr().out



def test_error_gate_raises_system_exit_only_when_errors_exist(capsys):
    """LA-1257 executable polarity check for the build driver's terminal gate."""
    import scripts.common as common
    old = common.ERROR_COUNT
    try:
        common.ERROR_COUNT = 0
        common.refuse_success_after_phase_errors()  # negative control: no exception
        common.ERROR_COUNT = 2
        try:
            common.refuse_success_after_phase_errors()
        except SystemExit as exc:
            assert exc.code == 1
        else:
            raise AssertionError("error gate did not fail the build")
    finally:
        common.ERROR_COUNT = old
    assert "2 phase error(s)" in capsys.readouterr().out

def test_build_driver_refuses_success_after_phase_errors():
    src = open("scripts/build.py", encoding="utf-8").read()
    assert "_scripts_common.ERROR_COUNT = 0" in src
    assert "refuse_success_after_phase_errors()" in src
    assert "refusing successful exit" in open("scripts/common.py", encoding="utf-8").read()
    assert "raise SystemExit(1)" in open("scripts/common.py", encoding="utf-8").read()
    final = src.index('log("DONE", "Pipeline complete")')
    assert src.index("refuse_success_after_phase_errors()") < final
