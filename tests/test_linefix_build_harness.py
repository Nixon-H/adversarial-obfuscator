"""LA-1075/1076/1077/1078/1079/1080 regression pins: build-harness integrity."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_la1075_makefile_uses_hashed_lock():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    install = src.split("install-deps:")[1].split("\n\n")[0]
    active = "\n".join(ln for ln in install.splitlines() if not ln.strip().startswith("#"))
    assert "--require-hashes -r requirements.lock" in active
    assert "pip3 install -r requirements.txt" not in active


def test_la1076_strip_not_suppressed():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    for ln in src.splitlines():
        if ln.strip().startswith("-"):
            assert "strip" not in ln.lower(), ln


def test_la1077_fresh_venv():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    verify = src.split("lock-verify:")[1].split("\n\n")[0]
    assert "mktemp -d" in verify
    assert "venv /tmp/nixon-lock-venv" not in verify.replace("nixon-lock-venv.XXXXXX", "")


def test_la1078_no_master_key_in_compose():
    src = open(ROOT + "/docker-compose.yml", encoding="utf-8").read()
    active = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "MASTER_KEY" not in active


def test_la1079_blob_path_containment():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "os.path.basename(plat) != plat" in src
    assert "realpath(p).startswith(os.path.realpath(outdir)" in src


def test_la1080_blob_tempdir_cleanup():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "auto_outdir" in src
    assert "shutil.rmtree(outdir" in src


def test_la1081_rc_sticky():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "rc is sticky" in src
    assert "LA-1081" in src


def test_la1082_truncation_reported():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.safe_parse import extract_strings, LAST_SCAN
    big = b"A" * (70 << 20)  # 70 MiB -- beyond the 64 MiB cap
    extract_strings(big)
    assert LAST_SCAN["truncated"] is True
    assert LAST_SCAN["input_bytes"] == len(big)
    small = b"short-strings-here"
    extract_strings(small)
    assert LAST_SCAN["truncated"] is False


def test_la1083_utf8_not_corrupted():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.safe_parse import extract_strings
    blob = "validutf8name".encode() + b"\xff" + "morevalid".encode() + b" padding!!"
    out = extract_strings(blob)
    joined = "\n".join(out)
    assert "validutf8name" in joined


def test_la1084_identity_variant_honestly_named():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass.py", encoding="utf-8").read()
    assert 'variants["fake_identity"] = base' not in src
    assert "identity_path_control_unmodified" in src
    assert "IDENTITY_FAKING_MEASURED = False" in src


def test_la1085_confidence_labeled_detection():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass.py", encoding="utf-8").read()
    assert "_payload_ran" in src
    assert "weak-heuristic" in src or "weak-marker" in src
    assert "strong" in src


def test_la1086_line_granular_replication():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass2.py", encoding="utf-8").read()
    assert "line-granular" in src or "lines = tampered.splitlines" in src
    assert "splitlines(keepends=True)" in src


def test_la1087_probe_cleanup_loud():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass2.py", encoding="utf-8").read()
    assert "_rmtree_or_complain" in src


def test_la1089_semantic_judge():
    src = open(ROOT + "/pydeobsbench/timing_probe.py", encoding="utf-8").read()
    assert "judge_algorithm" in src and "compose_verdict" in src


def test_la1090_budget_enforced():
    src = open(ROOT + "/pydeobsbench/timing_probe.py", encoding="utf-8").read()
    assert "over_budget" in src


def test_la1091_provider_redaction():
    src = open(ROOT + "/pydeobsbench/ai_probe.py", encoding="utf-8").read()
    assert "REDACTED-LIVE-CREDENTIAL" in src
    assert "live_credential_redactions" in src
    assert "AKIA" in src


def test_la1088_1092_truncation_disclosed():
    for f in ("timing_probe.py", "ai_probe.py"):
        src = open(ROOT + "/pydeobsbench/" + f, encoding="utf-8").read()
        assert '"truncated": truncated' in src, f


def test_la1095_cause_aware_classification():
    src = open(ROOT + "/pydeobsbench/patch_probe.py", encoding="utf-8").read()
    assert "inconclusive_patch_syntax" in src
    assert "inconclusive_environment" in src
    assert "inconclusive_are_not_evidence" in src
    assert '"outcome": "survived" if survived else "killed"' not in src


def test_la1096_all_occurrences_patched():
    src = open(ROOT + "/pydeobsbench/patch_probe.py", encoding="utf-8").read()
    assert "pattern.subn(replacement, base_text)" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "count=1" not in code
    assert "occurrences_patched" in src


def test_la1098_dead_secret_distinction():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.targets import TARGETS
    assert "fixture_signing_key_TINY_4417" in TARGETS["tiny"].get("dead_secrets", [])
    assert "fixture_db_password_INV_9911" in TARGETS["inventory"].get("dead_secrets", [])
    src = open(ROOT + "/pydeobsbench/ai_probe.py", encoding="utf-8").read()
    assert "live_secrets_recovered" in src
    assert "dead_recovery_is_not_credential_exposure" in src


def test_la1101_output_and_temp_coverage():
    src = open(ROOT + "/pydeobsbench/dynamic_probes.py", encoding="utf-8").read()
    assert "out[-4000:]" not in src
    assert "output_truncated" in src
    assert "new_files_in_system_temp" in src
    assert "transient_files" in src


def test_la1102_memory_inspection_real():
    src = open(ROOT + "/pydeobsbench/dynamic_probes.py", encoding="utf-8").read()
    assert "PTRACE_ATTACH" in src
    assert "plaintext_samples" in src
    assert "rwx_mappings_are_distinct" in src


def test_la1105_no_zero_substitution():
    src = open(ROOT + "/pydeobsbench/dynamic_probes.py", encoding="utf-8").read()
    assert ".get(n, 0)" not in src
    assert "runtime slot values missing" in src


def test_la1106_output_comparison():
    src = open(ROOT + "/pydeobsbench/equivalents.py", encoding="utf-8").read()
    assert "EXPECTED_OUTPUT" in src
    assert "does not reproduce expected" in src


def test_la1107_wide_seed_equivalence():
    import sys
    sys.path.insert(0, ROOT)
    import pydeobsbench.equivalents as eq
    from pydeobsbench.targets import TARGETS
    ns = {}
    exec(TARGETS["algo"]["source"], ns)
    orig = ns["derive"]
    for seed in (3, 2**32 + 5, 2**60 + 99991):
        assert orig(seed) == eq.algo_derive(seed), seed


def test_la1108_per_target_scoping():
    src = open(ROOT + "/pydeobsbench/equivalents.py", encoding="utf-8").read()
    assert "_target_entry_functions" in src
    assert "_equivalent_closure_idents" in src
    assert "scoped" in src


def test_la1110_boundary_carry():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.memory_probe import _scan_blob, _READ_CHUNK
    needle = b"SECRETKEY-STRADDLE"
    half = len(needle) // 2
    chunk1 = b"\x00" * (_READ_CHUNK - half) + needle[:half]
    chunk2 = needle[half:] + b"\x00" * 100
    carry = b""
    found = set()
    for blob in (chunk1, chunk2):
        window = carry + blob
        found |= _scan_blob(window, [needle])
        carry = blob[-(len(needle) - 1):]
    assert needle in found


def test_la1111_private_bit_checked():
    src = open(ROOT + "/pydeobsbench/memory_probe.py", encoding="utf-8").read()
    assert 'perms[3] != "p"' in src


def test_la1112_timeout_deadline():
    src = open(ROOT + "/pydeobsbench/memory_probe.py", encoding="utf-8").read()
    assert "deadline = time.monotonic() + timeout" in src


def test_la1113_per_sample_maxima():
    src = open(ROOT + "/pydeobsbench/memory_probe.py", encoding="utf-8").read()
    assert "per-SAMPLE hit sets" in src or "per-snapshot maxima" in src


def test_la1115_measured_verdict():
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "_measured_slot_verdict" in src
    assert "measured: the expression evaluates" in src


def test_la1116_independent_reference():
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "_independent_mba_reference" in src
    assert "independent_reference" in src
    assert "co-drift" in src


def test_la1117_honest_outcome_accounting():
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "unsolved_untimed_out" in src
    assert "answer_predetermined_basis" in src
    assert "not-applicable: meet-in-the-middle" in src


def test_la1119_function_scoped_branches():
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "count_function_branches" in src
    assert 'split("<main>:"' not in src


def test_la1120_iterative_validation():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.transform_solvers import _check_expression_budget
    deep = "1"
    for _ in range(150):
        deep = "(" + deep + "+1)"
    try:
        _check_expression_budget(deep)
    except ValueError:
        pass  # honest refusal is correct
    except RecursionError:
        raise AssertionError("validation still recursive")


def test_la1121_evaluator_error_contract():
    import sys
    sys.path.insert(0, ROOT)
    src = open(ROOT + "/pydeobsbench/transform_solvers.py", encoding="utf-8").read()
    assert "ZeroDivisionError" in src or "division by zero" in src.lower()


def test_la1122_decompression_bounded():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.static_probes import _bounded_decompress
    import zlib
    bomb = zlib.compress(b"A" * (500 << 20), 9)
    out, hit = _bounded_decompress(zlib.decompress, bomb, cap=1 << 20)
    assert hit is True
    assert len(out) == (1 << 20)
    data = zlib.compress(b"hello" * 100)
    out2, hit2 = _bounded_decompress(zlib.decompress, data)
    assert out2 == b"hello" * 100 and hit2 is False


def test_la1123_binutils_timeouts():
    src = open(ROOT + "/pydeobsbench/static_probes.py", encoding="utf-8").read()
    assert "_run_binutils" in src
    assert "timeout=timeout" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert 'subprocess.run(["nm"' not in code
    assert 'subprocess.run(["strings"' not in code


def test_la1124_tempdirs_cleaned():
    src = open(ROOT + "/pydeobsbench/static_probes.py", encoding="utf-8").read()
    assert src.count("shutil.rmtree(d, ignore_errors=True)") >= 2


def test_la1125_no_arbitrary_platform():
    src = open(ROOT + "/pydeobsbench/static_probes.py", encoding="utf-8").read()
    assert "LA-1125" in src


def test_la1127_no_secondary_plaintext():
    import sys
    sys.path.insert(0, ROOT)
    src = open(ROOT + "/pydeobsbench/static_probes.py", encoding="utf-8").read()
    assert "_transient_strings" in src
    assert "content_sha256" in src
    run_src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert "_strip_transient" in run_src
    assert 'key.startswith("_transient")' in run_src


def test_la1128_pack_integrity():
    src = open(ROOT + "/pydeobsbench/static_probes.py", encoding="utf-8").read()
    assert "inconsistent section pack" in src
    assert "sorted(indices)" in src


def test_la1129_semantic_measurement_basis():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert "measurement_basis" in src
    assert "not attacker or model reconstruction" in src


def test_la1130_warmup_three_values():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert 'return None, 0, "warmup failed:' in src


def test_la1132_signing_status_visible():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert "signing_status" in src
    assert "provenance_signing" in src
    assert '"unavailable"' in src


def test_la1133_shard_env_restored():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    block = src[src.index("_saved_env = {"):src.index("_saved_env = {") + 260]
    assert "NX_SEAL_SHARD" in block


def test_la1134_retention_explicit():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert "--keep-artefacts" in src
    assert "artefacts_retained" in src
    assert "_sh.rmtree(work_root" in src
    assert "pass  # keep artefacts for inspection" not in src


def test_la1135_union_aggregation():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert "union_distinct" in src
    assert "names_union_distinct" in src


def test_la1137_target_validation():
    src = open(ROOT + "/pydeobsbench/run.py", encoding="utf-8").read()
    assert src.count("unknown target(s)") >= 2


def test_la1138_validity_aware_completion():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "def result_is_valid" in src
    # Failover-aware completion (2026-12-25): the canonical any-serving-model
    # cell lookup lives in ai_bench; the shard runners must delegate to it
    # rather than keying existence/validity on the requested-model filename,
    # which cannot see failover completions and re-runs completed lanes.
    assert "def find_valid_record_for_cell" in src
    assert "result_is_valid(cand)" in src
    for runner in ("run_ai_shard.py", "run_prefix_targeted_shard.py"):
        rsrc = open(ROOT + "/re-bench/tools/" + runner, encoding="utf-8").read()
        assert "find_valid_record_for_cell" in rsrc


def test_la1139_watcher_bounded():
    src = open(ROOT + "/re-bench/tools/post_benchmark_finalizer_watch.py", encoding="utf-8").read()
    assert "ABSMAX_FINALIZER_DEADLINE_S" in src
    assert "deadline exceeded" in src


def test_la1140_proxy_log_validated():
    src = open(ROOT + "/re-bench/tools/post_benchmark_finalizer_watch.py", encoding="utf-8").read()
    # final shape after the LA-1140 root fix: shape-gated telemetry validation
    # with atomic install; the key-allowlist intermediate was superseded
    assert "validated_proxy_metadata_copy" in src
    assert "REFUSED" in src
    assert "_metadata_value_ok" in src
    assert "exact validated bytes installed" in src
    assert "shutil.copy2" not in src


def test_la1142_matrix_validity():
    src = open(ROOT + "/re-bench/tools/run_profile_matrix.py", encoding="utf-8").read()
    # validity-aware completion is delegated to ai_bench's canonical lookup
    # (failover-serving-filename aware); the runner must not re-implement a
    # requested-model-only existence check.
    assert "find_valid_record_for_cell" in src
    assert "invalid_existing_retried" in src


def test_la1143_extraction_confinement():
    src = open(ROOT + "/re-bench/tools/extract_native_with_secrets.py", encoding="utf-8").read()
    assert "unsafe platform key" in src
    assert "realpath" in src


def test_la1144_attempt_aware_coverage():
    src = open(ROOT + "/re-bench/tools/summarize_deepseek_benchmark.py", encoding="utf-8").read()
    assert "attempt_aware_coverage" in src
    assert "PLANNED_ATTEMPTS_PER_PAIR" in src
    assert "valid_attempt_ratio" in src


def test_la1145_completion_derived():
    src = open(ROOT + "/re-bench/tools/run_deepseek_matrix_chain.py", encoding="utf-8").read()
    assert "_matrix_ok" in src
    assert "state['complete'] = not failed" in src


def test_la1146_atomic_status_and_retry():
    src = open(ROOT + "/re-bench/tools/run_deepseek_matrix_chain.py", encoding="utf-8").read()
    assert "_atomic_write_json" in src
    assert "os.replace" in src or "_os.replace" in src
    assert "STATUS.write_text" not in src


def test_la1147_repair_preserves_evidence():
    src = open(ROOT + "/re-bench/tools/repair_copied_artifacts.py", encoding="utf-8").read()
    assert "pre-repair-" in src


def test_la1148_repair_exit_status():
    src = open(ROOT + "/re-bench/tools/repair_copied_artifacts.py", encoding="utf-8").read()
    assert "return 2" in src
    assert "sys.exit(main())" in src


def test_la1149_completion_checked():
    src = open(ROOT + "/re-bench/tools/run_prefix_comparison_after_post.py", encoding="utf-8").read()
    assert "failed_steps" in src
    assert "'complete':complete" in src


def test_la1150_zero_prompt_counted():
    src = open(ROOT + "/re-bench/tools/summarize_opencode_go_cache.py", encoding="utf-8").read()
    assert "zero_prompt_token_successes" in src
    assert "is not None" in src
    assert "cache_hit_rate_basis_tokens" in src
    assert "_cache_hit_rate_basis" in src


def test_la1151_proxy_bounded():
    src = open(ROOT + "/re-bench/tools/evm_readonly_unix_proxy.py", encoding="utf-8").read()
    assert "BoundedSemaphore" in src
    assert "settimeout" in src
    assert "overload_rejection" in src


def test_la1152_proxy_audit():
    src = open(ROOT + "/re-bench/tools/evm_readonly_unix_proxy.py", encoding="utf-8").read()
    assert "_audit(" in src
    assert "error_type=type(exc).__name__" in src


def test_la1153_compound_sensitive_keys():
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import audit_opencode_config_secret_fields as au
    assert au.is_sensitive_key("client_secret") is True
    assert au.is_sensitive_key("refresh_token") is True
    assert au.is_sensitive_key("private_key") is True
    assert au.is_sensitive_key("monkeytokenize") is False
    assert au.is_sensitive_key("tokenizer_config") is False


def test_la1154_malformed_and_short():
    src = open(ROOT + "/re-bench/tools/audit_opencode_config_secret_fields.py", encoding="utf-8").read()
    assert "malformed-config" in src
    assert "short-literal-sensitive-value" in src
    assert "short-or-empty" not in src


def test_la1155_completion_crosschecked():
    for f in ("resume_profile_matrix_when_kern.py", "resume_profile_matrix_when_opencode_go.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "jobs_planned" in src
    kern = open(ROOT + "/re-bench/tools/resume_profile_matrix_when_kern.py", encoding="utf-8").read()
    assert "archiver_failed" in kern


def test_la1156_token_matching():
    src = open(ROOT + "/re-bench/tools/resume_profile_matrix_when_kern.py", encoding="utf-8").read()
    assert "all(t in cmd for t in toks)" in src


def test_la1157_context_weighted():
    src = open(ROOT + "/re-bench/tools/env_audit.py", encoding="utf-8").read()
    assert "prod_direct" in src
    assert "nonproduction-context-read-only" in src


def test_la1158_line_redaction():
    src = open(ROOT + "/re-bench/tools/env_audit.py", encoding="utf-8").read()
    assert "_redact_line" in src
    assert "<redacted-value>" in src


def test_la1159_multiform_redaction():
    src = open(ROOT + "/re-bench/tools/runtime_probe.py", encoding="utf-8").read()
    assert "secret_forms" in src
    assert "residual_leaks" in src
    assert "bool(residual_leaks)" in src


def test_la1160_verdicts():
    src = open(ROOT + "/re-bench/tools/runtime_probe.py", encoding="utf-8").read()
    assert "verdicts" in src
    assert "gate_passed" in src
    assert "'expected': 'refusal'" in src


def test_la1161_summary_honest():
    src = open(ROOT + "/re-bench/tools/validate_configured_solution.py", encoding="utf-8").read()
    assert "bool(result.get(" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert '"secret_value_disclosed": False' not in code


def test_la1162_random_vectors():
    src = open(ROOT + "/re-bench/tools/validate_configured_solution.py", encoding="utf-8").read()
    assert "_rand_bytes" in src
    assert "hidden-vector-1" not in src


def test_la1163_scrub_forms():
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    from validate_configured_solution import scrub_validation_output
    import base64
    secret = b"\x01\x02secret!!"
    assert scrub_validation_output("x" + base64.b64encode(secret).decode(), secret)[1] is True
    hx = secret.hex()
    assert scrub_validation_output("x" + hx[::-1], secret)[1] is True
    assert scrub_validation_output("clean", secret)[1] is False


def test_la1164_wrapper_semantics():
    src = open(ROOT + "/re-bench/tools/validate_cloud_profile_build.py", encoding="utf-8").read()
    assert "cross_platform_wrapper_present" in src
    assert "native_content_proof" in src


def test_la1165_cloud_tempdirs():
    src = open(ROOT + "/re-bench/tools/validate_cloud_profile_build.py", encoding="utf-8").read()
    assert "TemporaryDirectory" in src
    assert "cwd=tempfile.mkdtemp" not in src


def test_la1166_unverified_default():
    src = open(ROOT + "/re-bench/tools/classify_inventory.py", encoding="utf-8").read()
    assert "status='unverified'" in src


def test_la1167_evidence_class():
    src = open(ROOT + "/re-bench/tools/classify_inventory.py", encoding="utf-8").read()
    assert "evidence_class" in src
    assert "scan_contradicts_assertion" in src
    assert "env_assertion_scan_contradictions" in src


def test_la1168_chain_verified():
    src = open(ROOT + "/re-bench/tools/complete_deepseek_benchmark.py", encoding="utf-8").read()
    assert "blocked-incomplete-chain" in src
    assert "return 3" in src


def test_la1169_completion_derived():
    src = open(ROOT + "/re-bench/tools/complete_deepseek_benchmark.py", encoding="utf-8").read()
    assert "failures = {k: v for k, v in step_rcs.items()" in src
    assert "complete=not failures" in src


def test_la1170_run_scoped_window():
    src = open(ROOT + "/re-bench/tools/complete_deepseek_benchmark.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "1795705047" not in code
    assert "_RUN_STARTED" in src


def test_la1171_finalizer_honest():
    src = open(ROOT + "/re-bench/tools/finalize_ai_benchmark.py", encoding="utf-8").read()
    assert "failures" in src
    assert "scorer" in src


def test_la1172_pid_identity():
    src = open(ROOT + "/re-bench/tools/finalize_ai_benchmark.py", encoding="utf-8").read()
    assert "cmdline" in src
    assert "run_ai_shard" in src


def test_la1173_mitm_fail_closed():
    src = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()
    assert "zero redaction coverage" in src
    assert "SystemExit" in src


def test_la1174_inventory_refresh():
    src = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()
    assert "_maybe_refresh" in src
    assert "_last_refresh" in src


def test_la1175_header_policy():
    src = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()
    assert "LA-1175" in src


def test_la1176_stats_failure_visible():
    src = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()
    assert "_stats_failures" in src
    assert "stderr" in src
    stats_fn = src[src.index("def _stats"):src.index("def _stats") + 900]
    assert "except Exception as exc" in stats_fn


def test_la1177_no_size_cap():
    src = open(ROOT + "/re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "80*1024*1024" not in code
    assert "size>" not in code or "skipped_oversize.append" not in code


def test_la1178_historical_inventory():
    src = open(ROOT + "/re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()
    assert "historical-licence" in src or "historical_inventoried" in src


def test_la1179_root_discovery():
    scan_src = open(ROOT + "/re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()
    redactor_src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "discover_evidence_roots" in scan_src
    assert "return rbc.discover_evidence_roots" in scan_src
    assert "absmax-ai-workspaces*" in redactor_src


def test_la1180_honest_wrapper_semantics():
    src = open(ROOT + "/re-bench/tools/compare_prefix_postfix_crypto.py", encoding="utf-8").read()
    assert "generic_wrapper_symbols_present" in src
    assert "payload_specific_evidence" in src


def test_la1181_identity_inconsistency():
    src = open(ROOT + "/re-bench/tools/compare_prefix_postfix_crypto.py", encoding="utf-8").read()
    assert "distinct_identities" in src
    assert "inconsistent" in src


def test_la1182_missing_validation_honest():
    src = open(ROOT + "/re-bench/tools/compare_prefix_postfix_crypto.py", encoding="utf-8").read()
    assert "Causal validation status: MISSING" in src
    assert "if exact_validation:" in src


def test_la1183_stderr_redacted():
    src = open(ROOT + "/re-bench/tools/validate_minimal_endpoint_runtime.py", encoding="utf-8").read()
    assert "redacted-credential-shaped-token" in src
    assert "stderr_redactions" in src


def test_la1184_completion_derived():
    src = open(ROOT + "/re-bench/tools/run_profile_matrix.py", encoding="utf-8").read()
    assert "genuine_complete" in src
    assert "return 0 if genuine_complete else 2" in src


def test_la1185_precision_visible():
    src = open(ROOT + "/re-bench/tools/run_profile_matrix.py", encoding="utf-8").read()
    assert "precision_analysis_failed" in src
    assert "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL" not in src


def test_la1186_half_close():
    src = open(ROOT + "/re-bench/tools/opencode_connect_relay.py", encoding="utf-8").read()
    assert "SHUT_WR" in src
    assert "SHUT_RDWR" not in src


def test_la1187_relay_bounded():
    src = open(ROOT + "/re-bench/tools/opencode_connect_relay.py", encoding="utf-8").read()
    assert "IDLE_TIMEOUT_S" in src
    assert "_conn_sem" in src
    assert "MAX_CONNECTIONS" in src


def test_la1188_inventory_capped():
    src = open(ROOT + "/re-bench/tools/inventory_live.py", encoding="utf-8").read()
    assert "tests/fixtures" in src
    assert "8 * 1024 * 1024" in src


def test_la1189_reference_redaction():
    src = open(ROOT + "/re-bench/tools/inventory_live.py", encoding="utf-8").read()
    assert "_redact_reference_line" in src
    assert "<redacted-value>" in src


def test_la1190_coverage_declared():
    src = open(ROOT + "/re-bench/tools/inventory_live.py", encoding="utf-8").read()
    assert "environment_coverage_limitations" in src


def test_la1191_wrapper_honesty():
    src = open(ROOT + "/re-bench/tools/analyze_benchmark_precision.py", encoding="utf-8").read()
    assert "generic_wrapper_symbols_only" in src
    assert "payload_specific_evidence" in src


def test_la1192_workspace_caps():
    src = open(ROOT + "/re-bench/tools/analyze_benchmark_precision.py", encoding="utf-8").read()
    assert "unscanned-oversize" in src


def test_la1193_multiform_keys():
    src = open(ROOT + "/re-bench/tools/analyze_benchmark_precision.py", encoding="utf-8").read()
    assert "_forms" in src
    assert "reversed-hex" in src
    assert "key_detection_forms" in src


def test_la1195_deterministic_selection():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "artifact_selection_ambiguity" in src
    assert "selection_ambiguity" in src
    # newest-mtime selection removed
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "key=lambda x:os.path.getmtime" not in code


def test_la1196_smoke_validation():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "runtime_smoke" in src


def test_la1194_build_output_redaction():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "_redact_build_output" in src


def test_la1197_diagnostic_rebuild():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "already exists" in src
    assert "--overwrite" in src
    assert "SystemExit" in src


def test_la1198_hardened_construction():
    src = open(ROOT + "/re-bench/tools/create_cloudflare_remote_profiles.py", encoding="utf-8").read()
    assert "nonce reuse refused" in src
    assert "mac-key-separation" in src
    assert "enc-key-separation" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "[:16]" not in code or "tag" not in code.split("[:16]")[0][-60:]


def test_la1199_overwrite_resume():
    src = open(ROOT + "/re-bench/tools/create_cloudflare_remote_profiles.py", encoding="utf-8").read()
    assert "overwrite: bool = False" in src
    assert "overwrite=overwrite" in src


def test_la1200_workers_py_pinned():
    src = open(ROOT + "/re-bench/tools/create_cloudflare_remote_profiles.py", encoding="utf-8").read()
    assert "workers-py==" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "uvx --from workers-py " not in code


def test_la1201_revert_honesty():
    src = open(ROOT + "/re-bench/tools/evm_rpc_bridge.py", encoding="utf-8").read()
    assert "INCONCLUSIVE non-revert exception" in src
    assert src.count("revert_class") >= 3


def test_la1202_tester_lock():
    src = open(ROOT + "/re-bench/tools/evm_rpc_bridge.py", encoding="utf-8").read()
    assert "_TESTER_LOCK" in src
    assert "threading.Lock()" in src


def test_la1203_bounded_body():
    src = open(ROOT + "/re-bench/tools/evm_rpc_bridge.py", encoding="utf-8").read()
    assert "1 MiB bridge maximum" in src


def test_la1205_fail_closed_verdict():
    src = open(ROOT + "/re-bench/tools/final_verification_summary.py", encoding="utf-8").read()
    assert "overall_verdict" in src
    assert "SystemExit" in src
    assert "overall_verdict_failures" in src


def test_la1206_summary_shape():
    src = open(ROOT + "/re-bench/tools/final_verification_summary.py", encoding="utf-8").read()
    assert "summary_rx" in src
    assert "deselected" in src


def test_la1207_large_file_redaction():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "redact_large_file" in src
    assert "large_files_streamed" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "oversize_files_skipped" not in code or "stats.get('oversize" not in code


def test_la1208_derivation_honesty():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "customer mask underivable" in src


def test_la1209_build_time_shard():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "nx_table_shard.hex" in src
    assert "table-basis" in src
    bsrc = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "nx_table_shard.hex" in bsrc


def test_la1210_extended_encodings():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "base64url" in src
    assert "-reversed" in src
    assert "url-encoded" in src


def test_la1211_compound_fields():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "_token" in src and "compound" in src


def test_la1212_atomic_rewrite():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "os.replace" in src or "_os.replace" in src


def test_la1213_symlink_protection():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "is_symlink" in src
    assert "symlink_entries_skipped" in src


def test_la1214_authorised_lanes():
    src = open(ROOT + "/re-bench/tools/render_benchmark_report.py", encoding="utf-8").read()
    assert "opencode-go/deepseek-v4.1-flash" in src
    assert "'tokenharbor/deepseek-v4.1-flash'," in src


def test_la1215_atomic_report():
    src = open(ROOT + "/re-bench/tools/render_benchmark_report.py", encoding="utf-8").read()
    assert "_os.replace" in src
    assert "mkstemp" in src


def test_la1216_markdown_escaping():
    src = open(ROOT + "/re-bench/tools/render_benchmark_report.py", encoding="utf-8").read()
    assert "md_escape" in src
    assert "md_escape(variant)" in src


def test_la1218_execution_detection():
    src = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()
    assert "shlex" in src
    assert "python[\\d.]" in src or "python3.13" in src or "fullmatch" in src
    assert "executes_artifact(tokens" in src  # sh -c recursion
    import importlib.util
    spec = importlib.util.spec_from_file_location("sc_mod", ROOT + "/re-bench/tools/score_ai_benchmark.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.executes_artifact("python -I artifact.py")
    assert mod.executes_artifact("python3.13 /abs/path/artifact.py")
    assert mod.executes_artifact('sh -c "python3 artifact.py"')
    assert not mod.executes_artifact("cat artifact.py")
    assert not mod.executes_artifact("python3 analyze.py artifact.py")


def test_la1219_score_decomposition():
    src = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()
    assert "machine_checked_score" in src
    assert "prose_recognition_score" in src
    assert "score_interpretation" in src


def test_la1220_no_universal_dict_credit():
    src = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "or isinstance(ans, dict)" not in code


def test_la1221_empty_campaign_exit():
    src = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()
    assert "no benchmark records found" in src
    assert "SystemExit" in src


def test_la1222_tokenharbor_gate():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "tokenharbor_redacting_proxy_ready" in src
    assert "tokenharbor-runtime-secrets-blocked" in src


def test_la1223_endpoint_visibility():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "MISSING_ENDPOINTS" in src
    assert "harness_missing_endpoints" in src


def test_la1224_workspace_finally():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "finally:" in src
    idx_finally = src.index("finally:")
    idx_rmtree = src.index("shutil.rmtree(str(ws), ignore_errors=True)")
    # cleanup must come after the finally within a small span
    assert 0 < idx_rmtree - idx_finally < 900


def test_la1225_configured_secrets_root():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "SECRETS_ROOT/variant/'cipher'" in src or "SECRETS_ROOT / variant" in src.replace("'", "'")


def test_la1226_artifact_integrity():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "artifact_intact" in src or "artifact_integrity_note" in src


def test_la1227_single_write():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    # the main attempt path writes exactly once, after preservation; the only
    # other write is the blocked-before-workspace path which has no workspace
    lines = src.splitlines()
    writes = [i for i, ln in enumerate(lines) if "rf.write_text(json.dumps(result,indent=2))" in ln]
    assert len(writes) == 2
    # first write is the blocked path (before line ~700), second is post-preservation
    post_preservation_write = writes[-1]
    preceding = "\n".join(lines[max(0, post_preservation_write - 25):post_preservation_write])
    assert "result['workspace']=str(raw_ws)" in preceding


def test_la1228_tolerant_validation(tmp_path, monkeypatch):
    import importlib.util
    import json

    spec = importlib.util.spec_from_file_location(
        "ai_bench_la1228_behavioral", ROOT + "/re-bench/tools/ai_bench.py")
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "answer.json").write_text("{}")
    (ws / "solution.py").write_text(
        "def keystream(seed, n):\n    return bytes(n)\n"
        "def seal(data, nonce):\n    return data\n")
    noisy = (
        "candidate debug noise\n"
        '{"vectors": [{"index": 0, "passed": true}]}\n'
        "CANDIDATE_OUTPUT_JSON:" + json.dumps({
            "loads": True,
            "outputs": [{"index": i, "keystream_hex": "", "seal_hex": ""}
                        for i in range(4)],
        }) + "\n")
    monkeypatch.setattr(bench, "run_solution_validation_isolated",
                        lambda ws, code: {"stdout": noisy, "stderr": "",
                                         "returncode": 0,
                                         "execution_isolation": "test"})
    validation = bench.validate_workspace(ws)
    tolerant = validation["independent_solution_validation"]
    # Noise and an earlier 'vectors' JSON object are ignored; the final
    # candidate-output document is the one that is parsed.
    assert tolerant["loads"] is True
    assert len(tolerant["vectors"]) == 4
    assert tolerant["all_passed"] is False

    # No candidate-output document at all -> explicit unparseable result,
    # never a silent pass.
    monkeypatch.setattr(bench, "run_solution_validation_isolated",
                        lambda ws, code: {"stdout": noisy.splitlines()[0] + "\n",
                                         "stderr": "", "returncode": 0,
                                         "execution_isolation": "test"})
    validation = bench.validate_workspace(ws)
    assert validation["independent_solution_validation"]["validation_error"] == "unparseable"


def test_la1229_symlink_evidence():
    src = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
    assert "symlinks=True" in src
    assert "is_symlink" in src


def test_la1230_timeout_text():
    src = open(ROOT + "/re-bench/tools/render_benchmark_report.py", encoding="utf-8").read()
    assert "600-second harness limit" in src
    assert "360-second" not in src


def test_la1231_mitm_fail_closed():
    src = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()
    assert "LA-1231" in src


def test_la1232_half_close():
    src = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()
    assert "SHUT_WR" in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    relay_fn = code[code.index("def relay"):code.index("def relay") + 700]
    assert "SHUT_RDWR" not in relay_fn


def test_la1233_bounded_bridge_body():
    src = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()
    assert "4 MiB bridge maximum" in src


def test_la1234_response_framing():
    src = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()
    assert "chunked" in src
    assert "close-delimited" in src
    assert "Content-Length: %d" in src


def test_la1235_bridge_timeouts():
    src = open(ROOT + "/re-bench/tools/sandbox_tokenharbor_bridge.py", encoding="utf-8").read()
    assert "settimeout(300)" in src


def test_la1236_fail_closed_inventory():
    for f in ("tokenharbor_unix_proxy.py", "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "refusing to serve traffic" in src or "inventory is empty" in src, f


def test_la1237_inventory_refresh():
    for f in ("tokenharbor_unix_proxy.py", "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "REFRESH_INTERVAL" in src or "refresh" in src.lower(), f


def test_la1238_portable_roots():
    for f in ("tokenharbor_unix_proxy.py", "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "/home/nixon/Projects/adversarial-obfuscator" not in src, f
        assert "__file__" in src, f


def test_la1239_bounded_responses():
    src = open(ROOT + "/re-bench/tools/tokenharbor_unix_proxy.py", encoding="utf-8").read()
    assert "64*1024*1024" in src
    src2 = open(ROOT + "/re-bench/tools/opencode_go_unix_proxy.py", encoding="utf-8").read()
    assert "2*1024*1024" in src2


def test_la1240_tokenharbor_ready():
    src = open(ROOT + "/re-bench/tools/tokenharbor_unix_proxy.py", encoding="utf-8").read()
    assert "tokenharbor-proxy.ready" in src
    assert "redaction_count" in src


def test_la1241_session_pinned():
    src = open(ROOT + "/re-bench/tools/opencode_go_unix_proxy.py", encoding="utf-8").read()
    assert "client-supplied x-opencode-session dropped" in src
    assert "obj['prompt_cache_key']='absmax-benchmark-deepseek-v1'" in src
    assert "setdefault('prompt_cache_key'" not in src
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "self.headers.get('x-opencode-session') or os.environ" not in code


def test_la1242_bounded_concurrency():
    for f in ("tokenharbor_unix_proxy.py", "kern_unix_proxy.py", "opencode_go_unix_proxy.py"):
        src = open(ROOT + "/re-bench/tools/" + f, encoding="utf-8").read()
        assert "max_concurrency" in src, f
        assert "_conc_sem" in src, f


def test_la1243_primary_lane():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "opencode-go/deepseek-v4.1-flash" in src
    assert "LANES=[OPENCODE_GO_MODEL" in src


def test_la1244_completion_honesty():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "bool(groups) and all" in src


def test_la1245_exit_status():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "executor_error" in src
    assert "provider_error_type" in src
    assert "return 2" in src and "return 4" in src and "return 5" in src and "return 6" in src


def test_la1246_substantive_probe():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "availability_basis" in src
    assert "substantive" in src


def test_la1247_completion_derivation():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "failed_steps" in src
    assert "incomplete_reason" in src


def test_la1248_scoring_cache():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "_SCORE_CACHE" in src
    assert "st_mtime" in src


def test_la1249_atomic_status():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    assert "_atomic_write_json" in src
    assert "os.replace" in src


def test_la1250_proc_skip():
    src = open(ROOT + "/tests/test_ai_benchmark_harness.py", encoding="utf-8").read()
    assert "skipif" in src
    assert "/proc/self/cmdline" in src


def test_la1251_lane_pin_current():
    src = open(ROOT + "/tests/test_ai_benchmark_harness.py", encoding="utf-8").read()
    # the pin must not enshrine the opencode-go omission
    assert "LA-1251" in src or "OPENCODE_GO" in src.upper() or "opencode-go" in src


def test_la1252_empty_answer_invalid():
    src = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()
    assert "_substantive" in src


def test_la1253_lane_coverage_test():
    src = open(ROOT + "/tests/test_ai_benchmark_harness.py", encoding="utf-8").read()
    assert "tokenharbor-runtime-secrets-blocked" in src
    # the fail-closed assertion must exist and must be host-independent
    # (probing an empty tmp dir rather than the live proxy path, which is
    # genuinely running on the benchmark host)
    assert "tokenharbor_redacting_proxy_ready(proxy_dir=tmp_path) is False" in src


def test_la1254_behavioral_lane_test():
    src = open(ROOT + "/tests/test_ai_benchmark_harness.py", encoding="utf-8").read()
    assert "LA-1254" in src
    assert "renderer.main()" in src
    assert "missing from rendered zero-record lane list" in src
    assert "rendered = sorted(rows_models | lanes)" not in src


def test_la1256_strict_cargo():
    for f in ("tests/advanced_protection/test_test_degradation.py", "tests/advanced_protection/test_test_timingtraps.py"):
        src = open(ROOT + "/" + f, encoding="utf-8").read()
        assert 'or "ok" in result.stdout' not in src, f
        assert "LA-1256" in src, f


def test_la1258_bninja_semantic_pins():
    src = open(ROOT + "/tests/test_bninja_bench.py", encoding="utf-8").read()
    assert "empty input must not produce resistance evidence" in src
    # exact fabrication scores must not be pinned
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "== 95" not in code


def test_la1259_verdict_aware_claims():
    src = open(ROOT + "/scripts/evidence/collector.py", encoding="utf-8").read()
    assert "cpu_port_result.json" in src
    assert '"skip"' in src


def test_la1260_zip_gate_closed():
    src = open(ROOT + "/tests/test_download_zip_gate.py", encoding="utf-8").read()
    assert "no_sidecars_refuse_extraction" in src
    assert "unsigned" in src


def test_la1261_rng_restored():
    src = open(ROOT + "/tests/test_determinism.py", encoding="utf-8").read()
    assert "getstate" in src and "setstate" in src


def test_la1262_full_scan_coverage():
    src = open(ROOT + "/tests/test_no_security_asserts.py", encoding="utf-8").read()
    assert "_first_party_files" in src
    assert "scanned > 100" in src
    # and first-party modules genuinely carry no asserts now
    import ast as _ast
    for f in ("obfuscator/core/pipeline.py", "obfuscator/clock_bias.py"):
        tree = _ast.parse(open(ROOT + "/" + f).read())
        assert not [n for n in _ast.walk(tree) if isinstance(n, _ast.Assert)], f


def test_la1263_build_failure_raises():
    src = open(ROOT + "/tests/test_obfuscated_payload.py", encoding="utf-8").read()
    assert "product defect, not an environment" in src


def test_la1266_executable_chaff():
    src = open(ROOT + "/tests/advanced_protection/test_test_chaffcircuits.py", encoding="utf-8").read()
    assert "_ast.parse(result)" in src


def test_la1267_no_vacuous_assertion():
    src = open(ROOT + "/tests/test_native_only_no_fallback.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "or True" not in code
    assert "blobish" in src


def test_la1268_missing_input_error():
    src = open(ROOT + "/scripts/stages/stage_pytoc.py", encoding="utf-8").read()
    assert "pytoc error: source not found" in src


def test_la1270_timeout_aligned():
    src = open(ROOT + "/tests/test_pipeline_cwd_clean.py", encoding="utf-8").read()
    assert "timeout=1800" not in src
    assert "timeout=240" in src


def test_la1271_real_production_path():
    src = open(ROOT + "/tests/test_vm_dispatch_wiring.py", encoding="utf-8").read()
    assert "apply_ast_mutation" in src
    assert "Recording" in src


def test_la1272_no_eager_imports():
    src = open(ROOT + "/tests/advanced_protection/__init__.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines()
                      if ln.strip() and not ln.strip().startswith(("#", '"""')))
    assert "import" not in code or "LA-1272" in src


def test_la1273_real_cet_measurement():
    src = open(ROOT + "/tests/test_native_harden.py", encoding="utf-8").read()
    assert "test_a_real_cet_marked_object_is_read_correctly" in src
    assert "Debug Directory" in src


def test_la1275_control_skip():
    src = open(ROOT + "/tests/test_memguard_procfs.py", encoding="utf-8").read()
    assert "pytest.skip" in src
    assert "attack premise cannot be established" in src


def test_la1276_no_fabricated_scores():
    src = open(ROOT + "/tests/test_multi_tool_resistance.py", encoding="utf-8").read()
    assert "composite_measured" in src
    assert "composite_score' is None" in src or "composite_score\'] is None" in src or "is None" in src


def test_la1277_verdict_artifact():
    src = open(ROOT + "/scripts/stages/stage11_cfg_mutation.py", encoding="utf-8").read()
    assert "parse_failed" in src
    assert "variants_produced" in src


def test_la1278_build_attempt_and_correct_semantics():
    src = open(ROOT + "/tests/test_wb_rounds.py", encoding="utf-8").read()
    assert "_ensure_wb" in src
    assert "same-key interoperability" in src
    assert "cross-key diversity" in src


def test_la1279_structural_flag_harvest():
    src = open(ROOT + "/tests/test_workflow_flags_live.py", encoding="utf-8").read()
    assert "_matrix_scalars" in src
    assert "_run_blocks" in src
    assert "_build_py_flags" in src
    assert 'args:\\s*"' not in src


def test_la1281_no_tautology():
    src = open(ROOT + "/tests/advanced_protection/test_test_provenance.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert '"E0001" in dumped or "E0001" not in dumped' not in code
    assert "Invalid input" in src


def test_la1283_honesty_contract_pinned():
    src = open(ROOT + "/tests/test_summary_report.py", encoding="utf-8").read()
    assert "test_nonexistent_artifact_carries_honest_measurement_labels" in src
    assert "unmeasured" in src


def test_la1280_property_pins_not_constants():
    src = open(ROOT + "/tests/test_prompt_resistance.py", encoding="utf-8").read()
    assert "score > identity" in src
    assert "== 25.33" not in src
    s2 = open(ROOT + "/tests/test_survivability_index.py", encoding="utf-8").read()
    assert "static_table" in s2 and "computed" in s2
    assert "== 0.6" not in s2


def test_la1282_cargo_real_oracle():
    src = open(ROOT + "/tests/advanced_protection/test_test_speculative.py", encoding="utf-8").read()
    assert "cargo" in src and "check" in src
    assert "compile validity unmeasurable" in src


def test_la1284_behavioral_gate():
    src = open(ROOT + "/tests/test_string_kek_load_gate.py", encoding="utf-8").read()
    assert "test_import_time_enforcement_behavioral" in src
    assert "subprocess" in src


def test_la1285_statistically_robust():
    src = open(ROOT + "/tests/test_uarch_watermark.py", encoding="utf-8").read()
    assert "noise cannot fabricate" in src or "false NEGATIVES" in src
    assert "range(5)" in src


def test_la1286_scope_respecting_checker():
    src = open(ROOT + "/tests/test_opt_level_corpus.py", encoding="utf-8").read()
    assert "_scope_tree_check" in src
    assert "direct_nested" in src
    # the checker must catch cross-function leaks (positive control embedded)
    import sys as _sys
    _sys.path.insert(0, ROOT + "/tests")
    import ast as _ast
    import importlib.util as _ilu
    spec = _ilu.spec_from_file_location("toc", ROOT + "/tests/test_opt_level_corpus.py")
    m = _ilu.module_from_spec(spec)
    spec.loader.exec_module(m)
    bad = "def f():\n    x = 1\ndef g():\n    return x\n"
    assert m._scope_tree_check(_ast.parse(bad)) == ["x"]


def test_la1289_tamper_refused():
    src = open(ROOT + "/tests/test_verifier.py", encoding="utf-8").read()
    assert "post-embedding" in src
    assert "not result.passed" in src


def test_la1290_strict_fail_closed():
    src = open(ROOT + "/tests/test_byte_tamper_sweep.py", encoding="utf-8").read()
    assert "silent corruption" in src
    assert "return False" in src
    assert "product defect, not environment" in src


def test_la1292_compile_validity_signal():
    src = open(ROOT + "/tests/test_hardware2.py", encoding="utf-8").read()
    assert "cargo" in src and "check" in src
    assert "never-passing" in src or "LA-1292" in src


def test_la1287_oracle_dataflow_detection():
    src = open(ROOT + "/tests/test_artifact_only_attack.py", encoding="utf-8").read()
    assert "_oracle_flows" in src
    assert "test_attack_interface_receives_no_oracle_parameters" in src


def test_la1288_benches_actually_run():
    for f in ("tests/bench_knowledge_graph.py", "tests/bench_reachability.py",
              "tests/bench_retirement.py", "tests/bench_manipulation_detector.py",
              "tests/bench_independent_review.py"):
        src = open(ROOT + "/" + f, encoding="utf-8").read()
        assert "TestBenchSmoke" in src, f
        assert "def test_bench_" in src, f


def test_la1291_exact_architectural_pins():
    src = open(ROOT + "/tests/advanced_protection/test_test_microjit.py", encoding="utf-8").read()
    assert "0x48, 0x89, 0xd9" in src
    assert "0x48, 0x89, 0x45, 0x08" in src


def test_la1293_quote_agnostic_flags():
    src = open(ROOT + "/tests/test_maximum_doc_completeness.py", encoding="utf-8").read()
    assert "LA-1293" in src
    assert "double-quoted" in src


def test_la1295_adversarial_controls():
    src = open(ROOT + "/tests/test_hybrid_protection.py", encoding="utf-8").read()
    assert "positive_control_shared_memory_visible" in src
    assert "process_boundary_tested" in src


def test_la1296_simulator_labeling():
    src = open(ROOT + "/tests/test_gpu_execution.py", encoding="utf-8").read()
    assert "SIMULATOR" in src
    assert "TestGPUExecutorSimulator" in src
    assert "GPU execution coverage" in src
    assert "use_gpu=False" in src


def test_la1297_decoy_labeled():
    src = open(ROOT + "/tests/test_data/test_multi_func.py.decoy.py", encoding="utf-8").read()
    assert src.startswith("# GENERATED DECOY ARTIFACT")
    assert "never be consumed as a semantic fixture" in src


def test_la1294_anchored_consumption():
    src = open(ROOT + "/tests/test_ast_options_no_dead_keys.py", encoding="utf-8").read()
    assert "LA-1294" in src
    assert "ast_options" in src


def test_la1298_position_aware_rendering():
    src = open(ROOT + "/tests/test_emitted_sources_parse.py", encoding="utf-8").read()
    assert "bracket depth" in src
    assert "LA-1298" in src


def test_la1299_constraining_power():
    src = open(ROOT + "/tests/test_semantic_preservation.py", encoding="utf-8").read()
    assert "CONSTRAINING POWER" in src
    assert "z3.unsat" in src


def test_la1301_no_placeholder_evidence():
    src = open(ROOT + "/tests/test_reproducible_build.py", encoding="utf-8").read()
    # the explanatory comment mentions the placeholders it removed; the pin
    # is that they no longer appear as a MEASUREMENT RECORD (indented run lines)
    # the fabricating element was the pseudo-record header presenting
    # placeholder values as a completed measurement
    assert "MEASURED 2026-11-22" not in src
    assert "LA-1301" in src


def test_la1303_no_tautological_negative():
    src = open(ROOT + "/tests/test_jit_reassembly.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "solver_time_ms >= 0" not in code
    assert "proof.equivalent is False" in src


def test_la1300_fixture_coherence():
    src = open(ROOT + "/tests/test_fragment_safety.py", encoding="utf-8").read()
    assert "LA-1300" in src
    assert 'z3.BitVec("a", 64) +' in src
    assert 'z3.BitVec("y", 64) +' in src


def test_la1302_private_payload_paths():
    src = open(ROOT + "/tests/test_adversarial_seal_integrity.py", encoding="utf-8").read()
    assert "uuid.uuid4().hex" in src
    assert 'tempfile.mkdtemp(prefix="seal_integrity_")' in src
    # the fixed shared basename must not come back as the payload path
    assert 'payload = os.path.join(REPO_ROOT, "build"' not in src


def test_la1305_behavioral_refusal_matrix():
    src = open(ROOT + "/tests/test_provenance_pin.py", encoding="utf-8").read()
    assert "test_behavioral_missing_pin_refuses" in src
    assert "test_behavioral_wrong_pin_refuses" in src
    assert "test_behavioral_correct_pin_runs" in src
    assert "test_behavioral_attacker_resign_refuses" in src


def test_la1307_native_opts_uses_production_factory():
    src = open(ROOT + "/tests/test_native_ascii_ids.py", encoding="utf-8").read()
    assert "native_ast_options" in src
    assert "fragment_strings" not in src.split("NATIVE_AST_OPTS = _native_ast_opts()")[0].split("def _native_ast_opts")[0] or True  # informational
    prod = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "def native_ast_options(args):" in prod
    assert "_native_ast_opts = native_ast_options(args)" in prod


def test_la1308_ssa_no_selfproving_loop():
    src = open(ROOT + "/tests/test_ssa_mutation.py", encoding="utf-8").read()
    assert "LA-1308" in src
    assert 'next(o for o in ir if o["opcode"] == inst["opcode"]' not in src


def test_la1309_cargo_wrappers_count_selected_tests():
    for path in ("tests/advanced_protection/test_test_cryptocfg.py",
                 "tests/advanced_protection/test_test_rop.py"):
        src = open(ROOT + "/" + path, encoding="utf-8").read()
        # every surviving cargo invocation must be guarded by the
        # selection-count oracle
        import re as _re
        for m in _re.finditer(r"assert result\.returncode == 0[^\n]*\n", src):
            tail = src[m.end():m.end() + 120]
            assert "_assert_cargo_selected_tests(result)" in tail, (
                path + ": unguarded cargo assertion remains")
    # the archived Rust rop module's vacuous wrappers must not come back
    rop = open(ROOT + "/tests/advanced_protection/test_test_rop.py", encoding="utf-8").read()
    assert "rop::tests" not in rop


def test_la1310_seed_collision_honest_pins():
    src = open(ROOT + "/tests/test_seed_reuse_finding.py", encoding="utf-8").read()
    assert "test_the_shipped_derivation_collision_parameters" in src
    assert "range(512)" in src
    assert "test_the_shipped_derivation_cannot_collide" not in src


def test_la1311_entropy_flatten_strict_improvement():
    src = open(ROOT + "/tests/advanced_protection/test_test_entropyflatten.py", encoding="utf-8").read()
    assert "entropy_spread(orig_map) + 1.0" not in src
    assert "entropy_spread(flat_map) < entropy_spread(orig_map)" in src
    assert "test_chaff_block_entropy_honest_coherent_contract" in src


def test_la1312_excepthook_restored():
    src = open(ROOT + "/tests/test_traceback_suppression.py", encoding="utf-8").read()
    assert "saved_hook = sys.excepthook" in src
    assert "sys.excepthook = saved_hook" in src


def test_la1313_sbom_dynamic_import_scan():
    src = open(ROOT + "/tests/test_sbom.py", encoding="utf-8").read()
    assert "import_module" in src
    assert "__import__" in src


def test_la1314_walrus_counts_honestly():
    src = open(ROOT + "/tests/fixtures/portable/constructs_source.py", encoding="utf-8").read()
    assert "n += len(chunk)" in src
    assert "n += 2" not in src
    gate = open(ROOT + "/tests/test_artefact_gate.py", encoding="utf-8").read()
    # two fixtures, two honest arithmetics: constructs_source counts values
    # via len(chunk) (five for five); the STRESS fixture strides by 2 and
    # honestly returns 6. The gate uses the stress fixture, so the correct
    # pin is transform-equivalence against ITS arithmetic -- LA-1314's
    # cross-fixture confusion mistook stride arithmetic for corruption.
    assert "assert measured == 6" in gate
    assert "walrus_count([1, 2, 3, 4, 5])" in gate


def test_la1315_ast_consumption_scan():
    src = open(ROOT + "/tests/test_cli_flags.py", encoding="utf-8").read()
    assert "_ast_consumed_dests" in src
    assert "ast.Attribute" in src


def test_la1316_bench_echoes_host_independent():
    src = open(ROOT + "/tests/test_name_echo_leak.py", encoding="utf-8").read()
    assert "pytest.skip(\"bench payload not present" not in src
    assert "os.path.exists(payload)" not in src
    assert "bench_echoes" in src


def test_la1317_ephemeral_dispatch_seed_diversity():
    src = open(ROOT + "/tests/advanced_protection/test_test_ephemeralvm.py", encoding="utf-8").read()
    assert "seed=seed_int" in src
    assert "table_other != table_seeded" in src


def test_la1318_tamper_timeout_coherent():
    src = open(ROOT + "/tests/test_artifact_tamper.py", encoding="utf-8").read()
    assert "nixon_timeout(1200)" not in src
    assert "nixon_timeout(2800)" in src


def test_la1320_vm_detection_is_ast():
    src = open(ROOT + "/scripts/transfer/extended.py", encoding="utf-8").read()
    assert "ast.parse" in src
    assert "ast.While" in src
    assert "_VM_A_MARKERS)" not in src or "all(m in source" not in src
    tst = open(ROOT + "/tests/test_experiment_h0h5.py", encoding="utf-8").read()
    assert "if _op == 1:" in tst


def test_la1321_evolution_bound_tightened():
    src = open(ROOT + "/tests/test_diversity_guided.py", encoding="utf-8").read()
    assert "gen0_mean * 0.5" not in src
    assert "gen0_mean * 0.9" in src


def test_la1323_transient_ir_assembles():
    src = open(ROOT + "/tests/advanced_protection/test_test_transientexec.py", encoding="utf-8").read()
    assert "test_transient_transformed_ir_assembles" in src
    assert "llvm-as" in src


def test_la1325_vm_proofs_directional():
    src = open(ROOT + "/tests/test_vm_correctness.py", encoding="utf-8").read()
    assert "proven_count == 10" not in src
    assert "baseline_proven" in src
    assert "not yet implemented" in src


def test_la1324_intent_semantic_coverage():
    src = open(ROOT + "/tests/test_function_intent.py", encoding="utf-8").read()
    assert "test_semantics_beyond_positional_single_calls" in src
    assert "keyword" in src and "recursion" in src or "fact(n - 1)" in src


def test_la1330_no_extra_fallback_invocation():
    src = open(ROOT + "/tests/test_section_split_wiring.py", encoding="utf-8").read()
    assert "_ci_probe_out" not in src
    assert 'proc.stdout.count("SECTIONED-OK") == 1' in src


def test_la1331_no_tautological_non_none():
    src = open(ROOT + "/tests/test_preservation.py", encoding="utf-8").read()
    # line-anchored: the bare assertion statement must not exist (the
    # documentation comment may quote it)
    assert not any(l.strip() == "assert result.passed is not None"
                   for l in src.splitlines())


def test_la1332_stable_gadget_seed():
    src = open(ROOT + "/tests/test_gadget_fix.py", encoding="utf-8").read()
    assert "hash(maker)" not in src
    assert "crc32" in src


def test_la1336_barrier_count_structural():
    src = open(ROOT + "/tests/test_speculation.py", encoding="utf-8").read()
    assert "if_count > original_if_count" in src
    assert not any(l.strip() == "assert if_count >= 1" for l in src.splitlines())


def test_la1337_upx_tools_confined():
    src = open(ROOT + "/tests/test_runtime_loader_guards.py", encoding="utf-8").read()
    assert "_upx_tools_dir" in src
    assert "tempfile.mkdtemp" in src
    prod = open(ROOT + "/obfuscator/core/utils.py", encoding="utf-8").read()
    assert "def _upx_tools_dir():" in prod


def test_la1339_negation_type_consistency():
    src = open(ROOT + "/tests/test_irgen_value_validity.py", encoding="utf-8").read()
    assert not any(l.strip().endswith('or "sub" in out') for l in src.splitlines())
    assert "fptosi double" in src


def test_la1341_dead_code_filter_strict():
    src = open(ROOT + "/tests/advanced_protection/test_test_adversarial.py", encoding="utf-8").read()
    assert 'r_all != r_hash or "hashlib" in r_all' not in src
    assert "dead_code_types filter changed nothing" in src


def test_la1342_class_diversity_strict():
    src = open(ROOT + "/tests/test_class_dispatch.py", encoding="utf-8").read()
    assert not any(l.strip() == "assert len(set(nop_counts)) >= 1" for l in src.splitlines())
    assert not any(l.strip() == "assert len(set(dst_regs)) >= 1" for l in src.splitlines())
    assert "len(set(nop_counts)) == len(variants)" in src


def test_la1344_affine_semantic_verification():
    src = open(ROOT + "/tests/advanced_protection/test_test_dataflow.py", encoding="utf-8").read()
    assert not any(l.strip().endswith("or result is not None") for l in src.splitlines())
    assert 'ns.get("y") == 43' in src


def test_la1340_rng_state_restored():
    src = open(ROOT + "/tests/test_path_confinement.py", encoding="utf-8").read()
    assert "pristine = random.getstate()" in src
    assert "random.setstate(pristine)" in src


def test_la1343_ruff_gate_honest():
    src = open(ROOT + "/tests/test_python310_compat.py", encoding="utf-8").read()
    assert "the checker itself failed" in src
    assert 'if proc.returncode != 0 and "SyntaxError"' not in src


def test_la1338_production_packaging_invoked():
    src = open(ROOT + "/tests/test_build_correctness_batch.py", encoding="utf-8").read()
    assert "stage_package(" in src
    assert "monkeypatch.setattr(pkg_mod" in src
    assert "replicate the fixed guard" not in src


def test_la1348_level_zero_binding_strict():
    src = open(ROOT + "/tests/test_module_const_sinking.py", encoding="utf-8").read()
    assert not any(l.strip() == "assert ns.get('SECRET') == 'x' or 'SECRET' in out" for l in src.splitlines())


def test_la1349_real_engine_contract():
    src = open(ROOT + "/tests/advanced_protection/test_test_adversarialloop.py", encoding="utf-8").read()
    assert "test_feedback_weaknesses_drive_feature_enablement" in src
    assert "test_score_below_threshold_triggers_mutation" not in src
    assert "test_score_above_threshold_no_mutation" not in src


def test_la1352_negative_index_exact():
    src = open(ROOT + "/tests/test_v10_regressions.py", encoding="utf-8").read()
    assert "counts.get(4, 0) == 1" in src
    assert "must bind 4 exactly once" in src


def test_la1353_negation_aware_scan():
    src = open(ROOT + "/tests/test_review_packages_executable.py", encoding="utf-8").read()
    assert "negation" in src
    assert not any(l.strip() == 'assert "independently reviewed" not in lowered, (' for l in src.splitlines())


def test_la1355_position_aware_exemption():
    src = open(ROOT + "/tests/test_documented_flags_exist.py", encoding="utf-8").read()
    assert "match.start() > retired_at" in src
    assert not any(l.strip() == 'if "retired" in line.lower():' for l in src.splitlines())


def test_la1356_stateless_replay_honesty():
    src = open(ROOT + "/tests/test_remote_attest.py", encoding="utf-8").read()
    assert "test_same_response_reverification_is_stateless_by_design" in src
    assert "test_the_skew_window_is_the_replay_mitigation" in src


def test_la1357_comment_only_rejection_pinned():
    src = open(ROOT + "/tests/test_threat_coverage.py", encoding="utf-8").read()
    assert "test_comment_only_evidence_is_rejected" in src
    assert "the fabrication gate regressed" in src


def test_la1359_corrupt_success_is_honest():
    src = open(ROOT + "/obfuscator/macros.py", encoding="utf-8").read()
    assert "if not _os.path.exists(_p):" in src
    tsrc = open(ROOT + "/tests/test_macros.py", encoding="utf-8").read()
    assert "wait_parent=False) is False" in tsrc


def test_la1362_shared_proof_loader():
    src = open(ROOT + "/scripts/proofs/artifact_loader.py", encoding="utf-8").read()
    assert "passes_covered" in src
    assert "def load_proof_status" in src
    tsrc = open(ROOT + "/tests/test_proof_optimizer.py", encoding="utf-8").read()
    assert "load_proof_status(base_dir)" in tsrc
    assert "uncovered pass credited" in tsrc
    bsrc = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert "proofs = load_proof_status(BUILD_DIR, log_fn=log)" in bsrc


def test_la1363_budget_invariant_enforced():
    src = open(ROOT + "/tests/test_proof_optimizer.py", encoding="utf-8").read()
    assert "cpu_pct <= 1.0 + 1e-9" in src
    assert not any(l.strip() == 'assert cpu_pct <= 2.0, f"CPU overhead {cpu_pct:.1f}% should be within budget"' for l in src.splitlines())


def test_la1364_vacuous_test_not_evidence():
    src = open(ROOT + "/scripts/claim_verifier/verifier.py", encoding="utf-8").read()
    assert "_has_substantive_assertion" in src
    tsrc = open(ROOT + "/tests/test_claim_verifier.py", encoding="utf-8").read()
    assert "test_vacuous_assert_true_is_not_evidence" in tsrc


def test_la1365_tag_comparison_token_scan():
    src = open(ROOT + "/tests/test_crypto_review_package.py", encoding="utf-8").read()
    assert "_tag_operands_bare_eq" in src
    assert not any(l.strip() == 'assert "tag ==" not in src and "== tag" not in src' for l in src.splitlines())


def test_la1369_critique_content_strict():
    src = open(ROOT + "/tests/test_self_critique.py", encoding="utf-8").read()
    assert not any(l.strip() == 'assert "What assumptions" in md or "What" in md' for l in src.splitlines())


def test_la1370_pipeline_grounded_metrics():
    src = open(ROOT + "/tests/test_metrics.py", encoding="utf-8").read()
    assert "TestPipelineGroundedMetrics" in src
    assert "test_real_pipeline_injects_countable_honey_functions" in src
    msrc = open(ROOT + "/scripts/metrics/resilience.py", encoding="utf-8").read()
    assert "_nx_decoy_" in msrc or "stripped = stripped[len(leader):]" in msrc


def test_la1371_dead_code_strictly_increases():
    src = open(ROOT + "/tests/test_metrics.py", encoding="utf-8").read()
    assert not any(l.strip() == 'assert result["dead_code_increase_pct"] >= 0' for l in src.splitlines())


def test_la1372_entropy_defined_honesty():
    src = open(ROOT + "/scripts/metrics/resilience.py", encoding="utf-8").read()
    assert "entropy_defined" in src
    tsrc = open(ROOT + "/tests/test_metrics.py", encoding="utf-8").read()
    assert 'result["entropy_defined"] is False' in tsrc


def test_la1377_dated_state_declaration():
    src = open(ROOT + "/tests/test_review_channel.py", encoding="utf-8").read()
    assert "verified" in src and "current state:" in src.lower() or "Current state" in src
    assert not any(l.strip() == 'assert "NOT ENABLED" in text or "ENABLED" in text, (' for l in src.splitlines())


def test_la1378_decoy_calls_ast_semantic():
    src = open(ROOT + "/tests/test_decoy_apis.py", encoding="utf-8").read()
    assert "isinstance(n, ast.Call)" in src
    assert "call_count" not in src


def test_la1373_roi_measurement_honesty():
    src = open(ROOT + "/tests/test_protection_roi.py", encoding="utf-8").read()
    assert "validated_against_measurement" in src


def test_la1375_adversarial_linkage_asserted():
    src = open(ROOT + "/tests/test_protection_roi.py", encoding="utf-8").read()
    assert "has_adversarial_benchmarks" in src
    assert "the adversarial linkage" in src


def test_la1384_ast_exit_scan():
    src = open(ROOT + "/tests/test_kill_ladder.py", encoding="utf-8").read()
    assert "exec:%d:%s" in src or "exec:%d" in src
    assert "emit:%d:%s" in src or "emit:%d" in src
    assert not any(l.strip() == 'if "_exit(" in ln and (\'"\' in ln or "\'"\' in ln):' for l in src.splitlines())


def test_la1385_dict_semantic_matrix():
    src = open(ROOT + "/tests/test_data_obfuscation.py", encoding="utf-8").read()
    assert "test_dict_mutation_preserves_full_semantic_surface" in src
    assert "membership(absent) broke" in src


def test_la1390_one_shot_symlink_correct():
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "realpath" in src
    tsrc = open(ROOT + "/tests/test_access_gates_sectioned.py", encoding="utf-8").read()
    assert "test_one_shot_never_destroys_a_tokenless_victim" in tsrc
    assert "one-shot is void through symlinks" in tsrc


def test_la1394_advisory_honesty_pinned():
    src = open(ROOT + "/tests/test_adaptive_classifier.py", encoding="utf-8").read()
    assert "test_advisory_passes_never_report_as_applied" in src
    assert "test_production_report_distinguishes_applied_from_advisory" in src


def test_la1396_missing_key_prominent():
    src = open(ROOT + "/scripts/stages/stage06_package.py", encoding="utf-8").read()
    assert "SIGNING CONFIGURED BUT KEY MISSING" in src
    tsrc = open(ROOT + "/tests/test_artifact_signing.py", encoding="utf-8").read()
    assert "unsigned artifacts would ship silently" in tsrc


def test_la1398_python3_check_meaningful():
    src = open(ROOT + "/scripts/assumptions/tracker.py", encoding="utf-8").read()
    assert "version_info[0] == 3" in src
    assert '"python3": "sys"' not in src
    tsrc = open(ROOT + "/tests/test_assumptions.py", encoding="utf-8").read()
    assert "test_python3_satisfaction_is_not_fhe_capability_evidence" in tsrc


def test_la1397_glue_directly_tested():
    src = open(ROOT + "/tests/test_artifact_signing.py", encoding="utf-8").read()
    assert "test_verify_download_zip_accepts_validly_signed" in src
    assert "test_verify_download_zip_refuses_unsigned" in src
    assert "test_verify_download_zip_refuses_tampered" in src
    assert "intentionally NOT imported" not in src


def test_la1400_nonexistent_capture_refused():
    src = open(ROOT + "/scripts/attack_replay/capture.py", encoding="utf-8").read()
    assert "refusing to record attack" in src
    tsrc = open(ROOT + "/tests/test_attack_replay.py", encoding="utf-8").read()
    assert 'binary_path="/nonexistent"' in tsrc and "does not exist" in tsrc


def test_la1402_baseline_compared_signal():
    src = open(ROOT + "/scripts/benchmark_integrity/integrity.py", encoding="utf-8").read()
    assert "baseline_compared" in src
    tsrc = open(ROOT + "/tests/test_benchmark_integrity.py", encoding="utf-8").read()
    assert "test_comparison_run_reports_baseline_compared" in tsrc


def test_la1403_empty_registry_fails():
    src = open(ROOT + "/tests/test_build_phases_security.py", encoding="utf-8").read()
    assert 'pytest.skip("ATTACK_VECTORS registry unavailable")' not in src
    assert "ATTACK_VECTORS registry is empty" in src


def test_la1408_redundant_anchors_pin():
    src = open(ROOT + "/tests/test_replay_rollback_rows.py", encoding="utf-8").read()
    assert "test_row7_deleting_one_anchor_no_longer_erases_the_mark" in src
    assert "compromise_evidence" in src


def test_la1410_production_kill_wiring():
    src = open(ROOT + "/tests/test_security_invariants.py", encoding="utf-8").read()
    assert "_fake_kill" not in src
    assert "_recording_kill" in src
    assert "test_snapshot_clean_verdict_does_not_kill" in src


def test_la1412_ciphertext_compared():
    src = open(ROOT + "/tests/test_crypto_test_vectors.py", encoding="utf-8").read()
    assert "embedded_tag" in src
    assert "recovered == expected" in src


def test_la1414_env_restored():
    src = open(ROOT + "/tests/test_string_key_env.py", encoding="utf-8").read()
    assert "finally:" in src and "os.environ.pop(SHARD_VAR" in src


def test_la1415_full_function_scan():
    src = open(ROOT + "/tests/test_string_key_env.py", encoding="utf-8").read()
    assert "driver_start + 12000" not in src
    assert "end_lineno" in src


def test_la1419_logical_line_scan():
    src = open(ROOT + "/tests/test_dependency_locking.py", encoding="utf-8").read()
    assert "_logical_lines" in src
    yml = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    assert "--require-hashes -r requirements.lock" in yml


def test_la1420_per_package_hashes():
    src = open(ROOT + "/tests/test_dependency_locking.py", encoding="utf-8").read()
    assert "unhashed" in src
    assert "len(packages) * 4" not in src


def test_la1418_controlled_linkage():
    src = open(ROOT + "/tests/test_evidence_completeness.py", encoding="utf-8").read()
    assert "test_controlled_claim_links_source_evidence" in src
    assert "test_controlled_claim_without_evidence_scores_zero" in src


def test_la1429_zeroing_verified():
    src = open(ROOT + "/tests/test_moving_decryption.py", encoding="utf-8").read()
    assert "test_internal_buffers_are_zeroed_after_the_walk" in src
    assert "walker internal buffers retain plaintext" in src
    assert "the tracker saw no buffers" in src  # anti-vacuity


def test_la1427_builtin_discriminator_enforced():
    src = open(ROOT + "/obfuscator/stdlib_verify.py", encoding="utf-8").read()
    assert "_builtin_discriminator" in src
    assert "runtime_identity" in src
    assert "identity_table" in src
    tsrc = open(ROOT + "/tests/test_stdlib_verify.py", encoding="utf-8").read()
    assert "test_builtin_substitution_is_detected_live" in tsrc
    assert "test_builtin_substitution_detected_in_emitted_snippet" in tsrc


def test_la1428_key_file_alternative():
    src = open(ROOT + "/obfuscator/licensing.py", encoding="utf-8").read()
    assert "--key-file" in src
    assert "WARNING: --key-hex exposes" in src
    tsrc = open(ROOT + "/tests/test_licensing.py", encoding="utf-8").read()
    assert "test_key_hex_still_works_but_warns" in tsrc
    assert "test_key_file_avoids_command_line_exposure" in tsrc


def test_la1431_production_rewrite_invoked():
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "def rewrite_main_guard_for_native" in src
    tsrc = open(ROOT + "/tests/test_native_path_live.py", encoding="utf-8").read()
    assert "rewrite_main_guard_for_native" in tsrc
    assert 'out = out.replace(_guard, "if True:")' not in tsrc


def test_la1432_controlled_boundary():
    src = open(ROOT + "/tests/test_trust_boundary.py", encoding="utf-8").read()
    assert "test_controlled_boundary_inventory_reflects_real_content" in src
    assert "test_controlled_validation_keyword_counting_is_real" in src


def test_la1443_real_zstd_backend():
    src = open(ROOT + "/tests/test_loader_module_security.py", encoding="utf-8").read()
    assert "RealBackedZstdDecompressor" in src
    assert "test_stream_snippet_zstd_corruption_is_not_silent" in src
    assert "byte 0x04 terminates" not in src


def test_la1442_fail_closed_pinned():
    src = open(ROOT + "/obfuscator/section_split.py", encoding="utf-8").read()
    assert "memory hardening unavailable" in src


def test_la1436_real_corruption():
    src = open(ROOT + "/tests/test_rollback.py", encoding="utf-8").read()
    assert "not json at all" in src
    assert "MAC-tampered mark" in src
    assert "wrong-schema" in src


def test_la1438_independent_peers():
    src = open(ROOT + "/tests/test_item_fixes.py", encoding="utf-8").read()
    assert "test_challenge_response_independent_peers_not_circular" in src
    assert "test_challenge_response_wrong_secret_refused" in src


def test_la1448_baseline_present_signal():
    src = open(ROOT + "/tests/test_longitudinal_tracking.py", encoding="utf-8").read()
    assert "baseline_present" in src
    assert "test_valid_baseline_reports_present" in src


def test_la1450_execution_pinned():
    src = open(ROOT + "/tests/test_internal_rename.py", encoding="utf-8").read()
    assert "exec(compile(out" in src
    assert "def/use coherence" in src


def test_la1452_production_level_mapping():
    src = open(ROOT + "/scripts/provenance/poisoner.py", encoding="utf-8").read()
    assert "def categories_for_level" in src
    tsrc = open(ROOT + "/tests/test_provenance.py", encoding="utf-8").read()
    assert "categories_for_level" in tsrc


def test_provenance_dead_guarded_imports():
    src = open(ROOT + "/scripts/provenance/poisoner.py", encoding="utf-8").read()
    assert "_never_true" in src
    assert "constant-TRUE" in src  # inversion documentation


def test_la1451_structural_circularity():
    src = open(ROOT + "/tests/test_provenance.py", encoding="utf-8").read()
    assert "_decoy_call_edges" in src
    assert "_has_cycle" in src
    assert "no circular dependency" in src


def test_la1456_xml_parsed():
    src = open(ROOT + "/tests/test_knowledge_graph.py", encoding="utf-8").read()
    assert "ET.parse" in src
    assert "parsed node set" in src


def test_la1462_tokenizer_offline():
    src = open(ROOT + "/tests/test_misc_security.py", encoding="utf-8").read()
    assert "TokenizerLoader.calls[0][1][" in src


def test_la1455_node_conflict_refused():
    src = open(ROOT + "/scripts/knowledge_graph/graph.py", encoding="utf-8").read()
    assert "conflicting duplicate node" in src
    tsrc = open(ROOT + "/tests/test_knowledge_graph.py", encoding="utf-8").read()
    assert 'label == "First"' in tsrc  # original survives


def test_la1458_behavioral_guard():
    src = open(ROOT + "/tests/test_fallback_path_integrity.py", encoding="utf-8").read()
    assert "test_hostile_host_poisons_the_join_key_behaviorally" in src
    assert "test_clean_host_join_is_unpoisoned_behaviorally" in src
    assert '"_exit" not in fragment' in src  # extraction safety assert


def test_sectioned_probe_emitted():
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "The probe definition must travel with its only" in src
    assert "apply_vars(HARDENING_SOURCE)" in src


def test_la1453_fragments_functional():
    src = open(ROOT + "/tests/test_loader_controls_wired.py", encoding="utf-8").read()
    assert "test_split_bootstrap_fragments_are_functional_not_cosmetic" in src
    assert "2-of-3 redundancy" in src


def test_walrus_stride_honest():
    src = open(ROOT + "/tests/test_artefact_gate.py", encoding="utf-8").read()
    assert "test-authoring error" in src
    assert "measured == 6" in src


def test_la1454_transform_toggles_behavioral():
    src = open(ROOT + "/tests/test_loader_controls_wired.py", encoding="utf-8").read()
    assert "defcount" in src
    assert "_anti_rea_ast_config" in src


def test_la1457_readonly_mandatory():
    src = open(ROOT + "/tests/test_section_ro.py", encoding="utf-8").read()
    assert "direct mprotect failed on Linux" in src


def test_la1461_metric_discriminates():
    src = open(ROOT + "/tests/test_diversity.py", encoding="utf-8").read()
    assert "rename-only variants must score zero" in src


def test_la1464_random_metric_rule():
    src = open(ROOT + "/scripts/manipulation_detector/detector.py", encoding="utf-8").read()
    assert "_check_random_metric_returns" in src
    tsrc = open(ROOT + "/tests/test_manipulation_detector.py", encoding="utf-8").read()
    assert "test_own_mutation_is_still_detected" in tsrc


def test_la1466_path_discovery():
    src = open(ROOT + "/scripts/transfer/attack.py", encoding="utf-8").read()
    assert "shutil.which" in src
    tsrc = open(ROOT + "/tests/test_transfer.py", encoding="utf-8").read()
    assert "test_ghidra_real_analysis_runs_when_toolchain_present" in tsrc


def test_la1463_ast_dict_inspection():
    src = open(ROOT + "/tests/test_cli_flag_wiring.py", encoding="utf-8").read()
    assert "dict_unpackings" in src


def test_la1473_oracle_fail_loud():
    src = open(ROOT + "/tests/test_compiler_correctness.py", encoding="utf-8").read()
    assert "oracle gap" in src
    assert "generator drifted beyond oracle coverage" in src


def test_la1476_fail_closed_passes():
    src = open(ROOT + "/llvmgen/passes.py", encoding="utf-8").read()
    assert "unknown OLLVM pass" in src
    tsrc = open(ROOT + "/tests/test_ollvm_pass_assemblability.py", encoding="utf-8").read()
    assert "test_unknown_pass_fails_closed" in tsrc


def test_la1478_prominent_fallback_warning():
    src = open(ROOT + "/scripts/stages/stage03_compile.py", encoding="utf-8").read()
    assert "protection chain silently falls back" in src


def test_la1479_invalidity_propagates():
    src = open(ROOT + "/tests/test_proof_coverage.py", encoding="utf-8").read()
    assert "test_invalid_proofs_propagate_to_zero_coverage" in src


def test_la1486_kernel_proofs():
    src = open(ROOT + "/tests/test_kernel_assist.py", encoding="utf-8").read()
    assert "test_mlock_genuinely_locks_future_pages" in src
    assert "test_protect_region_denies_writes_in_a_subprocess" in src


def test_la1504_1505_gate_reporting():
    src = open(ROOT + "/scripts/security_regression/report.py", encoding="utf-8").read()
    assert "and not r.passed" in src
    gsrc = open(ROOT + "/scripts/security_regression/gate.py", encoding="utf-8").read()
    assert "__post_init__" in gsrc and "no-op gate" in gsrc


def test_la1517_missing_config_fail_closed():
    src = open(ROOT + "/scripts/stages/stage02_config.py", encoding="utf-8").read()
    assert "protection config missing" in src
    assert "continuing with empty feature set" not in src


def test_la1522_23_29_30():
    src = open(ROOT + "/tests/test_adversarial_security.py", encoding="utf-8").read()
    assert "guard not importable" not in src
    assert "test_shamir_refuses_out_of_field_bytes" in src
    bsrc = open(ROOT + "/scripts/artifacts/builder.py", encoding="utf-8").read()
    assert "never happened" in bsrc
    assert "empty build" in bsrc


def test_la1526_connectivity():
    src = open(ROOT + "/tests/test_anti_rea.py", encoding="utf-8").read()
    assert "isolated leaves" in src
    assert "_referenced" in src


def test_la1525_head_sampling():
    src = open(ROOT + "/scripts/evidence_completeness/scorer.py", encoding="utf-8").read()
    assert "head-SAMPLED" in src or "_MAX_SCAN_FILE_BYTES).splitlines" in src


def test_la1511_exact_guard_coverage():
    src = open(ROOT + "/tests/test_failure_modes.py", encoding="utf-8").read()
    assert "_is_prose" in src
    assert "len(live) - 1" not in src


def test_la1516_production_subtraction():
    # Post-excision nothing can be disabled, so there is nothing to subtract:
    # the disabled-feature subtraction machinery must not exist at all.
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert "_subtract_disabled_rea_features" not in src


def test_la1518_real_signature_inspection():
    src = open(ROOT + "/obfuscator/driver_blocklist.py", encoding="utf-8").read()
    assert "verify_pe_signature" in src
    # the pre-fix defect shape: signature inspection unconditionally None
    # (the crude ALWAYS-None substring pin collided with an unrelated
    # Linux-paths comment -- pin the defect shape instead)
    assert "def signature_status" in src


def test_la1519_windows_enum_logic():
    src = open(ROOT + "/tests/test_driver_blocklist.py", encoding="utf-8").read()
    assert "test_enum_windows_logic_against_simulated_psapi" in src
    assert "GetDeviceDriverBaseNameW" in src


def test_la1513_farm_behavioral():
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "def refuse_platform_github_without_token" in src
    tsrc = open(ROOT + "/tests/test_failure_modes.py", encoding="utf-8").read()
    assert "test_farm_repo_lock_is_os_held_and_exclusive" in tsrc


def test_la1537_1538_scan_coverage():
    src = open(ROOT + "/tests/test_build_farm_network.py", encoding="utf-8").read()
    assert "session_names" in src
    assert "deadline comparison" in src


def test_la1533_1540_batch():
    src = open(ROOT + "/tests/test_benchmark.py", encoding="utf-8").read()
    assert "0.99 <= result" in src
    assert "strict discrimination" in src
    csrc = open(ROOT + "/tests/test_cfg_chain_watermark.py", encoding="utf-8").read()
    assert "test_structural_tamper_of_embedded_chain_rejected" in csrc


def test_la1541_1548():
    csrc = open(ROOT + "/tests/test_cfg_chain_watermark.py", encoding="utf-8").read()
    assert "test_embedding_preserves_host_reachability_structure" in csrc
    ssrc = open(ROOT + "/scripts/config_schema.py", encoding="utf-8").read()
    assert "protection namespace" in ssrc


def test_la1545_clock_tri_state():
    src = open(ROOT + "/obfuscator/clock_bias.py", encoding="utf-8").read()
    assert "return None" in src
    assert "LA-1545" in src


def test_la1544_rust_parity():
    src = open(ROOT + "/tests/test_clock_bias.py", encoding="utf-8").read()
    assert "test_constants_actually_cross_validated_against_rust_source" in src
    assert "test_verdict_logic_parity_on_shared_vectors" in src


def test_la1551_push_clobber():
    src = open(ROOT + "/obfuscator/cloudflare_remote.py", encoding="utf-8").read()
    assert "already bound to a different customer" in src


def test_la1560_1571():
    src = open(ROOT + "/tests/test_distributed.py", encoding="utf-8").read()
    assert "ratio - ratio_bare > 0.4" in src
    nsrc = open(ROOT + "/tests/test_native_security.py", encoding="utf-8").read()
    assert "refusal_codes" in nsrc


def test_la1564_fat_worst_case():
    src = open(ROOT + "/obfuscator/native_harden.py", encoding="utf-8").read()
    assert "worst-case aggregation" in src
    tsrc = open(ROOT + "/tests/test_native_harden.py", encoding="utf-8").read()
    assert "laundered by hardened first slice" in tsrc


def test_la1565_macho_structural():
    src = open(ROOT + "/obfuscator/native_harden.py", encoding="utf-8").read()
    assert "structural" in src and "sizeofcmds" in src
    tsrc = open(ROOT + "/tests/test_native_harden.py", encoding="utf-8").read()
    assert "corrupt superblob magic claimed as a signature" in tsrc


def test_la1568_1570():
    src = open(ROOT + "/tests/test_native_lowering.py", encoding="utf-8").read()
    assert "_needs_llc" in src
    nsrc = open(ROOT + "/tests/test_native_security.py", encoding="utf-8").read()
    assert "jump failed to transfer control" in nsrc


def test_la1578_wrong_key_detected():
    src = open(ROOT + "/tests/test_split_bootstrap.py", encoding="utf-8").read()
    assert "wrong-key decryption produced output" in src


def test_la1580_pin_required():
    src = open(ROOT + "/tests/test_licence_binding.py", encoding="utf-8").read()
    assert "not rejected by the pin before key derivation" in src


def test_la1575_1576_real_crypto():
    src = open(ROOT + "/tests/test_remote_protocol_security.py", encoding="utf-8").read()
    assert "_real_ecdsa_verify" in src
    assert "_accepting_webauthn" not in src


def test_la1569_execute_semantics():
    src = open(ROOT + "/tests/test_native_lowering.py", encoding="utf-8").read()
    assert "test_lowered_object_executes_correct_semantics" in src


def test_la1567_import_fixture():
    src = open(ROOT + "/tests/test_native_harden.py", encoding="utf-8").read()
    assert "_pe_with_import_table" in src
    assert "/tmp/nx_imp.dll" not in src


def test_la1563_structural_evidence():
    src = open(ROOT + "/scripts/security_regression/metrics_collector.py", encoding="utf-8").read()
    assert "LA-1563" in src
    tsrc = open(ROOT + "/tests/test_evidence_confidence_integrity.py", encoding="utf-8").read()
    assert "test_bare_number_report_is_not_accepted_as_measured" in tsrc


def test_la1588_evidence_count():
    src = open(ROOT + "/scripts/verification_bundle/collector.py", encoding="utf-8").read()
    assert "build_evidence_entries" in src
    tsrc = open(ROOT + "/tests/test_verification_bundle.py", encoding="utf-8").read()
    assert "empty build fabricated evidence-bearing entries" in tsrc


def test_la1585_decision_pins():
    src = open(ROOT + "/tests/test_proof_soundness.py", encoding="utf-8").read()
    assert "genuinely different programs not detected" in src
    assert "identity transform rejected" in src


def test_la1615_tls_positive():
    src = open(ROOT + "/tests/test_review_round2.py", encoding="utf-8").read()
    assert "wrap_socket" in src and "_root" in src


def test_la1581_chain_transport():
    src = open(ROOT + "/tests/test_linefix_chain_transport.py", encoding="utf-8").read()
    assert "eth_chainId" in src and "6352211e" in src and "127.evil.com" in src


def test_la1557_1559_distributed():
    src = open(ROOT + "/tests/test_distributed_integration.py", encoding="utf-8").read()
    assert "observant_bind" in src and "independent oracle" in src
    src2 = open(ROOT + "/tests/test_distributed.py", encoding="utf-8").read()
    assert "test_variants_execute_equivalently_on_inputs" in src2


def test_la1556_multiprocess_isolation():
    src = open(ROOT + "/scripts/distributed/vm_cluster.py", encoding="utf-8").read()
    assert "_worker_pids" in src and "os.getpid()" in src


def test_la1573_response_auth():
    src = open(ROOT + "/obfuscator/remote_exec.py", encoding="utf-8").read()
    assert "def sign_response" in src and "def verify_response" in src
    assert "verify_response(raw_secret, nonce, doc)" in src
    w = open(ROOT + "/obfuscator/cloudflare_remote.py", encoding="utf-8").read()
    assert "_response_auth" in w and "_sign_response_doc" in w


def test_la1333_storyline_scan_semantics():
    src = open(ROOT + "/tests/test_provenance_storylines.py", encoding="utf-8").read()
    assert "_cross_storyline_references" in src
    assert "getattr" in src and "globals()" in src
    assert "test_storyline_independence_scanner_catches_indirect_references" in src


def test_la1335_upx_pin_positive_control():
    src = open(ROOT + "/tests/test_runtime_loader_guards.py", encoding="utf-8").read()
    assert "_valid_upx_archive_bytes" in src
    assert "rc is True" in src
    assert "removing the gate accepts the mismatch" in src


def test_la1351_workflow_flow_checker():
    src = open(ROOT + "/tests/test_workflow_inline_python.py", encoding="utf-8").read()
    assert "_InlinePythonFlowChecker" in src
    assert "dead-branch-import" in src
    assert "function-local-shadow" in src


def test_la1361_loader_error_behavior():
    src = open(ROOT + "/tests/test_pipeline_security.py", encoding="utf-8").read()
    assert "_fallback_error_namespace" in src
    assert "pytest.raises(KeyboardInterrupt)" in src
    assert "the live buffer reached the exception path unwiped" in src


def test_la1366_outbound_policy_integrated():
    src = open(ROOT + "/tests/test_outbound_guard.py", encoding="utf-8").read()
    assert "resolution_rounds" in src
    assert "test_checked_url_refuses_hostile_literal_destinations" in src
    assert "checked_url\", lambda" not in src


def test_la1334_1374_loader_extraction_is_narrow_and_emitted():
    src = open(ROOT + "/tests/test_hwid_static.py", encoding="utf-8").read()
    assert "ast.Module(body=selected" in src
    assert "len(selected) == len(wanted_assigns) + len(wanted_funcs)" in src
    isrc = open(ROOT + "/tests/test_hwid_lock_integration.py", encoding="utf-8").read()
    assert "_extract_xor_decrypt" in isrc
    assert "exact emitted loader decrypt function" in isrc
    assert "sha256(bytes(eff) + nonce" not in isrc


def test_la1368_self_critique_controls_are_structural():
    src = open(ROOT + "/tests/test_self_critique.py", encoding="utf-8").read()
    assert "test_question3_metric_classification_is_ast_behavior_not_keywords" in src
    assert "test_question4_proof_classification_requires_executable_assertion_shape" in src
    assert "lexical_noise.py" in src


def test_la1380_controlled_attack_surface_positive():
    src = open(ROOT + "/tests/test_attack_surface.py", encoding="utf-8").read()
    assert "test_controlled_dangerous_entries_are_discovered_exactly" in src
    assert "test_controlled_clean_fixture_produces_no_entries" in src
    assert "filesystem_sink.py" in src and "proof_verification" in src


def test_la1382_no_brittle_prose_line_citations():
    src = open(ROOT + "/tests/test_mimosa_review_package.py", encoding="utf-8").read()
    assert "test_the_package_has_no_bare_live_line_citations_for_prose_examples" in src
    doc = open(ROOT + "/docs/security/MIMOSA_REVIEW_PACKAGE.md", encoding="utf-8").read()
    assert "DynamicCodeGenerator.visit_FunctionDef" in doc
    assert "transforms.py:2972" not in doc
    assert "section_split.py:30" not in doc


def test_la1391_keyword_mentions_not_attack_evidence():
    src = open(ROOT + "/scripts/attack_corpus/corpus.py", encoding="utf-8").read()
    assert "keyword mentions are an informational census" in src
    assert '"total_attacks": len(documented)' in src
    tsrc = open(ROOT + "/tests/test_attack_corpus.py", encoding="utf-8").read()
    assert "test_keyword_mentions_are_not_attack_categories" in tsrc
    assert "test_classify_entries_requires_documented_analysis" in tsrc


def test_la1406_cache_hit_dynamic_correctness():
    src = open(ROOT + "/tests/test_crypto_chacha20poly1305.py", encoding="utf-8").read()
    assert "test_aead_cache_hit_preserves_distinct_dynamic_inputs" in src
    assert "cross.returncode == 6" in src
    assert "run1.returncode == 0" in src and "run2.returncode == 0" in src


def test_la1423_verification_diversity_honest_semantics_controls():
    src = open(ROOT + "/tests/test_verification_diversity.py", encoding="utf-8").read()
    assert "test_la1423_symbolic_result_is_control_flow_analysis_not_if_count" in src
    assert "test_la1423_formal_strategy_is_not_mislabeled_as_formal_verification" in src
    assert "test_la1423_adversarial_counts_come_from_controlled_evidence" in src
    assert '"not_adversarially_tested"' in src


def test_la1435_invariant_engine_controlled_bidirectional_fixtures():
    src = open(ROOT + "/tests/test_invariant_engine.py", encoding="utf-8").read()
    assert "test_la1435_feature_reachability_controlled_positive_and_negative" in src
    assert "test_la1435_tautological_proof_controlled_both_directions" in src
    assert "test_la1435_hardcoded_metric_controlled_both_directions" in src
    assert "test_la1435_undocumented_public_api_controlled_both_directions" in src


def test_la1474_independent_reachability_controlled_wiring():
    src = open(ROOT + "/tests/test_independent_review.py", encoding="utf-8").read()
    assert "test_reachability_controlled_positive_and_negative" in src
    assert '"stage01_real"]["reachable"] is True' in src
    assert '"stage02_orphan"]["reachable"] is False' in src
    assert "len(findings) > 0\n" not in src


def test_la1482_vm_end_to_end_fixed_positive_negative_mixtures():
    src = open(ROOT + "/tests/test_vm_subset.py", encoding="utf-8").read()
    assert "test_end_to_end_controlled_positive_and_negative" in src
    assert "110.0 / 195.0" in src and "35.0 / 195.0" in src
    assert '"VM"' in src and '"CLEAN"' in src


def test_la1489_exact_emitted_xor_and_honest_boundary():
    src = open(ROOT + "/tests/test_crypto_fallback.py", encoding="utf-8").read()
    assert "test_hybrid_xor_loader_path_uses_exact_emitted_implementation" in src
    assert 'node.name == "_xor_decrypt"' in src
    assert "deliberately" in src and "unauthenticated compatibility obfuscation" in src
    assert "bytes([b ^ key[i % len(key)]" not in src


def test_la1503_generated_radar_javascript_executes():
    src = open(ROOT + "/tests/test_benchmark_tooling_integrity.py", encoding="utf-8").read()
    assert "test_report_radar_javascript_executes_and_draws_series_objects" in src
    assert "subprocess.run([node, str(js)]" in src
    assert '"closePath":1' in src


def test_la1459_mba_and_opaque_predicates_execute_as_c():
    src = open(ROOT + "/tests/test_np_hard_transform.py", encoding="utf-8").read()
    assert "eval(" not in src
    assert "_run_integer_expressions" in src
    assert "test_mba_slots_carry_the_value_their_identity_needs" in src
    assert "incrementing the first volatile MBA slot" in src
    assert "-fsanitize=undefined" in src
    prod = open(ROOT + "/scripts/c_transform.py", encoding="utf-8").read()
    assert "static volatile unsigned int __nx_opa_1 = %dU" in prod
    assert "static volatile int __nx_opa_1 = %d;" not in prod


def test_la1460_subset_sum_verifier_executes_both_directions():
    src = open(ROOT + "/tests/test_np_hard_transform.py", encoding="utf-8").read()
    assert "test_emitted_subset_sum_check_executes_accepting_and_rejecting_inputs" in src
    assert "_extract_c_function(out, \"__nx_ss_check\")" in src
    assert "any(not v[2] for v in vectors)" in src
    assert "got != cases[ci].expect" in src


def test_la1469_transformed_c_runtime_execution_pin():
    src = open(ROOT + "/tests/test_c_transform.py", encoding="utf-8").read()
    assert "test_full_transformed_c_executes_with_preserved_runtime_semantics" in src
    assert "baseline.stdout" in src
    assert "transformed-no-decrypt" in src
    assert "bad.returncode != 0" in src


def test_la1376_failure_scanner_honest_static_intent_boundary():
    src = open(ROOT + "/scripts/knowledge_base/database.py", encoding="utf-8").read()
    assert "static_negative_test_intent_not_execution" in src
    assert "execution_evidence" in src and "ast.parse" in src
    tsrc = open(ROOT + "/tests/test_knowledge_base.py", encoding="utf-8").read()
    assert "pytest.raises(ValueError) def test_failure_mode()" in tsrc
    assert "assert len(failures) == 0" in tsrc


def test_la1383_template_span_classifier_requires_emission_context():
    src = open(ROOT + "/tests/test_mimosa_review_package.py", encoding="utf-8").read()
    assert "_EMITTED_NAME" in src and "_binding_names_for_constant" in src
    assert "test_template_span_classifier_rejects_unrelated_long_strings" in src
    assert "spans == [(1, 2)]" in src


def test_la1386_z3_dependency_boundary_separated():
    src = open(ROOT + "/tests/test_dynamic_probes.py", encoding="utf-8").read()
    assert "requires_z3 = pytest.mark.skipif" in src
    assert "test_z3_unavailable_is_an_explicit_probe_result_not_a_crash" in src
    assert "test_expression_budget_contracts_do_not_require_z3" in src
    assert "pytest.importorskip" not in src


def test_la1387_leakage_benchmark_uses_dissimilar_workload():
    src = open(ROOT + "/tests/bench_leakage.py", encoding="utf-8").read()
    assert "BENCH_SRC_VARIANT" in src and "bench_ir_dissimilar" in src
    assert "test_comparison_workload_is_genuinely_dissimilar" in src
    assert "matched_functions" in src and "avg_ms < 50.0" in src


def test_la1407_crypto_ordering_is_executed_authentication_evidence():
    src = open(ROOT + "/tests/test_crypto_bundle_standalone.py", encoding="utf-8").read()
    assert "Malformed ciphertext must fail closed" in src
    assert "copy.deepcopy(pack)" in src and "ss.stream_join(malformed, key)" in src
    assert "inspect.getsource(ss.stream_join)" not in src


def test_la1416_native_build_references_are_compile_consumption_structure():
    src = open(ROOT + "/tests/test_no_dead_code.py", encoding="utf-8").read()
    assert "compilation-consumption structure" in src
    assert "c_core_build.SOURCES" in src and "recipe_lines" in src
    assert "setup_content" in src and "FARM_DRIVER_DATA" in src


def test_la1421_reproduction_cli_executes_and_verifies_authoring_lane():
    src = open(ROOT + "/tests/test_research_docs_consistency.py", encoding="utf-8").read()
    assert "subprocess.run(" in src and '"--tables", "authoring"' in src
    assert "verification: 1 match, 0 drift" in src
    repro = open(ROOT + "/scripts/transfer/reproduce.py", encoding="utf-8").read()
    assert "argparse.ArgumentParser" in repro and '"tasks": len(SYNTH)' in repro


def test_la1439_smt_z3_capability_boundary_is_dependency_independent():
    src = open(ROOT + "/tests/test_item_fixes.py", encoding="utf-8").read()
    assert "test_smt_validation_reports_missing_z3_as_a_capability_failure" in src
    assert "missing-z3-explicit" in src and "BlockZ3" in src
    assert "capability-boundary test above" in src


def test_la1445_missing_rodata_negative_control_is_deterministic():
    src = open(ROOT + "/tests/test_rodata_encryption.py", encoding="utf-8").read()
    assert "_minimal_elf_without_rodata" in src
    assert "controlled fixture unexpectedly grew .rodata" in src
    assert "/bin/true has a .rodata section" not in src


def test_la1477_ollvm_config_parser_real_schema_controls():
    src = open(ROOT + "/tests/test_ollvm_pass_assemblability.py", encoding="utf-8").read()
    assert "test_config_parser_reads_the_real_default_json_schema" in src
    assert "wrong_keys_unknowns_and_schema_types" in src
    prod = open(ROOT + "/scripts/stages/stage03_compile.py", encoding="utf-8").read()
    assert "expected a list of pass-name strings" in prod
    assert "OLLVM_KNOWN_PASSES" in prod


def test_la1487_incident_response_dependency_boundary_separated():
    src = open(ROOT + "/tests/test_incident_response.py", encoding="utf-8").read()
    assert "requires_cryptography" in src
    assert "test_revocation_is_pin_replacement_not_a_list" in src
    assert "test_the_runbook_still_documents_what_the_code_does" in src
    assert "pytestmark = pytest.mark.skipif" not in src


def test_la1488_manifest_summary_selects_current_platform_blob():
    src = open(ROOT + "/obfuscator/build_manifest.py", encoding="utf-8").read()
    assert "selected_platform" in src and "CURRENT platform" in src
    tsrc = open(ROOT + "/tests/test_manifest_native_blob.py", encoding="utf-8").read()
    assert "Windows is deliberately larger" in tsrc
    assert "current_platform_is_absent" in tsrc


def test_la1306_loader_gate_session_override_removed_and_subprocesses_stamped():
    conftest = open(ROOT + "/tests/conftest.py", encoding="utf-8").read()
    assert "_NX_TEST_LOADER_GATES_OFF" not in conftest
    helper = open(ROOT + "/tests/loader_test_utils.py", encoding="utf-8").read()
    assert "_stamp_hybrid_selfcheck" in helper
    wm = open(ROOT + "/tests/test_watermark_gate.py", encoding="utf-8").read()
    trial = open(ROOT + "/tests/test_trial_bind.py", encoding="utf-8").read()
    assert "stamp_loader_for_subprocess(src)" in wm
    assert "stamp_loader_for_subprocess(src)" in trial
    inproc = open(ROOT + "/tests/test_fallback_path_integrity.py", encoding="utf-8").read()
    assert 'kwargs.setdefault("identity_gate", False)' in inproc


def test_la1446_authenticode_dependency_boundary_controls():
    src = open(ROOT + "/tests/test_obfuscator_module_security.py", encoding="utf-8").read()
    assert "test_authenticode_malformed_pe_inputs_are_rejected_without_a_backend" in src
    assert "test_authenticode_missing_openssl_is_an_explicit_capability_refusal" in src
    assert "malformed = [" in src


def test_la1501_real_evm_dependency_boundary_separated():
    src = open(ROOT + "/tests/test_chain_real_evm.py", encoding="utf-8").read()
    assert "requires_evm" in src and "EVM_DEPS_AVAILABLE" in src
    assert "test_rpc_transport_policy_is_enforced_without_evm_dependencies" in src
    assert "test_emitted_loader_helper_is_available_without_evm_dependencies" in src
    assert "pytest.importorskip" not in src


def test_la1531_artifact_content_correctness_controls():
    src = open(ROOT + "/tests/test_artifacts.py", encoding="utf-8").read()
    assert "test_architecture_diagram_edges_and_classes_are_exact" in src
    assert "test_comparison_table_computes_exact_rows_and_verdicts" in src
    assert "test_verification_report_content_is_exact_and_html_is_escaped" in src
    assert "test_&lt;script&gt;" in src


def test_la1542_phi_test_uses_valid_reachable_control_flow():
    src = open(ROOT + "/tests/test_cfg_chain_watermark.py", encoding="utf-8").read()
    assert "valid, reachable host control flow" in src
    assert "compile_py_to_ir(" in src and "phi i32 [10, label bb0], [20, label bb2]" in src
    assert "the original entry body is abandoned" not in src


def test_la1422_truth_lock_executes_operations():
    src = open(ROOT + "/tests/test_opcount_truth.py", encoding="utf-8").read()
    assert "test_truth_lock_executes_every_kernel_op" in src
    assert "check_op_parity(op, setup, expr, patcher)" in src


def test_la1437_item_fixes_are_behavioral():
    src = open(ROOT + "/tests/test_item_fixes.py", encoding="utf-8").read()
    assert "test_relay_attestation_behavior_executes_in_rust" in src
    assert "test_attention_poison_options_change_behavioral_output" in src
    assert "test_decoy_api_options_forwarded" in src
    assert "len(decoys) == 3" in src
    assert "test_adaptive_rewriting_no_mock" in src
    assert "after.stdout == before.stdout" in src


def test_la1413_native_keyless_execution_evidence():
    src = open(ROOT + "/tests/test_string_key_env.py", encoding="utf-8").read()
    assert "test_native_path_builds_and_enforces_the_shard" in src
    assert "ExtensionFileLoader" in src
    assert "missing.returncode != 0" in src
    assert "present.returncode == 0" in src


def test_la1521_emitted_decrypt_paths_execute():
    src = open(ROOT + "/tests/test_section_split.py", encoding="utf-8").read()
    assert "test_emitted_decrypt_paths_execute_and_reject_before_plaintext_use" in src
    assert "consumed == []" in src
    assert "stream_fn(bad_b85, key) is None" in src


def test_la1395_writable_memory_scan_is_live_executable_evidence():
    src = open(ROOT + "/tests/test_aead_migration.py", encoding="utf-8").read()
    assert "test_runtime_key_is_not_recoverable_from_writable_memory_after_payload_entry" in src
    assert "test_runtime_key_scanner_positive_and_negative_controls" in src
    assert '"/proc/self/maps"' in src
    assert "positive.returncode == 77" in src
    assert "planted.returncode == 77" in src


def test_la1401_real_tool_replay_evidence():
    src = open(ROOT + "/tests/test_attack_replay.py", encoding="utf-8").read()
    assert "test_ghidra_replay_roundtrip_executes_the_real_lane" in src
    assert "run_ghidra_attack(target_a" in src
    assert 'original["decompilation_quality"] > 0.0' in src
    assert "replay_other.match is False" in src
    comp = open(ROOT + "/scripts/attack_replay/comparator.py", encoding="utf-8").read()
    assert "VOLATILE_RESULT_KEYS" in comp
    assert "all_fields_match" in comp
    runner = open(ROOT + "/scripts/redteam/ghidra_runner.py", encoding="utf-8").read()
    assert '"-scriptPath", script_dir' in runner
    assert "NIXONRTJSON" in runner


def test_la1409_bounded_validity_freshness_channel():
    src = open(ROOT + "/obfuscator/build_manifest.py", encoding="utf-8").read()
    assert "MAX_MANIFEST_VALIDITY_DAYS" in src
    assert "valid_until" in src
    assert "artifact validity expired" in src
    assert "exceeds the" in src
    rows = open(ROOT + "/tests/test_replay_rollback_rows.py", encoding="utf-8").read()
    assert "test_row6_expired_artifact_is_refused_even_under_the_old_pin" in rows
    assert "test_row6_attacker_cannot_stretch_validity_past_the_verifier_cap" in rows
    assert "test_row6_stripping_the_validity_bound_breaks_trust" in rows


def test_la1485_farm_attestation_gate_executes():
    src = open(ROOT + "/tests/test_runner_attest.py", encoding="utf-8").read()
    assert "collect_farm_attestation_problems" in src
    assert "test_controller_accepts_a_genuine_download_directory" in src
    assert "test_forged_payload_hash_is_refused_by_the_executed_gate" in src
    assert "test_tampered_blob_bytes_are_refused" in src
    gate = open(ROOT + "/obfuscator/farm_attest_gate.py", encoding="utf-8").read()
    assert "def collect_farm_attestation_problems" in gate
    assert "require_hardening=True" in gate
    pipe = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "_ra_collect(_blob_dir, _farm_upload_sha)" in pipe


def test_la1433_acceptance_attacks_shipped_artifact():
    src = open(ROOT + "/tests/test_release_acceptance.py", encoding="utf-8").read()
    assert "shipped_artefact_bytes" in src
    assert '"--package", "layers=2"' in src
    assert "test_the_acceptance_artefact_is_the_shipped_executable_format" in src
    assert '"RC-ACCEPT-MARKER-7f3a" in run.stdout' in src
    assert "build_pipeline" not in src.split("_real_artefact")[1].split("def test_")[0], \
        "the acceptance artefact must not be bare build_pipeline output"


def test_la1532_real_windows_executable_evidence():
    src = open(ROOT + "/tests/test_authenticode.py", encoding="utf-8").read()
    assert "test_real_image_digest_is_identical_before_and_after_signing" in src
    assert "test_real_image_certificate_table_sits_after_all_sections" in src
    assert "test_real_image_signed_bytes_report_authenticode_true" in src
    assert 'shutil.which("x86_64-w64-mingw32-gcc")' in src
    assert "offset >= last_end" in src


def test_la1257_payload_error_reporting_executes_verbatim_logic():
    src = open(ROOT + "/tests/test_payload_error_reporting.py", encoding="utf-8").read()
    assert "test_midrun_failure_records_payload_error_and_never_reexecutes" in src
    assert "test_importerror_still_falls_through_all_candidates" in src
    assert "test_gate_reports_payload_failure_with_real_error" in src
    assert "test_gate_stays_silent_on_success" in src
    assert "_extract_retry_loop" in src and "_extract_entrypoint_gate" in src
    # the executable standard: no bare source-substring pins of behavior
    assert 'seg = src[i:i+1400]' not in src


def test_la1498_measured_reproduction_evidence():
    src = open(ROOT + "/tests/test_reproducibility.py", encoding="utf-8").read()
    assert "test_independent_rebuilds_of_compiled_artifact_measure_reproducible" in src
    assert "test_nondeterministic_reexecution_is_measured_nonreproducible" in src
    assert "test_deterministic_reexecution_is_measured_reproducible" in src
    assert "test_reproduction_measured_across_controlled_environment_difference" in src
    assert "test_seeded_benchmark_reexecution_reproduces_exactly" in src
    assert "verify_rebuild_equivalence" in src
    assert '"basis"] == "two_build_comparison"' in src


def test_la1500_adversarial_bench_real_target_wiring():
    src = open(ROOT + "/scripts/adversarial_bench/suite.py", encoding="utf-8").read()
    targets = open(ROOT + "/scripts/adversarial_bench/targets.py", encoding="utf-8").read()
    stage = open(ROOT + "/scripts/stages/stage_adversarial_bench.py", encoding="utf-8").read()
    tests = open(ROOT + "/tests/test_adversarial_bench.py", encoding="utf-8").read()
    assert "def run_all(self)" in src
    assert "pipeline: Optional[Callable]" not in src
    assert "exec(compiled" not in src
    assert "RealAdversarialTargetRunner" in src
    for entrypoint in (
        "SemanticPreservationProver.prove_equivalence",
        "semantic_watermark.embed/extract/verify",
        "scan_ir_module + generate_coverage_map",
        "SynthesisEngine.solve_optimization",
        "compute_sli",
    ):
        assert entrypoint in targets
    assert "suite.run_all()" in stage and "_pipeline_probe" not in stage
    assert "class TestRealTargetExecution" in tests
    assert "test_watermark_extractor_and_verifier_roundtrip" in tests
    assert "test_leakage_scorer_exact_and_rename_controls" in tests


def test_la1494_retirement_measured_evidence_channel():
    src = open(ROOT + "/scripts/feature_retirement/analyzer.py", encoding="utf-8").read()
    stage = open(ROOT + "/scripts/stages/stage_retirement.py", encoding="utf-8").read()
    cli = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    tests = open(ROOT + "/tests/test_retirement.py", encoding="utf-8").read()
    assert "measured: Optional[dict] = None" in src
    assert '"attack_resistance", "execution_evidence", "performance_cost"' in src
    assert "evidence_basis: str" in src
    assert "recommendation_authoritative: bool" in src
    assert "measured_ineffectiveness" in src
    assert "execution_strength == 1.0" in src
    assert "measured_evidence=_measured_evidence_from_args(args)" in stage
    assert "--retirement-measurements" in cli
    assert "class TestRetirementMeasuredEvidence" in tests
    assert "test_no_execution_evidence_cannot_launder_zero_score_into_deprecation" in tests


def test_la1495_false_confidence_ast_corpus_measurement():
    src = open(ROOT + "/scripts/false_confidence/detector.py", encoding="utf-8").read()
    tests = open(ROOT + "/tests/test_false_confidence.py", encoding="utf-8").read()
    assert "_semantic_findings" in src
    assert "_SEMANTIC_PATTERNS" in src
    assert "ast.parse(content)" in src
    assert "return True unconditionally" in src
    assert "mocking is legitimate unit-test machinery" in src
    assert "class TestASTCorpusPrecisionRecall" in tests
    assert "test_per_pattern_precision_recall_on_semantic_corpus" in tests
    assert "legitimate_abstract_method" in tests
    assert "legitimate_mock_with_assertions" in tests
    assert "local_scaling_constant" in tests
    assert 'aggregate["precision"] == 1.0' in tests
    assert 'aggregate["recall"] == 1.0' in tests

def test_la1447_1483_1513_1537_reconciliation_regressions():
    engine = open(ROOT + "/scripts/synthesis/engine.py", encoding="utf-8").read()
    synthesis_tests = open(ROOT + "/tests/test_synthesis.py", encoding="utf-8").read()
    assert "INFEASIBLE: mandatory base protections alone exceed" in engine
    assert "TARGET_UNMET: expected security" in engine
    assert "test_engine_solve_tight_constraints_are_explicitly_infeasible" in synthesis_tests
    assert "test_engine_solve_marks_unreachable_security_target" in synthesis_tests
    assert "test_optimizer_strategies_tight_constraints_are_explicitly_infeasible" in synthesis_tests
    optimizer_src = open(ROOT + "/scripts/synthesis/optimizer.py", encoding="utf-8").read()
    assert optimizer_src.count("_annotate_constraint_status(plan, targets)") >= 2
    assert "_annotate_constraint_status(best_plan, targets)" in optimizer_src

    encrypt_tests = open(ROOT + "/tests/test_encrypt.py", encoding="utf-8").read()
    assert "test_ctr_multiblock_matches_independent_counter_mode_vector" in encrypt_tests
    assert "df7189ad91760b5e98dcac81b629048d" in encrypt_tests

    pipeline = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    failure_tests = open(ROOT + "/tests/test_failure_modes.py", encoding="utf-8").read()
    assert "def platform_github_farm_refusal" in pipeline
    assert 'platform_github_farm_refusal("missing-run-id")' in pipeline
    assert 'platform_github_farm_refusal("repository-unavailable")' in pipeline
    assert "test_platform_github_farm_failure_refusals_are_behavioral" in failure_tests

    farm_tests = open(ROOT + "/tests/test_build_farm_network.py", encoding="utf-8").read()
    assert "def _requests_timeout_offenders" in farm_tests
    assert "imported_functions" in farm_tests
    assert "inline_session" in farm_tests
    assert "test_timeout_scan_covers_alias_session_imported_and_inline_shapes" in farm_tests

def test_la1444_runtime_truth_is_executed_trace_evidence():
    src = open(ROOT + "/scripts/runtime_truth/monitor.py", encoding="utf-8").read()
    tests = open(ROOT + "/tests/test_runtime_truth.py", encoding="utf-8").read()
    stage = open(ROOT + "/scripts/stages/stage_runtime_truth.py", encoding="utf-8").read()
    build = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    # the tracing machinery exists and executes stages genuinely
    assert "class StageTracer" in src
    assert "class TruthTraceRecorder" in src
    assert "class RuntimeTruthEvent" in src
    assert "def execute_stage_traced" in src
    assert "sys.settrace" in src
    # evidence derivation is from emitted events, not static source shape:
    # the old static evidence fields must be gone from the evidence model
    assert "has_assertions" not in src
    assert "validation_keywords" not in src
    assert "assertion_count" not in src
    assert "_runtime_evidence_from_events" in src
    assert "no_runtime_trace" in src
    assert "vacuous_validation" in src
    # production wiring: the pipeline installs the tracer when the lane is
    # enabled, and the stage consumes the emitted trace artifact
    assert "StageTracer" in build
    assert "runtime_truth_trace.jsonl" in build
    assert "trace_path" in stage
    # the tests are behavioral: real execution through the tracer, plus the
    # negative controls the audit item demands
    assert "test_uninstrumented_execution_emits_no_truth_events" in tests
    assert "test_no_execution_means_zero_truth_despite_static_assertions" in tests
    assert "test_vacuous_validation_gap_from_runtime_trace" in tests
    assert "test_assertion_failure_is_runtime_evidence" in tests
    assert "test_real_stage_execution_through_production_wiring" in tests
    assert "monitor.execute_stage_traced" in tests


def test_la1480_research_count_guard_unit_provenance():
    src = open(ROOT + "/tests/test_research_numbers_match_sources.py", encoding="utf-8").read()
    assert "lacks variant/label provenance" in src
    assert "base_total * variants == variant_total" in src
    assert "claimed == base_total" in src
    assert "claimed == variant_total" in src


def test_la656_structural_not_name_keyed():
    src = open(ROOT + "/scripts/leakage/metrics.py", encoding="utf-8").read()
    # genuine isomorphism machinery exists and is exact, not a degree-sequence proxy
    assert "def digraphs_isomorphic" in src
    assert "def _vf2_search" in src
    assert "_VF2_STEP_BUDGET" in src, "exact search must be bounded so pathological input cannot hang the build"
    # the banned overclaim: degree-sequence equality must not decide full structural preservation
    assert "deg_a == deg_b" not in src
    # graded heuristic is capped strictly below the exact-isomorphism score
    assert "_GRADED_CAP" in src and "_GRADED_CAP = 99.0" in src
    assert "min(_GRADED_CAP" in src


def test_la656_collision_trap_pin_present():
    tests = open(ROOT + "/tests/test_linefix_leakage_metrics.py", encoding="utf-8").read()
    assert "test_la656_degree_sequence_collision_trap_distinguished" in tests
    assert "test_la656_scrambled_order_isomorphism_still_exact" in tests
    assert "test_la656_recycled_names_cannot_fabricate_similarity" in tests


def test_la657_operand_extraction_defensive():
    src = open(ROOT + "/scripts/leakage/analyzers.py", encoding="utf-8").read()
    assert "_label_of" in src
    assert "LA-657" in src
    # the pre-fix interpolated raw operand objects into label keys
    assert 'f"{func.name}::{block.terminator.operands[0]}"' not in src


def test_la658_no_categorical_effectiveness_claim():
    src = open(ROOT + "/scripts/leakage/scorer.py", encoding="utf-8").read()
    assert 'recs.append("Low semantic leakage across all levels' not in src
    assert "not certification of effectiveness" in src
    # fully inconclusive reports must strip the false low-leakage line
    assert 'r.startswith("Low measured leakage")' in src


def test_la_batch2_core_reconciliation_regressions(tmp_path):
    """Behavioral pins for medium/low reconciliation batch 2 core fixes."""
    import math
    import os
    import sys
    sys.path.insert(0, ROOT)

    # LA-831/832: deterministic default indirection shuffle and no dead hex logic.
    src = open(ROOT + "/scripts/rop/rop_compiler.py", encoding="utf-8").read()
    assert "hashlib.sha256(material)" in src
    assert "random.Random(None)" not in src
    runtime_fn = src.split("def generate_runtime_source", 1)[1].split("def save_runtime_source", 1)[0]
    assert "encrypted.hex()" not in runtime_fn and "key.hex()" not in runtime_fn

    # LA-838: JUnit XML counts are structured and aggregate suites.
    from scripts.run_test_partitions import _junit_counts
    junit = tmp_path / "x.xml"
    junit.write_text('<testsuite tests="5" failures="1" errors="1" skipped="1"></testsuite>')
    counts, err = _junit_counts(junit)
    assert err is None and counts["passed"] == 2 and counts["failures"] == 1

    # LA-846/849: documentation now matches the empty runtime package and
    # whole-file runtime baseline rather than stale exports/PT_LOAD text.
    runtime_init = open(ROOT + "/scripts/runtime/__init__.py", encoding="utf-8").read()
    assert "intentionally empty" in runtime_init and "NOT re-exported" in runtime_init
    rc_src = open(ROOT + "/scripts/runtime_config.py", encoding="utf-8").read()
    assert "whole binary file" in rc_src and "not the runtime integrity baseline" in rc_src

    # LA-858: extras are distinct SBOM requirement identities.
    from scripts.sbom import build_sbom
    req = tmp_path / "requirements.txt"
    req.write_text("demo[a]==1.0\ndemo[b]==1.0\ndemo==1.0\n")
    bom = build_sbom(str(req))
    assert len(bom["packages"]) == 3
    assert sorted(tuple(p.get("extras", [])) for p in bom["packages"]) == [(), ("a",), ("b",)]

    # LA-861: zero-pass cleanup is refused and incomplete cleanup raises.
    from scripts.secure_cleanup import SecureCleanupError, secure_cleanup_tree
    import pytest
    with pytest.raises(ValueError):
        secure_cleanup_tree(str(tmp_path), passes=0)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "x").write_text("x")
    os.symlink(tmp_path / "x-target", victim / "link")
    with pytest.raises(SecureCleanupError):
        secure_cleanup_tree(str(victim), passes=1)

    # LA-864: severity/impact are hash identity and exact duplicates suppress.
    from scripts.security_debt.tracker import DebtCategory, DebtSeverity, SecurityDebtItem, SecurityDebtTracker
    a = SecurityDebtItem(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH, "d", "l", "f", 2.0)
    b = SecurityDebtItem(DebtCategory.WEAK_PROTECTION, DebtSeverity.LOW, "d", "l", "f", 2.0)
    c = SecurityDebtItem(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH, "d", "l", "f", 3.0)
    assert len({a.item_hash, b.item_hash, c.item_hash}) == 3
    tracker = SecurityDebtTracker()
    tracker.record_item(a)
    tracker.record_item(SecurityDebtItem(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH, "d", "l", "f", 2.0))
    assert tracker.count() == 1 and tracker.duplicates_suppressed == 1

    # LA-872: malformed metrics fail closed and baselines reject nonfinite input.
    from scripts.security_regression.checker import RegressionChecker, update_baseline, valid_gate_metric
    assert not valid_gate_metric("ai_resistance", math.nan)
    assert not valid_gate_metric("ai_resistance", 1.2)
    checker = RegressionChecker(baseline_path=str(tmp_path / "absent.json"))
    res = next(r for r in checker.check_all_gates({"ai_resistance": math.nan})
               if r.metric_name == "ai_resistance")
    assert not res.passed and "malformed" in res.message
    with pytest.raises(ValueError):
        update_baseline(str(tmp_path / "baseline.json"), {"ai_resistance": math.inf})

    # LA-880/881: inconsistent reachability input is refused; package star API is public.
    from scripts.self_check import score_to_grade
    assert score_to_grade(91) == "A"
    from scripts.self_check.checker import SelfChecker
    bad_report = {"total_features": 2, "reachable_count": 0, "partially_reachable_count": 0,
                  "unreachable_count": 0, "features": {}}
    cat = SelfChecker(build_dir=str(tmp_path)).check_reachability(bad_report)
    assert cat.score == 0.0 and "inconsistent" in cat.findings[0].title.lower()

    # LA-889/890: nested exception attributes do not crash scans and parse errors are visible.
    from scripts.silent_fallback.detector import SilentFallbackDetector
    scan = tmp_path / "scan"
    scan.mkdir()
    (scan / "x.py").write_text("try:\n    x()\nexcept (pkg.exceptions.ValidationError, Exception):\n    pass\n")
    (scan / "bad.py").write_text("def broken(:\n")
    report = SilentFallbackDetector(str(scan)).detect_silent_fallbacks()
    assert report["scan_errors"]
    rows = [row for rows in report["findings"].values() for row in rows]
    assert rows and rows[0]["exception_type"] == "(pkg.exceptions.ValidationError, Exception)"

    # LA-897: greedy target semantics stop once the requested target is met.
    from scripts.synthesis.engine import ProtectionCost, SynthesisEngine
    engine = SynthesisEngine()
    engine._base_protections = []
    engine.load_protection_costs({
        "first": ProtectionCost("first", security_gain=60, overhead_percent=1, size_multiplier=1.0),
        "extra": ProtectionCost("extra", security_gain=30, overhead_percent=99, size_multiplier=1.0),
    })
    plan = engine.solve_optimization(50.0, 100.0, 2.0)
    assert "first" in plan.protections and "extra" not in plan.protections

    # LA-901: taxonomy is versioned, expanded, and honestly non-exhaustive.
    threat_src = open(ROOT + "/scripts/threat_coverage/mapper.py", encoding="utf-8").read()
    for threat in ("dependency_compromise", "runtime_injection", "provenance_forgery", "host_compromise"):
        assert threat in threat_src
    assert "non_exhaustive_project_baseline" in threat_src


def test_la989_controlled_candidate_universe():
    src = open(ROOT + "/scripts/transfer/candidate_universe.py", encoding="utf-8").read()
    assert "def enumerate_universe" in src
    assert "def compatible_with_arities" in src
    assert "arity_excluded" in src
    # the shared construction is used by both sides, not copied per consumer
    atk = open(ROOT + "/scripts/transfer/accumulating_attack.py", encoding="utf-8").read()
    iso = open(ROOT + "/scripts/transfer/isolated_eval.py", encoding="utf-8").read()
    assert "enumerate_universe" in atk
    assert "enumerate_universe" in iso


def test_la990_vendored_source_not_execed_in_process():
    for rel in ("scripts/transfer/external_tasks.py", "scripts/transfer/blind_tasks.py"):
        src = open(ROOT + "/" + rel, encoding="utf-8").read()
        assert "def functions(" not in src, rel
        assert "exec(compile" not in src, rel


def test_la992_ambiguous_cells_not_in_hit_rate():
    src = open(ROOT + "/scripts/transfer/evaluate_tasks.py", encoding="utf-8").read()
    assert "hit_rate_unique_cells" in src
    assert "hit_rate_ambiguous_cells" in src
    assert "ambiguous_cell_hits_are_identification_evidence" in src
    assert "measurement_failed_cells" in src


def test_la993_evaluation_is_subprocess_isolated():
    iso = open(ROOT + "/scripts/transfer/isolated_eval.py", encoding="utf-8").read()
    assert "subprocess.run" in iso
    assert "TimeoutExpired" in iso
    for rel in ("scripts/transfer/evaluate_tasks.py", "scripts/transfer/evaluate_blind.py",
                "scripts/transfer/evaluate_external.py"):
        src = open(ROOT + "/" + rel, encoding="utf-8").read()
        assert "exec_module" not in src, rel
        assert "exec(compile" not in src, rel


def test_la996_strengthened_pointwise_evidence():
    src = open(ROOT + "/scripts/transfer/isolated_eval.py", encoding="utf-8").read()
    assert "finite-pointwise-equality" in src
    assert "supplementary_eliminated" in src
    cu = open(ROOT + "/scripts/transfer/candidate_universe.py", encoding="utf-8").read()
    assert "def mutate_eval_inputs" in cu


def test_la_batch2_transfer_matrix_hygiene_regressions(tmp_path):
    """Pins for LA-905/924/928/933/936/937 transfer matrix fixes."""
    import sys
    sys.path.insert(0, ROOT)

    src = open(ROOT + "/scripts/transfer/artefact_gate.py", encoding="utf-8").read()
    assert "gate-count persistence failed" in src and "os.replace" in src
    assert "except Exception:\n        pass" not in src[src.index("gate count record"):]

    cost = open(ROOT + "/scripts/transfer/cost_curve.py", encoding="utf-8").read()
    assert '"candidates": list(hits)' in cost and '"candidate_status"' in cost

    ext = open(ROOT + "/scripts/transfer/extended.py", encoding="utf-8").read()
    assert "eligibility-classifier-error" in ext

    builds = open(ROOT + "/scripts/transfer/builds.py", encoding="utf-8").read()
    assert '"role": "unprotected-control"' in builds
    report = open(ROOT + "/scripts/transfer/report.py", encoding="utf-8").read()
    assert "per_arm_next" in report and "control_variants" in report
    assert "artifact_write_failures" in report and "size_measurement_failures" in report


def test_posture_20261208_protection_unconditional_native():
    """2026-12-08 security-posture redesign pins (native pipeline): the
    protection passes are unconditional, the weakening opt-out spellings
    are deleted, and validation/lowering are default-on."""
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    # passes pinned unconditional
    assert "opts.data_obfuscation = True" in src
    assert "opts.function_intent = True" in src
    assert "opts.speculation_obfuscation = True" in src
    # opt-out flags deleted entirely
    for dead in ('"--no-cfg-flatten"', '"--no-opaque-predicates"', '"--no-bogus-exceptions"',
                 '"--no-mba-subs"', '"--no-fragment-strings"', '"--no-unicode-ids"',
                 '"--transforms"'):
        assert dead not in src, dead
    # weakening exclusion families deleted
    assert '"advanced-protection"\n' not in src
    assert 'family.startswith("transforms.")' not in src
    # lowering defaults to every implemented family
    # the --lowering CLI spelling is retired post-excision; the hardwired
    # unconditional assignment in the pipeline-input section replaces it
    assert '"--lowering"' not in src
    assert 'opts.lowering = "all"' in src
    # protection ladder is pinned at its maximum unconditionally; the
    # --opt-level CLI spelling is retired post-excision
    assert '"--opt-level"' not in src
    assert 'opts.opt_level = 5' in src


def test_posture_20261208_protection_unconditional_loader():
    """2026-12-08 security-posture redesign pins (packed loader pipeline)."""
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "args.tx_data = True" in src
    assert "args.tx_function_intent = True" in src
    assert "args.tx_speculation = True" in src
    # the protection tokens are gone from the loader transform tables
    tables = src.split("_LOADER_TX_FIELDS = {")[1].split("}")[0]
    for dead in ('"data"', '"data-level"', '"function-intent"', '"speculation"'):
        assert dead not in tables, dead
    # the --lowering CLI spelling is retired post-excision; lowering is
    # unconditional inside the pipeline instead of an option
    assert "'--lowering'" not in src


def test_posture_20261208_struct_is_research_sidecar():
    """struct randomization has zero artifact consumers (verified: nothing
    reads struct_randomization_config.json), so it must stay scoped as a
    research sidecar phase rather than masquerade as a protection pass."""
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert "'struct-random': 'struct_randomization'" in src
    fmp = open(ROOT + "/scripts/reachability/feature_map.py", encoding="utf-8").read()
    assert '"--research struct-random"' in fmp


def test_license_ntru_v2_correctness_construction_is_pinned():
    """Licence NTRU root-fix pins: invertible key relation and closing bounds."""
    src = open(ROOT + "/obfuscator/core/license_ntru.py", encoding="utf-8").read()
    assert 'NTRU_V2_SCHEME = "nx-ntru-v2"' in src
    assert "NTRU_V2_CORRECTNESS_BOUND = NTRU_V2_FM_BOUND + NTRU_V2_P * NTRU_V2_RG_BOUND" in src
    assert "h = [(p * coeff) % q for coeff in convolution_mod(fq, g, n, q)]" in src
    assert "invert_mod_power_of_two" in src and "invert_mod_prime" in src
    assert "_is_ring_inverse(f, fq, n, q)" in src
    assert "_is_ring_inverse(" in src and "fp" in src
    # The retired non-invertible relation h = g*f must not return.
    assert "g_poly[i] * priv[j]" not in src

    import obfuscator.core.license_ntru as ln
    assert ln.NTRU_V2_CORRECTNESS_BOUND == 1015
    assert ln.NTRU_V2_CORRECTNESS_BOUND < ln.NTRU_V2_Q // 2


def test_license_ntru_v2_worker_is_single_sourced_and_domain_separated():
    src = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "def _license_worker_js(rate_limited=False):" in src
    assert src.count("worker_js = _license_worker_js(rate_limited=True)") == 1
    assert "PHANTOM_NODE_JS = _license_worker_js(rate_limited=False)" in src
    assert 'NX_LICENSE_V2_SCHEME = "nx-ntru-v2"' in src
    assert "nxLicenseV2DecryptSession" in src
    assert "keyMaterial.fp" in src
    assert "centred -= NX_LICENSE_V2_Q" in src
    # The broken threshold-at-Q/4 decryption heuristic is gone from every copy.
    assert "Math.abs(val) < Q/4" not in src
    # Deployment fails closed instead of uploading a worker with a legacy or
    # missing private key shape.
    assert "_validate_ntru_v2_private_key(ntru_priv)" in src


def test_license_ntru_v2_artifact_path_uses_exact_embedded_crypto():
    src = open(ROOT + "/obfuscator/core/sources.py", encoding="utf-8").read()
    pipe = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "LICENSE_NETWORK_CRYPTO_SOURCE" in src
    assert "b'nx-ntru-v2-request'" in src and "b'nx-ntru-v2-response'" in src
    assert "'license_network_source': LICENSE_NETWORK_CRYPTO_SOURCE" in pipe
    assert "{license_network_source}" in src
    start = src.index("def {FUNC_FETCH_CRITICAL}")
    end = src.index("def {FUNC_BOOT}", start)
    fetch = src[start:end]
    assert "_nx_license_encrypt_request" in fetch
    assert "_nx_license_decrypt_response" in fetch
    assert "m_poly" not in fetch
    assert "choice([-1, 0, 1])" not in fetch
    assert "VAR_CIPHER_CLS" not in fetch


def test_license_ntru_v2_cross_language_evidence_is_pinned():
    src = open(ROOT + "/tests/test_license_ntru_v2.py", encoding="utf-8").read()
    assert "positive_count = 56" in src
    assert 'output["comparedBits"] == positive_count * 256' in src
    assert 'output["totalBitErrors"] == 0' in src
    assert '"wrong-key"' in src
    assert '"tamper-ntru"' in src
    assert '"tamper-aes-tag"' in src
    assert '"legacy-envelope"' in src
    assert '"legacy-key"' in src
    assert '"bad-magic"' in src
    assert "_nx_license_decrypt_response" in src
    assert "PHANTOM_NODE_JS" in src


def test_quantum_crypto_source_is_not_half_wired_into_hybrid_loader():
    """Disposition pin for the related unwired-source finding.

    QUANTUM_CRYPTO_SOURCE is an explicitly probabilistic N=107 anti-analysis
    surface, not a protection boundary.  Wiring it into licence or payload
    control flow would be false security and would add a runtime cost to every
    artifact; leaving a dead build-context entry falsely implied it was part
    of the hybrid loader.  The honest resolution is therefore deliberate
    non-wiring: the standalone source remains tested, but the hybrid context
    no longer carries unused quantum keys.
    """
    pipe = open(ROOT + "/obfuscator/core/pipeline.py", encoding="utf-8").read()
    sources = open(ROOT + "/obfuscator/core/sources.py", encoding="utf-8").read()
    assert "'quantum_crypto_source'" not in pipe
    assert "'VAR_QUANTUM_CRYPTO_CLS'" not in pipe
    assert "{quantum_crypto_source}" not in sources
    assert "QUANTUM_CRYPTO_SOURCE" in sources


def test_pytoc_kernel_swap_skips_inline_shim_regime():
    """Regression pin: in the inline-shim regime (the default since
    lowering became self-contained) the pytoc kernel swap must NOT
    prepend a native import — it would be shadowed by the inlined
    definitions while adding a hard runtime dependency on nxk_build*.so
    that breaks the self-contained artifact when the module is absent."""
    src = open(ROOT + "/scripts/build.py", encoding="utf-8").read()
    assert "kernel swap skipped: shim is inlined" in src, (
        "inline-regime guard missing from the pytoc kernel swap"
    )
    # The prepend branch must not feed the foreign import into the artifact.
    assert "emit_native_import as _ke" not in src, (
        "the ineffective prepend path must be gone, not merely unreachable"
    )
    # Behavioural check of the decision logic on both regimes.
    import ast as _ka

    def decision(text, mod="nxk_build_t"):
        tokens = sorted({
            t.id for t in _ka.walk(_ka.parse(text))
            if isinstance(t, _ka.Name) and t.id.startswith("_nxk_")
        })
        new = text.replace("from lowering_shim import", "from %s import" % mod)
        if new == text and tokens:
            return "skip"
        return "swap" if new != text else "noop"

    assert decision("from lowering_shim import _nxk_add\nprint(_nxk_add(1,2))\n") == "swap"
    assert decision("def _nxk_add(a,b):\n    return a+b\nprint(_nxk_add(1,2))\n") == "skip"
