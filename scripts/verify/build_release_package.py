#!/usr/bin/env python3
"""Deterministic release-package builder (external audit remediation 2027-01-01).

The release zip was historically hand-assembled, which produced two audit
findings: content silently dropped by sparse-checkout state, and a packaging
process that was itself not reproducible. This script is the tracked,
deterministic packaging chain:

- enumeration is `git ls-tree` at the exact commit, never the working tree;
- file content is read from git objects in one batch process;
- the manifest is generated from the tracked template with the real commit
  hash substituted;
- zip entries are written sorted, with fixed timestamps and fixed permissions,
  so rebuilding the same commit produces a byte-identical archive.

Usage:
    python3 scripts/verify/build_release_package.py [--commit HEAD] [--out-dir DIR]
"""
import argparse
import io
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TEMPLATE = Path(__file__).resolve().parent / "release_manifest_template.md"

# Deliberate exclusions, mirrored in the manifest text. Keep the two in sync:
# the consistency tests pin this list against the template.
EXCLUDED_PREFIXES = (
    "re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/",
    "re-bench/POSTURE2026_RAW_RESULTS/",
)
EXCLUDED_FILES = {
    "tests/fixtures/portable/constructs_source_Nixon-Enc_Debug_stego.py",
    "tests/fixtures/portable/constructs_source_Nixon-Enc_Debug_Packed_Stego.py",
    "tests/fixtures/portable/constructs_source_Nixon-Enc_Silent_stego.py",
    "tests/fixtures/portable/constructs_source_Nixon-Enc_Silent_Packed_Stego.py",
}
PACKAGE_NAME = "Campaign-G2-complete-2027-01-01"
# Fixed timestamps make the archive byte-reproducible. 2027-01-01 matches the
# package name and the audit date; zip cannot represent earlier than 1980.
ZIP_DATE = (2027, 1, 1, 0, 0, 0)


def git(*args, inp=None):
    return subprocess.run(["git", *args], capture_output=True, cwd=ROOT,
                          input=inp, check=True)


def tree_files(commit):
    out = git("ls-tree", "-r", commit, "--name-only").stdout.decode()
    files = []
    for line in out.splitlines():
        if not line:
            continue
        if any(line.startswith(p) for p in EXCLUDED_PREFIXES):
            continue
        if line in EXCLUDED_FILES:
            continue
        files.append(line)
    return sorted(files)


def read_objects(commit, files):
    """Read file contents from git objects in one batch process."""
    proc = subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, cwd=ROOT)
    out, _ = proc.communicate("".join(f"{commit}:{f}\n" for f in files).encode())
    contents = {}
    pos = 0
    for f in files:
        nl = out.index(b"\n", pos)
        header = out[pos:nl].decode().split()
        size = int(header[-1])
        start = nl + 1
        contents[f] = out[start:start + size]
        pos = start + size + 1
    return contents


def render_manifest(commit, date, matrix_section=""):
    text = TEMPLATE.read_text(encoding="utf-8")
    text = text.replace("{COMMIT}", commit)
    text = text.replace("{DATE}", date)
    if matrix_section:
        text = text.replace("{MATRIX_SECTION}", matrix_section)
    else:
        text = text.replace("{MATRIX_SECTION}\n", "")
        text = text.replace("{MATRIX_SECTION}", "")
    return text


def build(commit, out_dir, matrix_section=""):
    commit = git("rev-parse", commit).stdout.decode().strip()
    files = tree_files(commit)
    contents = read_objects(commit, files)
    manifest = render_manifest(commit, "2027-01-01", matrix_section)
    contents[f"{PACKAGE_NAME}/RELEASE_MANIFEST.md"] = manifest.encode()

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{PACKAGE_NAME}.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(contents):
            arcname = rel if rel.startswith(PACKAGE_NAME) else f"{PACKAGE_NAME}/{rel}"
            info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, contents[rel])
    return zip_path, len(files) + 1


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--out-dir", default=str(ROOT / "build" / "release"))
    parser.add_argument("--matrix-section", default="",
                        help="markdown fragment inserted at the manifest's matrix placeholder")
    args = parser.parse_args(argv)
    zip_path, count = build(args.commit, args.out_dir, args.matrix_section)
    print(f"wrote {zip_path} ({count} package files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
