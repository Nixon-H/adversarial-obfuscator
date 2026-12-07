#!/usr/bin/env python3
"""Generate a CycloneDX-ish SBOM from requirements.txt pins + installed metadata.

Stdlib only (argparse, json, os, re, datetime, importlib.metadata) — no new
dependencies, no network access. Reads ``requirements.txt`` ``==`` pins and
resolves each version via :mod:`importlib.metadata` (falling back to the pin
when the distribution is not installed in the current environment).

Reproducible-build support: honors ``SOURCE_DATE_EPOCH`` for the ``timestamp``
field (https://reproducible-builds.org/specs/source-date-epoch/). Set it in
CI to get byte-identical SBOM output across runs.

Usage:
    python3 scripts/sbom.py [--requirements requirements.txt]
                            [--output sbom.json]
"""

import argparse
import datetime
import importlib.metadata as metadata
import json
import os
import re
import sys

TOOL_NAME = "nixon-sbom"
TOOL_VERSION = "1.0.0"

# name[extras]==version, with optional trailing "; marker" or comment.
# Comment stripping (whitespace + '#') happens before matching.
_PIN_RE = re.compile(
    r"^([A-Za-z0-9_.\-]+(?:\[[A-Za-z0-9_,.\- ]+\])?)\s*==\s*"
    r"([A-Za-z0-9_.\-+!*]+?)\s*(?:;\s*.*)?$"
)
_COMMENT_RE = re.compile(r"\s+#.*$")


def canonical_name(name):
    """PEP 503-ish normalization for metadata lookups (no `packaging` dep)."""
    base = name.split("[", 1)[0]
    return re.sub(r"[-_.]+", "-", base).lower()


def parse_requirements(path, return_skipped=False):
    """Parse ``==`` pins from a requirements file.

    Returns a list of ``(name, pin_version)`` preserving file order.
    LA-857: non-pin lines used to vanish silently -- the SBOM could be
    materially incomplete while presented as the repository's.  When
    ``return_skipped`` is true, returns ``(pins, skipped)`` where skipped
    is a list of ``(line_number, content_excerpt)`` for every
    dependency-shaped line the pin parser could not represent, so the
    omission is visible evidence rather than silent loss.
    """
    pins = []
    skipped = []
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            line = _COMMENT_RE.sub("", line).strip()
            if not line:
                continue
            if line.startswith(("-", "http://", "https://")):
                skipped.append((lineno, line[:80]))
                continue
            match = _PIN_RE.match(line)
            if match:
                pins.append((match.group(1).strip(), match.group(2).strip()))
            else:
                # non-pin dependency evidence: bare names, ranges,
                # markers, direct references -- all real requirements
                # the == parser cannot represent.
                skipped.append((lineno, line[:80]))
    if return_skipped:
        return pins, skipped
    return pins


def resolve_version(name, pin):
    """The SBOM version is the PIN -- the supply-chain requirement itself.

    LA-855: the pre-fix preferred whatever was installed in the local
    environment, so a wrong or compromised installation silently rewrote
    the supply-chain evidence.  The installed version is reported
    separately as a compliance observation, never substituted.
    """
    return pin


def installed_version(name):
    """Observe the locally installed distribution version, if any."""
    try:
        return metadata.version(canonical_name(name))
    except metadata.PackageNotFoundError:
        return None
    except Exception:
        return None


def build_sbom(requirements_path):
    """Build the SBOM dict. ``timestamp`` honors ``SOURCE_DATE_EPOCH``."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch is not None:
        try:
            timestamp = datetime.datetime.fromtimestamp(
                int(epoch), tz=datetime.timezone.utc
            ).isoformat()
        except (ValueError, OverflowError, OSError):
            timestamp = None
    else:
        timestamp = None
    if timestamp is None:
        timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

    pins, skipped = parse_requirements(requirements_path, return_skipped=True)
    seen = set()
    packages = []
    for name, pin in pins:
        key = canonical_name(name)
        if key in seen:
            continue
        seen.add(key)
        installed = installed_version(name)
        entry = {
            "name": key,
            "version": resolve_version(name, pin),
            "source": "requirements.txt",
        }
        if installed is not None:
            entry["installed_version"] = installed
            # LA-855: divergence between the pin and the environment is
            # compliance evidence to report, never to hide.
            entry["pin_compliant"] = (installed == pin)
            if installed != pin:
                entry["compliance_note"] = (
                    "installed version differs from pinned requirement"
                )
        packages.append(entry)
    packages.sort(key=lambda p: p["name"])
    # LA-856: CycloneDX identity fields so standard consumers can ingest
    # and correlate.  Components mirror the package entries in
    # CycloneDX shape with purl identifiers.
    components = [
        {
            "type": "library",
            "bom-ref": "pkg:pypi/%s@%s" % (p["name"], p["version"]),
            "name": p["name"],
            "version": p["version"],
            "purl": "pkg:pypi/%s@%s" % (p["name"], p["version"]),
        }
        for p in packages
    ]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "tool": "%s %s" % (TOOL_NAME, TOOL_VERSION),
        "timestamp": timestamp,
        "packages": packages,
        "components": components,
        # LA-857: dropped dependency evidence is VISIBLE, never silent.
        "unparsed_requirement_lines": [
            {"line": n, "content": c} for n, c in skipped
        ],
        "coverage_note": (
            "only == pins are represented as components; "
            "%d requirement lines are unparsed evidence" % len(skipped)
        ) if skipped else "all requirement lines parsed",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Emit CycloneDX-ish SBOM JSON.")
    parser.add_argument(
        "--requirements",
        default="requirements.txt",
        help="requirements file to parse pins from",
    )
    parser.add_argument(
        "--output",
        default="sbom.json",
        help="output path (default: sbom.json)",
    )
    args = parser.parse_args(argv)
    sbom = build_sbom(args.requirements)
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(sbom, fh, indent=2)
        fh.write("\n")
    print("wrote %s (%d packages)" % (args.output, len(sbom["packages"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
