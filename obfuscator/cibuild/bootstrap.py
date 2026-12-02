"""Cross-platform gh/glab CLI bootstrap — pinned, digest-verified, fail-closed.

The onboarding flow needs the CLI present before auth can start. Downloading
executables is supply-chain-sensitive, so this module NEVER floats on
`latest`: every (tool, os, arch) triple either has a pinned version+sha256
here or the installer refuses with manual instructions — a missing pin is a
loud stop, never a silent skip or an unverified download.

Verification status (honest classification):
- linux-x86_64 glab/gh: install path exercised on the development host
- other platforms: digests pinned from the official release archives,
  install path not yet executed on those OSes — same classification
  discipline as the native matrix before runner verification.
"""
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import tempfile
import urllib.request

# Digests pinned from the official release archives (harvested 2026-12-02).
# The pin is the protection: even a compromised release page or MITM cannot
# substitute bytes once the digest is committed here.
PINS = {
    "gh": {
        "version": "2.62.0",
        "url": "https://github.com/cli/cli/releases/download/v{v}/gh_{v}_{asset}",
        "assets": {
            ("linux", "x86_64"): ("linux_amd64.tar.gz", "41c8b0698ad3003cb5c44bde672a1ffd5f818595abd80162fbf8cc999418446a"),
            ("linux", "arm64"): ("linux_arm64.tar.gz", "a165413209aab98bfb1db9629b97bc9c59778d38bb7378a33a0363cf822e7965"),
            ("darwin", "x86_64"): ("macOS_amd64.zip", "cd547c05c175a79e5af6f95ba4881a11ca550c0ff37a63f234bc5c79a58435d5"),
            ("darwin", "arm64"): ("macOS_arm64.zip", "fdb77f31b8a6dd23c3fd858758d692a45f7fc76383e37d475bdcae038df92afc"),
            ("windows", "x86_64"): ("windows_amd64.zip", "7fd29acdf2714d0129b7aedde215fa12e1cfb3ad5d39280893259bdeeceba209"),
        },
        "bin_relpath": {"linux": "bin/gh", "darwin": "bin/gh", "windows": "bin/gh.exe"},
    },
    "glab": {
        "version": "1.46.1",
        "url": "https://gitlab.com/gitlab-org/cli/-/releases/v{v}/downloads/glab_{v}_{asset}",
        "assets": {
            ("linux", "x86_64"): ("Linux_x86_64.tar.gz", "f7e83a1ed07ab01acfca094b64a4160c074662aea83890481002b840c9f79524"),
            ("linux", "arm64"): ("Linux_arm64.tar.gz", "38a72a2fc542fd110aa3809374639c03a8545851ef4f1b84284780687a93c616"),
            ("darwin", "arm64"): ("macOS_arm64.tar.gz", "935ee0d5dede6a15e9f2932d7ccc781a639389070ec835442349541bc8959cef"),
            ("windows", "x86_64"): ("Windows_x86_64.zip", "8e75f8320b3f04050ea1d56ec0c06039055d061d75a9b15ef2c77458d8aa99ca"),
            # darwin-x86_64: no such asset exists for glab 1.46.1 — fail closed.
        },
        "bin_relpath": {"linux": "bin/glab", "darwin": "bin/glab", "windows": "bin/glab.exe"},
    },
}


class BootstrapError(Exception):
    pass


def _platform_key():
    sysname = platform.system().lower()
    osname = {"linux": "linux", "darwin": "darwin", "windows": "windows"}.get(sysname)
    machine = platform.machine().lower()
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64",
            "aarch64": "arm64"}.get(machine)
    if not osname or not arch:
        raise BootstrapError("unsupported platform: %s/%s" % (sysname, machine))
    return (osname, arch)


def user_bin_dir():
    if platform.system().lower() == "windows":
        return os.path.join(os.path.expanduser("~"), "AppData", "Local", "obfuscator", "bin")
    return os.path.join(os.path.expanduser("~"), ".local", "bin")


def find_cli(tool):
    """Existing install wins — never duplicate what the operator already has."""
    found = shutil.which(tool)
    if found:
        return found
    cand = os.path.join(user_bin_dir(), tool + (".exe" if os.name == "nt" else ""))
    return cand if os.path.isfile(cand) else None


def install_cli(tool, progress=None):
    """Pinned, verified install into the user-local bin dir. Fail-closed:
    unsupported platform or missing pin raises with manual instructions."""
    if tool not in PINS:
        raise BootstrapError("unknown tool %r" % tool)
    existing = find_cli(tool)
    if existing:
        return existing
    key = _platform_key()
    pin = PINS[tool]
    asset = pin["assets"].get(key)
    if asset is None:
        raise BootstrapError(
            "no pinned %s build for %s/%s — install manually from the "
            "official releases and re-run; the installer never downloads "
            "without a committed digest" % (tool, key[0], key[1]))
    fname, want_sha = asset
    url = pin["url"].format(v=pin["version"], asset=fname)
    if progress:
        progress("downloading %s %s for %s/%s" % (tool, pin["version"], key[0], key[1]))
    tmpd = tempfile.mkdtemp(prefix="cli-bootstrap-")
    arc = os.path.join(tmpd, fname)
    try:
        with urllib.request.urlopen(url, timeout=120) as resp, open(arc, "wb") as out:
            shutil.copyfileobj(resp, out)
        got = hashlib.sha256(open(arc, "rb").read()).hexdigest()
        if got != want_sha:
            raise BootstrapError(
                "sha256 mismatch for %s: expected %s, got %s — refusing to "
                "install (possible tampering or upstream re-release)" % (fname, want_sha[:16], got[:16]))
        extract_root = os.path.join(tmpd, "x")
        os.makedirs(extract_root, exist_ok=True)
        # Extraction confined through the project-wide helper: even though the
        # archive is sha256-pinned, a bare extractall violates the tree-wide
        # invariant pinned by tests/test_archive_confinement.py — defense in
        # depth is not optional in this codebase, including for pinned inputs.
        from obfuscator.core.archive_safety import (extract_tar_confined,
                                                    extract_zip_confined)
        if fname.endswith(".zip"):
            extract_zip_confined(arc, extract_root)
        else:
            extract_tar_confined(arc, extract_root)
        osname = key[0]
        rel = pin["bin_relpath"][osname]
        # archives nest under a versioned top dir — find the binary anywhere
        binary = None
        for root, _dirs, files in os.walk(extract_root):
            for f in files:
                if f == os.path.basename(rel):
                    binary = os.path.join(root, f)
                    break
            if binary:
                break
        if not binary:
            raise BootstrapError("archive layout unexpected: no %s inside" % rel)
        dest_dir = user_bin_dir()
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(rel))
        shutil.copyfile(binary, dest)
        if os.name != "nt":
            os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        # execution proof: an installed binary that cannot run is not installed
        ver = subprocess.run([dest, "--version"], capture_output=True, timeout=30)
        if ver.returncode != 0:
            raise BootstrapError("installed %s failed its own --version check" % tool)
        if progress:
            progress("installed %s to %s (digest-verified)" % (tool, dest))
        return dest
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


def ensure_cli(tool, progress=None):
    """The onboarding entry point: present install wins, else pinned install."""
    return find_cli(tool) or install_cli(tool, progress=progress)
