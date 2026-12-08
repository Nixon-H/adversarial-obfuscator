#!/usr/bin/env python3
"""secure_cleanup.py — overwrite-then-unlink a build tree.

Library use:
    from scripts.secure_cleanup import secure_cleanup_tree

CLI use:
    python3 -m scripts.secure_cleanup <dir> [--passes N] [--yes]

LA-859 erasure-scope honesty: user-space overwriting CANNOT guarantee
physical erasure on modern storage.  Wear leveling, compression,
snapshots, copy-on-write filesystems, delayed allocation, and journal
copies can all retain the original bytes regardless of pass count.
This tool makes recovery harder through the filesystem API — it is NOT
a certified secure-erase.  For genuine erasure use hardware-backed
mechanisms (crypto-erase, ATA Secure Erase, full-disk encryption with
key destruction).  Results carry ``erasure_scope`` machine-readably so
no consumer can present this as guaranteed wiping.
"""

from __future__ import annotations

import argparse
import os
import sys


class SecureCleanupError(RuntimeError):
    """Raised when entries survive a secure-cleanup invocation."""

    def __init__(self, result: dict):
        super().__init__("secure cleanup incomplete: " + "; ".join(result.get("errors", [])))
        self.result = result


def _overwrite_file(path: str, passes: int) -> None:
    size = os.path.getsize(path)
    if size <= 0:
        return
    with open(path, "r+b") as f:
        for _ in range(max(0, int(passes))):
            f.seek(0)
            remaining = size
            while remaining > 0:
                chunk = os.urandom(min(remaining, 1024 * 1024))
                f.write(chunk)
                remaining -= len(chunk)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass


def secure_cleanup_tree(root: str, passes: int = 3) -> dict:
    """Walk *root* bottom-up, overwrite+unlink files, then rmdir dirs.

    Never follows symlinks.  LA-861: this is fail-closed API semantics,
    not invitation-shaped structured output a caller can accidentally
    ignore.  ``passes`` must be positive (zero passes is ordinary deletion,
    never secure cleanup), and any skipped/unremoved entry raises
    :class:`SecureCleanupError` after the best-effort walk with the full
    result attached as ``.result``.
    """
    if int(passes) <= 0:
        raise ValueError("secure cleanup requires at least one overwrite pass")
    result: dict = {
        "files": 0,
        "dirs": 0,
        "errors": [],
        # LA-859: machine-readable erasure scope -- overwriting through
        # the filesystem API cannot guarantee physical erasure on
        # CoW/SSD/journaled storage.
        "erasure_scope": "filesystem_api_overwrite_not_physical_erasure_guarantee",
        # LA-860: hard-linked files are detected: overwriting one alias
        # changes all of them but unlinking one leaves data readable
        # through the others -- retention risk surfaced, never hidden.
        "hardlinked_files": [],
    }
    if not os.path.lexists(root):
        result["errors"].append(f"missing dir: {root}")
        result["complete"] = False
        result["security_status"] = "failed-incomplete-cleanup"
        raise SecureCleanupError(result)
    if os.path.islink(root) or not os.path.isdir(root):
        result["errors"].append(f"not a directory: {root}")
        result["complete"] = False
        result["security_status"] = "failed-incomplete-cleanup"
        raise SecureCleanupError(result)
    try:
        for dirpath, dirnames, filenames in os.walk(
            root, topdown=False, followlinks=False
        ):
            for name in filenames:
                fpath = os.path.join(dirpath, name)
                try:
                    # LA-860: a file with multiple hard links is a
                    # retention risk: unlinking this path leaves the
                    # data readable through every other alias.
                    try:
                        if os.stat(fpath, follow_symlinks=False).st_nlink > 1:
                            result["hardlinked_files"].append(fpath)
                    except OSError:
                        pass
                    if os.path.islink(fpath):
                        result["errors"].append(f"skipped symlink: {fpath}")
                        continue
                    if not os.path.isfile(fpath):
                        result["errors"].append(f"skipped non-regular: {fpath}")
                        continue
                    try:
                        _overwrite_file(fpath, passes)
                    except OSError as e:
                        result["errors"].append(f"overwrite failed {fpath}: {e}")
                        continue
                    os.unlink(fpath)
                    result["files"] += 1
                except OSError as e:
                    result["errors"].append(f"{fpath}: {e}")
            for name in dirnames:
                dpath = os.path.join(dirpath, name)
                try:
                    if os.path.islink(dpath):
                        result["errors"].append(f"skipped symlink: {dpath}")
                        continue
                    try:
                        os.rmdir(dpath)
                    except OSError:
                        # Might be non-empty due to skipped symlinks etc.
                        # Leave it; record but keep walking.
                        result["errors"].append(f"rmdir failed (non-empty?): {dpath}")
                        continue
                    result["dirs"] += 1
                except OSError as e:
                    result["errors"].append(f"{dpath}: {e}")
        try:
            os.rmdir(root)
            result["dirs"] += 1
        except OSError as e:
            result["errors"].append(f"rmdir failed {root}: {e}")
    except OSError as e:
        result["errors"].append(str(e))
    result["complete"] = not result["errors"]
    result["security_status"] = "complete" if result["complete"] else "failed-incomplete-cleanup"
    if result["errors"]:
        raise SecureCleanupError(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Securely wipe a directory tree (overwrite with urandom, then unlink)."
    )
    parser.add_argument("dir", help="Directory tree to securely delete")
    parser.add_argument("--passes", type=int, default=3, help="Overwrite passes (default: 3)")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompt")
    args = parser.parse_args(argv)

    if not args.yes:
        try:
            answer = input(f"Securely delete '{args.dir}' with {args.passes} passes? [y/N] ")
        except EOFError:
            answer = "n"
        if answer.strip().lower() not in ("y", "yes"):
            print("Aborted.")
            return 1

    try:
        result = secure_cleanup_tree(args.dir, passes=args.passes)
    except SecureCleanupError as exc:
        result = exc.result
    print(f"files={result['files']} dirs={result['dirs']} errors={len(result['errors'])}")
    for err in result["errors"]:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if os.path.lexists(args.dir) is False else 1


if __name__ == "__main__":
    sys.exit(main())
