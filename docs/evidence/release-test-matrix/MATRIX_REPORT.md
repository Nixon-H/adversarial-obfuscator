# Release test matrix — machine-verified counts

- **Commit:** `4e188dea3f6599d6971b21058aaac02360cf79a9`
- **Platform:** Linux-7.3.4+deb13-amd64-x86_64-with-glibc2.41
- **Python:** 3.13.5
- **Command:** `python3 full_matrix_driver.py <worktree> <run-dir> — equivalent to the canonical scripts/run_test_partitions.py invocation (same runner, same discovery, NIXON_TEST_TIMEOUT=120) except build-native-loader executes in bounded chunks of ~30 files per pytest process with a 6GB memory watchdog, forced by host RAM (see subchunking_note); driver script preserved alongside the junit evidence`
- **Environment:** requirements.txt + requirements-dev.txt (pinned; see dependency-locking tests)

## Totals

| tests | passed | failures | errors | skipped |
|------:|-------:|---------:|-------:|--------:|
| 36574 | 36561 | 0 | 0 | 13 |

## Per-partition counts

| partition | tests | passed | failures | errors | skipped | xfailed | wall time (s) |
|-----------|------:|-------:|---------:|-------:|--------:|--------:|--------------:|
| build-native-loader | 4930 | 4922 | 0 | 0 | 8 | 0 | 2271 |
| crypto-container | 1523 | 1522 | 0 | 0 | 1 | 0 | 229 |
| distributed-network | 25105 | 25105 | 0 | 0 | 0 | 0 | 63 |
| licensing-updates | 499 | 499 | 0 | 0 | 0 | 0 | 173 |
| security-hardening | 1693 | 1690 | 0 | 0 | 3 | 0 | 996 |
| unit-static | 276 | 276 | 0 | 0 | 0 | 0 | 89 |
| vm-ir-llvm | 2548 | 2547 | 0 | 0 | 1 | 0 | 484 |

## Counting notes
- **xfailed:** counted per-testcase from junit skipped type=pytest.xfail elements
- **xpass:** strict xpass counts as failure by pytest.ini/policy; non-strict xpass is indistinguishable from pass in junit and is included in passed
- **passed:** computed as tests - failures - errors - skipped per junit suite accounting

## Documented exclusions
- **test_data_and_fixtures_dirs:** excluded by pytest.ini norecursedirs — they hold obfuscator fixture OUTPUTS, not tests
- **helper_modules:** tests/loader_test_utils.py, tests/_artifact_run.py — helpers imported by tests, contain no test functions
- **conftest_py:** auto-loaded by pytest itself, not collected as test files
- **discovery_parity:** runner discovery exactly matches pytest python_files = test_*.py bench_*.py; zero genuine test exclusions

## Sub-chunking
build-native-loader was executed in memory-bounded sub-chunks (fresh pytest process every ~30 files, 6GB rss+swap watchdog per chunk) because the monolithic run accumulated >14GB on this 7.6GB host and faced certain OOM; chunking changes only process bundling, not test content or order within the partition file list. The killed monolithic attempt (27% complete, zero failures in completed output) is documented in incident-notes.txt.
- `build-native-loader`: 17 chunk junits

## Skip enumeration (all skips, with reasons)

- `tests.test_ai_benchmark_harness::test_repair_skips_fail_closed_records_without_workspace` — authoritative artifact fixture is unavailable
- `tests.test_ai_benchmark_harness::test_source_assisted_workspace_receives_original_source` — authoritative artifact fixture is unavailable
- `tests.test_ai_benchmark_harness::test_workspace_secret_root_can_be_overridden` — authoritative artifact fixture is unavailable
- `tests.test_core::test_compile_to_marshal` — py_compile.so not found in build/
- `tests.test_emitted_sources_parse::test_emitted_source_block_parses[CYTHON_VM_SOURCE]` — CYTHON_VM_SOURCE is a Cython/C block, not Python
- `tests.test_hardware2.TestSgx::test_sgx_available` — Intel SGX SDK not installed or the sgx feature does not compile on this system
- `tests.test_item_fixes::test_adaptive_classifier_loop_executes_real_iterations` — iterative re-protection compounds memory: iteration N+1 re-protects iteration N's maximal-protection output, so allocation grows geometrically; measured >8.5GB resident+swapped with forward progress c
- `tests.test_memguard::test_hardened_artifact_hides_its_secret_from_a_memory_probe` — set NIXON_E2E_NATIVE=1 for the full build (~60s)
- `tests.test_native_path_live::test_shipped_artifact_runs_the_native_path` — set NIXON_E2E_NATIVE=1 for the full build (~30s)
- `tests.test_nyser::test_314_goldens` — 3.14 goldens need a 3.14 interpreter
- `tests.test_runtime_integrity.TestAgainstTheRealBinary::test_a_patched_binary_is_refused_with_a_non_zero_exit` — relay not built (make relay)
- `tests.test_runtime_integrity.TestAgainstTheRealBinary::test_the_built_relay_passes_its_own_check` — relay not built (make relay)
- `tests.test_section_ro::test_missing_mprotect_returns_false_without_breaking` — mprotect present on this platform

## Reference host
12-core x86_64, 7.6GB RAM + 24GB swap (zram+file); serial execution forced by memory

