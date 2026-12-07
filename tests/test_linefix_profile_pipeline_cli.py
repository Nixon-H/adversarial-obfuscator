"""LA-771 regression pins: documented profiler --output option really works."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scripts.profile_pipeline as profile_pipeline  # noqa: E402


def test_output_option_parses_documented_form():
    args = profile_pipeline._parse_args(["--output", "profile.stats"])
    assert args.output == "profile.stats"


def test_output_default_is_not_literal_flag():
    args = profile_pipeline._parse_args([])
    assert args.output == profile_pipeline.DEFAULT_OUTPUT
    assert args.output != "--output"


def test_main_writes_requested_output_not_literal_flag(tmp_path, monkeypatch):
    target = tmp_path / "profile.stats"
    monkeypatch.chdir(tmp_path)

    def fake_profile_run(_statement, output_path):
        assert output_path == str(target)
        with open(output_path, "w", encoding="utf-8") as handle:
            handle.write("fake profile")

    class FakeStats:
        def __init__(self, path):
            assert path == str(target)

        def sort_stats(self, _key):
            return self

        def print_stats(self, _count):
            return None

    monkeypatch.setattr(profile_pipeline.cProfile, "run", fake_profile_run)
    monkeypatch.setattr(profile_pipeline.pstats, "Stats", FakeStats)
    monkeypatch.setattr(profile_pipeline, "run", lambda: None)

    assert profile_pipeline.main(["--output", str(target)]) == 0
    assert target.exists()
    assert not (tmp_path / "--output").exists()


def test_bare_positional_output_is_rejected_not_misinterpreted():
    with pytest.raises(SystemExit):
        profile_pipeline._parse_args(["profile.stats"])
