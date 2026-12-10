"""LA-1572 pins: key wiping is measured in memory after payload handoff.

The source-order test in ``test_native_security.py`` is only a structural
invariant.  This file compiles a real payload probe, encrypts it with the real
AEAD pipeline, and lets the payload's child scan the payload process's writable
memory for the exact sidecar key after control has reached the payload.  A
deliberately contaminated build is the sensitivity control: the scanner must be
able to find the key when it really is present.
"""

import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

GCC = shutil.which("gcc")
needs_gcc = pytest.mark.skipif(GCC is None, reason="gcc not available")

_PROBE_C = r'''
#define _GNU_SOURCE
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/ptrace.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int read_key(const char *path, unsigned char key[32]) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    size_t got = 0;
    while (got < 32) {
        ssize_t n = read(fd, key + got, 32 - got);
        if (n <= 0) { close(fd); return -1; }
        got += (size_t)n;
    }
    close(fd);
    return 0;
}

static int scan_region(int memfd, unsigned long long start,
                       unsigned long long end, const unsigned char key[32],
                       unsigned long long *hit) {
    const size_t chunk = 65536 + 31;
    unsigned char *buf = malloc(chunk);
    if (!buf) return -1;
    unsigned long long pos = start;
    while (pos < end) {
        size_t want = (size_t)((end - pos) > chunk ? chunk : (end - pos));
        ssize_t n = pread(memfd, buf, want, (off_t)pos);
        if (n <= 0) break;
        for (ssize_t i = 0; i + 32 <= n; ++i) {
            if (memcmp(buf + i, key, 32) == 0) {
                *hit = pos + (unsigned long long)i;
                free(buf);
                return 1;
            }
        }
        if ((size_t)n < want) break;
        if (end - pos <= 31) break;
        pos += (unsigned long long)want - 31;
    }
    free(buf);
    return 0;
}

static int scan_parent(pid_t parent, const char *key_path) {
    unsigned char key[32];
    if (read_key(key_path, key) != 0) return 2;
    if (ptrace(PTRACE_ATTACH, parent, 0, 0) != 0) return 3;
    int status = 0;
    if (waitpid(parent, &status, 0) < 0) return 4;
    char mempath[64];
    snprintf(mempath, sizeof(mempath), "/proc/%d/mem", (int)parent);
    int memfd = open(mempath, O_RDONLY);
    if (memfd < 0) { ptrace(PTRACE_DETACH, parent, 0, 0); return 5; }
    char mapspath[64];
    snprintf(mapspath, sizeof(mapspath), "/proc/%d/maps", (int)parent);
    FILE *maps = fopen(mapspath, "r");
    if (!maps) { close(memfd); ptrace(PTRACE_DETACH, parent, 0, 0); return 6; }
    char line[512];
    int found = 0;
    unsigned long long hit = 0;
    unsigned long long scanned = 0;
    while (!found && fgets(line, sizeof(line), maps)) {
        unsigned long long start = 0, end = 0;
        char perms[5] = {0};
        if (sscanf(line, "%llx-%llx %4s", &start, &end, perms) != 3) continue;
        if (!strchr(perms, 'r') || !strchr(perms, 'w')) continue;
        if (end <= start) continue;
        scanned += end - start;
        if (scan_region(memfd, start, end, key, &hit) == 1) found = 1;
    }
    fclose(maps);
    close(memfd);
    ptrace(PTRACE_DETACH, parent, 0, 0);
    fprintf(stderr, "wipe_scan parent=%d writable_bytes=%llu hit=%llx\n",
            (int)parent, scanned, hit);
    return found ? 43 : 0;
}

int main(int argc, char **argv) {
    char key_path[4096];
    const char *self = (argc > 0 && argv[0]) ? argv[0] : "";
    snprintf(key_path, sizeof(key_path), "%s.key", self);
#ifdef CONTAMINATE_WITH_KEY
    {
        static volatile unsigned char deliberate_storage[32];
        unsigned char loaded[32];
        if (read_key(key_path, loaded) != 0) return 69;
        for (int i = 0; i < 32; ++i) deliberate_storage[i] = loaded[i];
        /* Static volatile storage intentionally remains live across the scan:
         * this is the positive-control contamination the scanner must detect. */
    }
#endif
    pid_t parent = getpid();
    pid_t child = fork();
    if (child < 0) return 70;
    if (child == 0) _exit(scan_parent(parent, key_path));
    int status = 0;
    if (waitpid(child, &status, 0) < 0) return 71;
    if (WIFEXITED(status) && WEXITSTATUS(status) == 0) return 42;
    if (WIFEXITED(status) && WEXITSTATUS(status) == 43) return 43;
    if (WIFEXITED(status) && WEXITSTATUS(status) >= 2 && WEXITSTATUS(status) <= 6)
        return 70 + WEXITSTATUS(status);
    return 78;
}
'''


def _compile_probe(tmp_path, name, contaminated=False):
    source = tmp_path / (name + ".c")
    source.write_text(_PROBE_C, encoding="utf-8")
    binary = tmp_path / name
    command = [GCC, "-O2", "-Wall", "-Wextra"]
    if contaminated:
        command.append("-DCONTAMINATE_WITH_KEY=1")
    command.extend(["-o", str(binary), str(source)])
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return binary


def _encrypt_and_run(binary, tmp_path):
    from encrypt.encrypt import encrypt_binary

    encrypted = tmp_path / (binary.name + ".enc")
    # microjit protection is unconditional post-excision: the scan runs
    # against the shipping protected configuration, not a stripped-down one.
    encrypt_binary(str(binary), str(encrypted), block_size=64)
    return subprocess.run([str(encrypted)], capture_output=True, text=True,
                          timeout=30)


@needs_gcc
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc/pid/mem probe")
def test_payload_memory_does_not_retain_sidecar_key_after_handoff(tmp_path):
    probe = _compile_probe(tmp_path, "wipe_probe_clean")
    clean = _encrypt_and_run(probe, tmp_path)
    if clean.returncode in (72, 73, 74, 75, 76):
        pytest.skip("kernel or ptrace policy does not permit the memory scan: "
                    + clean.stderr[-300:])
    assert clean.returncode == 42, (
        "the exact sidecar key was recoverable from writable payload memory "
        "after handoff, or the encrypted probe did not complete: rc=%s stderr=%s"
        % (clean.returncode, clean.stderr[-600:]))
    assert "writable_bytes=" in clean.stderr


@needs_gcc
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc/pid/mem probe")
def test_memory_scan_positive_control_detects_deliberate_key_retention(tmp_path):
    probe = _compile_probe(tmp_path, "wipe_probe_contaminated", contaminated=True)
    contaminated = _encrypt_and_run(probe, tmp_path)
    if contaminated.returncode in (72, 73, 74, 75, 76):
        # 73 = scan_parent exit 3 = ptrace(PTRACE_ATTACH) refused: yama scope
        # or container seccomp -- environmental, exactly as in the clean-probe
        # test above.  The 2026-12-10 CI lane died here because this tuple
        # drifted out of sync with its sibling (72,73,74,75,76).
        pytest.skip("kernel or ptrace policy does not permit the memory scan: "
                    + contaminated.stderr[-300:])
    assert contaminated.returncode == 43, (
        "the scanner failed to detect a deliberately retained key, so the "
        "negative result in the clean probe would not be evidence: rc=%s stderr=%s"
        % (contaminated.returncode, contaminated.stderr[-600:]))
    assert "hit=" in contaminated.stderr
