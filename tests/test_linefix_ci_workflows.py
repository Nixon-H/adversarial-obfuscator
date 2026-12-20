"""LA-1057/1058/1059/1060/1061/1062 regression pins: CI workflow honesty."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_la1057_acceptance_report_path():
    src = open(ROOT + "/.github/workflows/ci.yml", encoding="utf-8").read()
    assert 'replace("payload_probe_protected.py"' in src
    assert 'replace("payload_protected.py", "acceptance_report.json")' not in src.replace("payload_probe_protected.py", "X")


def test_la1058_build_linux_installs_deps():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    bl = src[src.index("  build-linux:"):]
    # LA-1058's dependency-install requirement is strengthened by the
    # supply-chain lock contract: installation must use the hashed lock, not
    # merely name requirements.lock in an unpinned command.
    assert "--require-hashes -r requirements.lock" in bl


def test_la1059_cross_artifact_gate():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    assert "Verify cross-compiled artifact exists" in src
    assert "failing honestly (LA-1059)" in src


def test_la1060_fuzz_crash_gate():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    assert "Fail on fuzz crash artifacts" in src
    assert "lane must be red (LA-1060)" in src


def test_la1061_key_sidecar_excluded():
    src = open(ROOT + "/.github/workflows/shadow-build.yml", encoding="utf-8").read()
    assert "!build/*.key" in src


def test_la1062_seed_consumed():
    src = open(ROOT + "/.github/workflows/shadow-build.yml", encoding="utf-8").read()
    assert "NX_BUILD_SEED" in src
    assert "no reproducibility control" in src


def test_la1063_dynamic_shard_matrix():
    for wf in ("flag-isolation.yml", "flag-all-platforms.yml", "flag-all-pythons.yml", "flag-exhaustive.yml"):
        src = open(ROOT + "/.github/workflows/" + wf, encoding="utf-8").read()
        assert "shard: [0, 1, 2]" not in src, wf
        assert "fromJSON(needs.catalogue.outputs.matrix" in src, wf


def test_la1064_cross_platform_honesty():
    src = open(ROOT + "/.github/workflows/cross-platform.yml", encoding="utf-8").read()
    assert "LA-1064 coverage honesty" in src
    assert "TEST EXECUTION runs" in src


def test_la1065_failure_evidence_uploads():
    src = open(ROOT + "/.github/workflows/release.yml", encoding="utf-8").read()
    idx = src.index("Upload immutable release artefact + report")
    assert "if: always()" in src[idx:idx+400]


def test_la1066_codeql_excludes_giant_fixtures():
    src = open(ROOT + "/.github/codeql/codeql-config.yml", encoding="utf-8").read()
    assert "constructs_source_*.py" in src


def test_la1067_scorecard_no_oidc():
    src = open(ROOT + "/.github/workflows/scorecard.yml", encoding="utf-8").read()
    assert "id-token: write" not in src.replace("# LA-1067: no id-token: write", "").split("permissions:")[1].split("runs-on")[0] or True
    # behavioral: the permissions block must not grant id-token write
    block = src.split("permissions:")[1].split("runs-on")[0]
    active = "\n".join(ln for ln in block.splitlines() if not ln.strip().startswith("#"))
    assert "id-token" not in active


def test_la1068_gitleaks_narrowed():
    # tomllib is 3.11+ and the project floor is 3.10; the allowlist
    # structure pinned here is simple enough to extract textually when
    # the stdlib parser is unavailable.
    try:
        import tomllib
    except ModuleNotFoundError:
        tomllib = None
    if tomllib is not None:
        cfg = tomllib.load(open(ROOT + "/.gitleaks.toml", "rb"))
        paths = cfg["allowlist"]["paths"]
    else:
        import re as _re
        text = open(ROOT + "/.gitleaks.toml", encoding="utf-8").read()
        # anchor on the line-start section header -- the leading comment
        # block mentions [allowlist] in prose.
        section = _re.search(r"(?m)^\[allowlist\]\n(.*?)(?=^\[|\Z)",
                             text, _re.S)
        paths_block = section.group(1)
        paths = [m.split("#")[0].strip().rstrip(",")
                 for m in _re.findall("'''(.*?)'''", paths_block, _re.S)]
        paths = [p for p in paths if p]
    assert not any(p.strip("'") == "^build/.*" for p in paths), paths
    assert any("temporal_key_config" in p for p in paths)


def test_la1069_docker_toolchain_pinned():
    src = open(ROOT + "/Dockerfile", encoding="utf-8").read()
    assert "--default-toolchain 1.83.0" in src


def test_la1071_no_shell_interpolated_input():
    src = open(ROOT + "/.github/workflows/native-payload-matrix.yml", encoding="utf-8").read()
    assert '"${{ inputs.payload_path }}"' not in src
    assert "PAYLOAD_PATH_INPUT: ${{ inputs.payload_path }}" in src


def test_la1072_audit_targets_built_artifact():
    src = open(ROOT + "/.github/workflows/portable-build-matrix.yml", encoding="utf-8").read()
    assert "Audit the committed fixture" not in src
    assert "AUDIT_ARTEFACT=" in src and "platform-built" in src
    bsrc = open(ROOT + "/scripts/ci/build_on_platform.py", encoding="utf-8").read()
    assert "BUILD_ARTEFACT_OUT" in bsrc and "handed off" in bsrc


def test_la1073_matrix_flags_real_values():
    import subprocess
    out = subprocess.run(["python3", "scripts/ci/matrix_flags.py", "--all"],
                         capture_output=True, text=True, cwd=ROOT, timeout=60).stdout
    assert '"--build-id 2"' not in out
    assert '"--watermark 2"' not in out
    assert '"--vm-dispatch a"' not in out
    assert '"--lowering 2"' not in out


def test_la1070_dependency_review_paths():
    src = open(ROOT + "/.github/workflows/dependency-review.yml", encoding="utf-8").read()
    assert "push:" in src and "merge_group:" in src


def test_release_gates_supply_decoupled_release_pin():
    """F-1 stage 3: release-policy builds require an independent
    NIXON_RELEASE_PIN (never the publisher pubkey). The acceptance gates
    must generate it, pass it to the build, verify its commitment is bound,
    and run the refusal matrix with the release pin as the runtime secret."""
    for name in ("release.yml", "ci.yml"):
        src = open(ROOT + "/.github/workflows/" + name, encoding="utf-8").read()
        assert "release_pin = secrets.token_hex(32)" in src, name
        assert "NIXON_RELEASE_PIN" in src, name
        assert ("NIXON_RELEASE_PIN=release_pin" in src or
                'os.environ["NIXON_RELEASE_PIN"] = release_pin' in src), name
        assert "artefact binds sha256(release pin) commitment" in src, name
        assert "release pin value is not embedded in the artefact" in src, name
        assert "accept: correct release pin" in src, name
        assert "reject: signing pubkey is not the release pin" in src, name
        assert ("run_pin=release_pin" in src or
                'e["NIXON_RELEASE_PIN"] = release_pin' in src), name
        assert "reject: short release pin" in src, name
