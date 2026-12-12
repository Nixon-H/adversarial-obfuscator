"""Emit the flag argv list for the platform matrix, taken from the catalogue.

The workflow used to hard-code six flags. That duplicated knowledge the catalogue
already has and produced two batches of false failures: --attention-poison was
passed with no fan-out value (build.py exited 2), and one flag was misidentified
as boolean. Deriving the argv here means the matrix cannot drift from the
catalogue.

Prints a JSON array of strings suitable for a GitHub matrix.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flag_catalogue import catalogue  # noqa: E402

# Representative, value-safe options drawn from the live catalogue.  The
# 2026-12 posture excision removed every weakening/protection-tier spelling
# (`--anti-rea-level`, `--include-original`, the `--no-*` opt-outs), so the
# exercisable surface is exactly the operational flags below -- protection
# passes are unconditional and have nothing to sample.  Names are checked
# below and a missing name is an error rather than a silent skip.
WANTED = [
    "--build-id", "--diagnostic", "--optimize", "--seed",
    "--validate", "--vm-dispatch", "--watermark",
]


def main():
    entries = catalogue()
    by_name = {e["flag"]: e for e in entries}
    if "--all" in sys.argv:
        selected = [e for e in entries if e["kind"] != "excluded"]
    else:
        selected = []
        for name in WANTED:
            entry = by_name.get(name)
            if entry is None:
                raise SystemExit("matrix flag %r is not in the live catalogue" % name)
            if entry["kind"] == "excluded":
                raise SystemExit("matrix flag %r is excluded from safe builds" % name)
            selected.append(entry)
    out = [" ".join(entry["argv"]) for entry in selected]
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
