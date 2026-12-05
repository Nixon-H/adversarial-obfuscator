"""`obfuscator ci` — user-facing command surface for the native binary
distribution infrastructure. Thin shell over auth/providers/orchestrate/
cache/selection; all diagnostics redact tokens via the provider layer.
"""
import json
import os

from . import cache as cache_mod
from .auth import discover_github, discover_gitlab
from .manifest import environment_fingerprint, load_manifest
from .orchestrate import (ensure_workflow, resolve_provider, retrieve_artifacts,
                          trigger_native_build, wait_and_verify)
from .providers import CIError
from .selection import SelectionError


def _out(msg):
    """Write to the operator's terminal even when the pipeline has redirected
    stdout/stderr into build.log (enable_log_redirect). Falls back to stdout."""
    try:
        from obfuscator.core import utils as _u
        _u._console.write(str(msg) + "\n")
        _u._console.flush()
    except Exception:
        # Line audit LA-148: the handler used to call _out(msg) again with
        # unchanged state — unbounded recursion on any console failure,
        # exactly where a diagnostic path must be most reliable. The
        # documented stdout fallback now actually exists.
        try:
            import sys as _sys
            _sys.stdout.write(str(msg) + "\n")
            _sys.stdout.flush()
        except Exception:
            pass


def _print_json(obj):
    _out(json.dumps(obj, indent=2, sort_keys=True, default=str))


def cmd_providers(_args):
    out = []
    for name, disc in (("github", discover_github()), ("gitlab", discover_gitlab())):
        out.append({"provider": name, "ok": disc.ok, "detail": disc.describe()})
    _print_json(out)
    return 0


def cmd_auth(args):
    disc = discover_github(args.token) if args.provider == "github" else discover_gitlab(args.token)
    _out(disc.describe())
    if disc.ok and args.provider == "github":
        from .providers import get_provider
        gh = get_provider("github", disc.token)
        me = gh.whoami()
        _out("login: %s (id %s, scopes: %s)" % (me.get("login"), me.get("id"),
                                                 me.get("scopes") or "n/a"))
    return 0 if disc.ok else 2


def cmd_configure(args):
    """Inspect (and with --apply, perform) the workflow configuration of a
    repository. Default is dry-run: shows exactly what would change."""
    provider, disc = resolve_provider(args.provider, args.token)
    if args.provider == "gitlab":
        _out("gitlab: use the %s template (see docs); ensure_workflow writes %s"
              % (".gitlab-ci.yml", ".gitlab-ci.yml"))
        return 2
    result = ensure_workflow(provider, args.repo, branch=args.branch,
                             dry_run=not args.apply)
    _print_json(result)
    if not args.apply and result["action"] != "none":
        _out("\ndry-run only — re-run with --apply to write the workflow file "
              "to branch %r of %s" % (args.branch or "(default)", args.repo))
    return 0


def cmd_repositories(args):
    provider, disc = resolve_provider(args.provider, args.token)
    repos = provider.list_repositories(limit=args.limit)
    for r in repos:
        _out("%s  [%s]  push=%s admin=%s" % (
            r.get("full_name"), r.get("visibility", "?"),
            r.get("permissions", {}).get("push"), r.get("permissions", {}).get("admin")))
    return 0


def cmd_trigger(args):
    provider, disc = resolve_provider(args.provider, args.token)
    run_id = trigger_native_build(provider, args.repo, ref=args.ref,
                                  python_version=args.python,
                                  payload_path=args.payload)
    _out("run_id: %s" % run_id)
    _out("monitor with: obfuscator ci status --repo %s --run %s" % (args.repo, run_id))
    return 0


def cmd_status(args):
    provider, disc = resolve_provider(args.provider, args.token)
    info = provider.get_run(args.repo, args.run)
    _print_json({"run_id": info.run_id, "status": info.status,
                 "conclusion": info.conclusion, "commit": info.commit_sha,
                 "url": info.url})
    return 0


def cmd_download(args):
    provider, disc = resolve_provider(args.provider, args.token)
    if args.wait:
        wait_and_verify(provider, args.repo, args.run,
                        expected_commit=args.commit, progress=True)
    if getattr(args, 'allow_unsigned', False):
        print("WARNING: provenance verification disabled by --allow-unsigned — "
              "binaries are integrity-checked but NOT cryptographically provenanced")
    results = retrieve_artifacts(provider, args.repo, args.run, args.dest,
                                 expected_commit=args.commit,
                                 require_attestation=not getattr(args, 'allow_unsigned', False))
    ok = sum(1 for r in results.values() if r.get("ok"))
    for name, r in sorted(results.items()):
        if r.get("ok"):
            print("OK   %s sha256=%s" % (name, r["sha256"][:16]))
        else:
            print("FAIL %s: %s" % (name, r.get("error")))
    _out("%d/%d artifacts verified and cached" % (ok, len(results)))
    return 0 if ok == len(results) and ok else 1


def cmd_verify(args):
    """Verify a local binary against a manifest file or the cache."""
    if args.binary:
        manifest = load_manifest(open(args.manifest, encoding="utf-8").read()) if args.manifest else None
        from .selection import select_local_file
        try:
            sel = select_local_file(args.binary, manifest)
        except SelectionError as e:
            print("REJECTED: %s" % e)
            return 1
        _out("ACCEPTED: %s (%s %s %s)" % (os.path.basename(sel.binary_path),
                                           sel.manifest["os"], sel.manifest["arch"],
                                           sel.manifest["abi_tag"]))
        return 0
    entries = cache_mod.find(cache_mod.DEFAULT_ROOT)
    # Line audit LA-149: cache_mod.find returns (entry, manifest) TUPLES —
    # iterating them as bare entries raised AttributeError on the first
    # access, so the cache-listing path never worked. Manifests store
    # "tags", not "extra_tags".
    _print_json([{"sha256": entry.sha256[:16], "path": entry.binary_path,
                  "os": (m or {}).get("os"),
                  "arch": (m or {}).get("arch"),
                  "abi": (m or {}).get("abi_tag"),
                  "verified": (m or {}).get("tags")}
                 for entry, m in entries])
    return 0


def cmd_cache(args):
    if args.cache_action == "list":
        return cmd_verify(args)
    if args.cache_action == "purge":
        n = 0
        for entry, _m in cache_mod.find(cache_mod.DEFAULT_ROOT):
            if cache_mod.invalidate(cache_mod.DEFAULT_ROOT, entry.sha256):
                n += 1
        _out("purged %d cache entries" % n)
        return 0
    if args.cache_action == "env":
        _print_json(environment_fingerprint())
        return 0
    return 2


def add_ci_parser(subparsers, custom_fmt):
    desc = "Native binary CI distribution: provider auth, remote builds, artifact retrieval"
    ci = subparsers.add_parser('ci', help='Native binary CI distribution', description=desc,
                               formatter_class=custom_fmt, add_help=False)
    ci.add_argument('ci_command', nargs='?', default='providers',
                    choices=['providers', 'auth', 'configure', 'repositories',
                             'trigger', 'status', 'download', 'verify', 'cache'])
    ci.add_argument('--provider', default='github', choices=['github', 'gitlab'])
    ci.add_argument('--token', default=None, help='explicit API token (overrides CLI sessions; never stored)')
    ci.add_argument('--repo', default='Nixon-H/adversarial-obfuscator')
    ci.add_argument('--ref', default='master')
    ci.add_argument('--branch', default=None)
    ci.add_argument('--run', default=None, help='workflow run id')
    ci.add_argument('--python', default='3.13', dest='python')
    ci.add_argument('--payload', default='scripts/ci/reference_payload.py')
    ci.add_argument('--dest', default=os.path.join(os.getcwd(), '.ci-artifacts'))
    ci.add_argument('--commit', default=None, help='expected source commit prefix')
    ci.add_argument('--allow-unsigned', action='store_true',
                    help='accept artifacts without sigstore attestation (visible degradation; '
                         'only for lanes that cannot mint attestations)')
    ci.add_argument('--apply', action='store_true', help='actually write configuration (default dry-run)')
    ci.add_argument('--wait', action='store_true')
    ci.add_argument('--binary', default=None)
    ci.add_argument('--manifest', default=None)
    ci.add_argument('--limit', type=int, default=30)
    ci.add_argument('cache_action', nargs='?', default='list', choices=['list', 'purge', 'env'])
    return ci


def dispatch(args):
    table = {'providers': cmd_providers, 'auth': cmd_auth, 'configure': cmd_configure,
             'repositories': cmd_repositories, 'trigger': cmd_trigger,
             'status': cmd_status, 'download': cmd_download, 'verify': cmd_verify,
             'cache': cmd_cache}
    try:
        return table[args.ci_command](args)
    except CIError as e:
        _out("ci error: %s" % e)
        return 2
    except SelectionError as e:
        _out("selection error: %s" % e)
        return 3
