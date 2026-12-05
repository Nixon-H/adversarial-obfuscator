"""LA-118 regression pins: every advertised anti-debug check must be a
real detector — no vacuous always-pass entries."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_vacuous_ptrace_check():
    src = open(os.path.join(REPO, "relay", "src", "antidbg.rs")).read()
    assert "fn check_ptrace" not in src, \
        "the vacuous check must not exist — tracerpid covers the surface genuinely"
    assert '("ptrace"' not in src


def test_seccomp_detection_enforces():
    src = open(os.path.join(REPO, "relay", "src", "antidbg.rs")).read()
    idx = src.index("fn check_seccomp")
    block = re.sub(r"//[^\n]*", "", src[idx:idx + 1500])
    # a blocked fork must trigger detection (false), not pass after logging
    err_idx = block.index("Err(e) =>")
    err_block = block[err_idx:err_idx + 500]
    assert "return false" in err_block or "false\n" in err_block, \
        "detection logged-but-passed is the original defect"
    assert "EPERM" in err_block, "errno coverage must include EPERM"


def test_check_count_matches_array():
    src = open(os.path.join(REPO, "relay", "src", "antidbg.rs")).read()
    m = re.search(r"\[AntiDebugCheck; (\d+)\]", src)
    assert m, "array size declaration missing"
    declared = int(m.group(1))
    count = len(re.findall(r'\("(\w+)",\s+check_', src))
    assert declared == count, f"array declares {declared} but {count} entries exist"
