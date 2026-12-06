"""LA-1240/1243: tokenharbor readiness attestation, watchdog lane completeness."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROXY = open(ROOT + "/re-bench/tools/tokenharbor_unix_proxy.py", encoding="utf-8").read()
WD = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()


def test_1240_ready_file_attested():
    assert "tokenharbor-proxy.ready" in PROXY and "redaction_count" in PROXY, \
        "the harness gate has nothing to judge without attestation (LA-1240)"
    assert "'pid':os.getpid()" in PROXY and "'socket':str(SOCKET_PATH)" in PROXY


def test_1243_primary_lane_present():
    assert "'opencode-go/deepseek-v4.1-flash'" in WD, \
        "the operator-directed primary lane was missing from the watchdog (LA-1243)"
    assert "LANES=[OPENCODE_GO_MODEL" in WD


def test_1243_lane_set_complete():
    assert "TOKEN_FLASH_MODEL='tokenharbor/deepseek-v4.1-flash'" in WD
    assert "TOKEN_FREE_MODEL" in WD and "TOKEN_PAID_MODEL" in WD and "KERN_MODEL" in WD


def test_1243_retired_hy4_not_in_lanes():
    i = WD.index("LANES=[")
    lane_line = WD[i:i + 200].split("\n")[0]
    assert "HY4" not in lane_line, "the retired Hy4 lane must not return"


def test_positive_control_scripts_compile():
    compile(PROXY, 'p', 'exec')
    compile(WD, 'w', 'exec')

def test_1244_completion_requires_evidence():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    import re
    bare = re.findall(r'complete=all\(', src)
    assert not bare, \
        "vacuous all() over empty groups reports completion with zero evidence (LA-1244)"
    assert src.count("complete=bool(groups) and all(") == 2, \
        "both the pre- and post-batch derivations must require non-empty groups"


def test_positive_control_watchdog_compile():
    compile(WD, 'w', 'exec')

def test_1247_completion_derives_from_steps():
    src = open(ROOT + "/re-bench/tools/resume_absmax_benchmark_when_quota.py", encoding="utf-8").read()
    i_fp = src.index("def final_processing")
    body = src[i_fp:i_fp + 3200]
    assert "failed_steps" in body and "complete=not failed_steps and lanes_complete" in body, \
        "completion written regardless of failed verification steps (LA-1247)"
    assert "incomplete_reason" in body


def test_positive_control_watchdog_compiles_clean():
    compile(WD, 'w', 'exec')
