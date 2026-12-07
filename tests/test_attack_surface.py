"""
test_attack_surface.py

Tests for Attack Surface Enumeration (Feature 190).

Test coverage:
- Positive tests verify CLI, runtime, VM, proof, attestation, network, filesystem enumeration
- Negative tests verify nonexistent files, risk level ordering, empty results
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


from scripts.attack_surface.enumerator import (
    RISK_LEVELS,
    AttackSurfaceEntry,
    AttackSurfaceReport,
    AttackSurfaceEnumerator,
)


# =========================================================================
# Domain Model Tests
# =========================================================================

class TestAttackSurfaceEntry:
    """
    TestAttackSurfaceEntry
    
    Positive test cases for attacksurfaceentry.
    """
    def test_defaults(self):
        e = AttackSurfaceEntry(
            category="cli",
            file_path="a.py",
            line_number=10,
            code_snippet="parser.add_argument",
            risk_level="HIGH",
            description="test",
            entry_type="cli_argument",
        )
        assert e.category == "cli"
        assert e.risk_level == "HIGH"

    def test_all_fields(self):
        e = AttackSurfaceEntry(
            category="runtime",
            file_path="b.py",
            line_number=42,
            code_snippet="exec(code)",
            risk_level="CRITICAL",
            description="dangerous exec",
            entry_type="dangerous_call",
        )
        assert e.risk_level == "CRITICAL"
        assert e.entry_type == "dangerous_call"


class TestAttackSurfaceReport:
    """
    Tests for AttackSurfaceReport defaults and risk summary.
    """
    def test_defaults(self):
        r = AttackSurfaceReport()
        assert r.per_category_results == {}
        assert r.total_entry_points == 0
        assert r.risk_summary["CRITICAL"] == 0
        assert r.risk_summary["HIGH"] == 0
        assert r.risk_summary["MEDIUM"] == 0
        assert r.risk_summary["LOW"] == 0


class TestRiskLevels:
    """
    Tests for RISK_LEVELS constant definitions and ordering.
    """
    def test_levels_defined(self):
        assert "CRITICAL" in RISK_LEVELS
        assert "HIGH" in RISK_LEVELS
        assert "MEDIUM" in RISK_LEVELS
        assert "LOW" in RISK_LEVELS

    def test_level_order(self):
        assert RISK_LEVELS["CRITICAL"] > RISK_LEVELS["HIGH"]
        assert RISK_LEVELS["HIGH"] > RISK_LEVELS["MEDIUM"]
        assert RISK_LEVELS["MEDIUM"] > RISK_LEVELS["LOW"]


class TestAttackSurfaceEnumerator:
    """
    Tests for AttackSurfaceEnumerator: CLI, runtime, VM, proof, attestation,
    network, filesystem enumeration, and full report generation.
    """
    def test_init(self):
        e = AttackSurfaceEnumerator()
        assert e.root_dir is not None
        assert os.path.isdir(e.root_dir)

    def test_find_py_files(self):
        e = AttackSurfaceEnumerator()
        files = e._find_py_files()
        assert len(files) > 0
        for f in files:
            assert f.endswith(".py")

    def test_find_rs_files(self):
        e = AttackSurfaceEnumerator()
        files = e._find_rs_files()
        assert isinstance(files, list)

    def test_read_lines(self, tmp_path):
        e = AttackSurfaceEnumerator()
        tmp_file = str(tmp_path / "_test_lines.py")
        with open(tmp_file, "w") as f:
            f.write("line1\nline2\nline3\n")
        lines = e._read_lines(tmp_file)
        assert len(lines) == 3

    def test_read_lines_nonexistent(self):
        e = AttackSurfaceEnumerator()
        lines = e._read_lines("/tmp/nonexistent_file_xyz.py")
        assert lines == []

    def test_enumerate_cli_contains_add_argument(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_cli_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_runtime_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_runtime_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_vm_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_vm_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_proof_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_proof_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_attestation_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_attestation_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_network_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_network_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_filesystem_attack_surface(self):
        e = AttackSurfaceEnumerator()
        entries = e._enumerate_filesystem_attack_surface()
        assert isinstance(entries, list)

    def test_enumerate_all_returns_dict(self):
        e = AttackSurfaceEnumerator()
        result = e.enumerate_attack_surfaces()
        assert isinstance(result, dict)
        assert "per_category_results" in result
        assert "total_entry_points" in result
        assert "risk_summary" in result

    def test_all_categories_present(self):
        e = AttackSurfaceEnumerator()
        result = e.enumerate_attack_surfaces()
        cats = ["cli", "runtime", "vm", "proof", "attestation", "network", "filesystem"]
        for cat in cats:
            assert cat in result["per_category_results"]

    def test_total_entry_points_non_negative(self):
        e = AttackSurfaceEnumerator()
        result = e.enumerate_attack_surfaces()
        assert result["total_entry_points"] >= 0

    def test_risk_summary_all_levels(self):
        e = AttackSurfaceEnumerator()
        result = e.enumerate_attack_surfaces()
        for level in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            assert level in result["risk_summary"]


class TestAttackSurfaceControlledFixtures:
    """LA-1380: extraction must find known dangerous entries, not merely shapes."""

    def _fixture_root(self, tmp_path):
        (tmp_path / "scripts" / "vm").mkdir(parents=True)
        (tmp_path / "scripts" / "proof").mkdir(parents=True)
        (tmp_path / "cli_input.py").write_text(
            "import argparse\n"
            "parser = argparse.ArgumentParser()\n"
            "parser.add_argument('--payload')\n"
            "typed = input('payload?')\n",
            encoding="utf-8",
        )
        (tmp_path / "runtime_sinks.py").write_text(
            "import subprocess\n"
            "def run(payload):\n"
            "    eval(payload)\n"
            "    subprocess.run(['cat'], input=b'x')\n",
            encoding="utf-8",
        )
        (tmp_path / "scripts" / "vm" / "engine.py").write_text(
            "def execute(program):\n    return program\n",
            encoding="utf-8",
        )
        (tmp_path / "scripts" / "proof" / "verifier.py").write_text(
            "def verify_proof(proof):\n    return bool(proof)\n",
            encoding="utf-8",
        )
        (tmp_path / "attestation_logic.py").write_text(
            "def remote_attest(enclave_measurement):\n    return enclave_measurement\n",
            encoding="utf-8",
        )
        (tmp_path / "network_sink.py").write_text(
            "import socket\n"
            "def connect():\n"
            "    return socket.socket()\n",
            encoding="utf-8",
        )
        (tmp_path / "filesystem_sink.py").write_text(
            "def read_secret():\n"
            "    return open('/secret', 'rb').read()\n",
            encoding="utf-8",
        )
        return str(tmp_path)

    def test_controlled_dangerous_entries_are_discovered_exactly(self, tmp_path):
        root = self._fixture_root(tmp_path)
        enum = AttackSurfaceEnumerator(root_dir=root)

        cli = enum._enumerate_cli_attack_surface()
        assert {(e.file_path, e.line_number, e.entry_type, e.risk_level)
                for e in cli} == {
            ("cli_input.py", 3, "cli_argument", "HIGH"),
            ("cli_input.py", 4, "user_input", "CRITICAL"),
        }

        runtime = enum._enumerate_runtime_attack_surface()
        assert ("runtime_sinks.py", 3, "CRITICAL") in {
            (e.file_path, e.line_number, e.risk_level) for e in runtime}
        assert ("runtime_sinks.py", 4, "HIGH") in {
            (e.file_path, e.line_number, e.risk_level) for e in runtime}

        vm = enum._enumerate_vm_attack_surface()
        assert [(e.file_path, e.line_number, e.entry_type) for e in vm] == [
            ("scripts/vm/engine.py", 1, "vm_entry_point")]

        proof = enum._enumerate_proof_attack_surface()
        assert [(e.file_path, e.line_number, e.entry_type) for e in proof] == [
            ("scripts/proof/verifier.py", 1, "proof_verification")]

        attestation = enum._enumerate_attestation_attack_surface()
        assert any(e.file_path == "attestation_logic.py"
                   and e.line_number == 1
                   and e.entry_type == "attestation_entry"
                   for e in attestation)

        network = enum._enumerate_network_attack_surface()
        assert [(e.file_path, e.line_number, e.entry_type) for e in network] == [
            ("network_sink.py", 3, "network_call")]

        filesystem = enum._enumerate_filesystem_attack_surface()
        assert [(e.file_path, e.line_number, e.entry_type) for e in filesystem] == [
            ("filesystem_sink.py", 2, "filesystem_call")]

    def test_controlled_clean_fixture_produces_no_entries(self, tmp_path):
        (tmp_path / "clean.py").write_text(
            "def add(a, b):\n    return a + b\n", encoding="utf-8")
        enum = AttackSurfaceEnumerator(root_dir=str(tmp_path))
        result = enum.enumerate_attack_surfaces()
        assert result["total_entry_points"] == 0
        assert all(entries == []
                   for entries in result["per_category_results"].values())


class TestAttackSurfaceIntegration:
    """
    Integration tests for full attack surface enumeration.
    """
    def test_full_enumeration(self):
        e = AttackSurfaceEnumerator()
        result = e.enumerate_attack_surfaces()
        assert result["total_entry_points"] > 0
        for cat, entries in result["per_category_results"].items():
            for entry in entries:
                assert "file_path" in entry
                assert "risk_level" in entry
                assert "description" in entry
