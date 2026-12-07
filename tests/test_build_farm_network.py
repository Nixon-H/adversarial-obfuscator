"""The build farm must fail, not hang.

Three defects in the cloud-build path, all recorded in
``docs/failure-modes.md`` as ``NEEDS-FIX`` since the first audit:

* ``trigger_and_wait`` polled ``while True`` with no overall deadline,
  so a run that never completed left the CLI polling forever.
* ``download_artifacts`` issued a ``requests.get`` with **no timeout**,
  so a stalled network hung the build; and it never checked the status
  code, so an error page was parsed as an artifact list.
* A rate-limited response (HTTP 429 / 403) was treated as a terminal
  failure, and retries used a fixed sleep, ignoring ``Retry-After``.

These tests drive the real methods with a stubbed ``requests`` module,
so no network is touched.
"""
import hashlib
import io
import json
import os
import sys
import types
import zipfile
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from obfuscator.core import utils as nutils  # noqa: E402


class FakeHTTPError(Exception):
    """The fake transport's equivalent of requests.HTTPError."""


class _Response:
    """A minimal stand-in for a requests.Response."""

    def __init__(self, status_code=200, headers=None, payload=None, content=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload if payload is not None else {}
        self.content = content

    text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        # GitHubBuildFarm._get_username calls this after every fetch;
        # the fake must implement it or the farm tests cannot construct
        # the farm at all.  requests.HTTPError may be absent in these
        # tests (the module is faked), so raise the local equivalent of
        # requests.HTTPError.
        if self.status_code >= 400:
            raise FakeHTTPError(f"HTTP {self.status_code}")


def _requests_timeout_offenders(source):
    """Return line numbers of requests-shaped calls missing ``timeout``.

    LA-1537: the scan must cover the spellings that can reach requests:
    module aliases, sessions (including inline construction), the generic
    ``request`` method, and direct function imports. Wrapper functions are
    covered transitively because their underlying requests call is still in
    this AST; an imported requests function is not, so it is scanned here.
    """
    import ast
    tree = ast.parse(source)
    methods = ("get", "post", "put", "delete", "patch", "head", "options",
               "request")
    module_aliases = {"requests"}
    imported_functions = set()
    session_names = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "requests":
                    module_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module == "requests":
            for alias in node.names:
                if alias.name in methods:
                    imported_functions.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign):
            value = node.value
            if (isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Attribute)
                    and value.func.attr.lower() == "session"
                    and isinstance(value.func.value, ast.Name)
                    and value.func.value.id in module_aliases):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        session_names.add(target.id)

    def requests_receiver(value):
        if isinstance(value, ast.Name):
            return value.id in module_aliases or value.id in session_names
        if (isinstance(value, ast.Call)
                and isinstance(value.func, ast.Attribute)
                and value.func.attr.lower() == "session"
                and isinstance(value.func.value, ast.Name)
                and value.func.value.id in module_aliases):
            return True  # inline requests.Session().get(...)
        return False

    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if "timeout" in {keyword.arg for keyword in node.keywords}:
            continue
        if (isinstance(node.func, ast.Attribute)
                and node.func.attr in methods
                and requests_receiver(node.func.value)):
            offenders.append(node.lineno)
        elif isinstance(node.func, ast.Name) and node.func.id in imported_functions:
            offenders.append(node.lineno)
    return offenders


def test_timeout_scan_covers_alias_session_imported_and_inline_shapes():
    """Positive/negative controls for the LA-1537 scanner itself."""
    bad_shapes = {
        "alias": "import requests as rq\nrq.get('https://x')\n",
        "session": "import requests\ns = requests.Session()\ns.post('https://x')\n",
        "imported": "from requests import get as fetch\nfetch('https://x')\n",
        "inline_session": "import requests\nrequests.Session().put('https://x')\n",
        "generic": "import requests\nrequests.request('GET', 'https://x')\n",
    }
    for shape, source in bad_shapes.items():
        assert _requests_timeout_offenders(source), (
            "scanner missed %s shape" % shape)
    good = "import requests\nrequests.get('https://x', timeout=30)\n"
    assert _requests_timeout_offenders(good) == []
    unrelated = "value = {'x': 1}\nvalue.get('x')\n"
    assert _requests_timeout_offenders(unrelated) == []


def test_retry_after_honours_the_header():
    resp = _Response(429, {"Retry-After": "17"})
    assert nutils._github_retry_after(resp, default=2.0) == 17


def test_retry_after_falls_back_when_absent_or_malformed():
    assert nutils._github_retry_after(_Response(429), default=3.0) == 3.0
    assert nutils._github_retry_after(_Response(429, {"Retry-After": "soon"}),
                                      default=3.0) == 3.0
    assert nutils._github_retry_after(None, default=3.0) == 3.0


def test_retry_after_uses_the_rate_limit_reset_timestamp():
    import time as _time
    reset = str(int(_time.time()) + 42)
    resp = _Response(429, {"X-RateLimit-Reset": reset})
    delay = nutils._github_retry_after(resp, default=1.0)
    assert 30 <= delay <= 60


def test_retry_after_is_capped():
    resp = _Response(429, {"Retry-After": "99999"})
    assert nutils._github_retry_after(resp) == nutils._GITHUB_MAX_BACKOFF


def test_every_requests_call_in_the_farm_has_a_timeout():
    """A request without a timeout can hang the build forever."""
    src = open(os.path.join(ROOT, "obfuscator", "core", "utils.py"),
               encoding="utf-8").read()
    offenders = _requests_timeout_offenders(src)
    assert not offenders, ("requests calls without a timeout at lines %r"
                           % (offenders,))


def test_both_farm_classes_have_a_deadline():
    """The farm may not poll forever.

    Nuitka (and its farm class) was removed 2026-11-17 -- the farm builds
    per-OS Cython blobs through ``GitHubBuildFarm`` only, so exactly one
    poll loop remains and it must carry the deadline check.
    """
    import inspect
    src = inspect.getsource(nutils)
    assert src.count("while True:") == 1, (
        "expected exactly one poll loop (the Cython matrix farm)")
    # LA-1538: the text-window version accepted the mere WORD "deadline"
    # nearby -- a comment or ineffective mention satisfied it. Verify
    # structurally instead: the while-loop BODY must reference a deadline
    # variable in a comparison or call, i.e. the check is inside the
    # loop where it can terminate iteration.
    import ast as _ast
    tree = _ast.parse(src)
    loops = [n for n in _ast.walk(tree)
             if isinstance(n, _ast.While)
             and isinstance(n.test, _ast.Constant)
             and n.test.value is True]
    assert len(loops) == 1, "poll loop count drifted: %d" % len(loops)
    for loop in loops:
        refs = [n for n in _ast.walk(loop)
                if isinstance(n, _ast.Name) and "deadline" in n.id.lower()]
        compares = [n for n in _ast.walk(loop)
                    if isinstance(n, (_ast.Compare, _ast.If))]
        assert refs and compares, (
            "the poll loop body carries no deadline comparison -- "
            "the deadline mention may be decorative")
        # behavioral proof that the deadline actually terminates the loop
        # lives in test_trigger_and_wait_gives_up_at_the_deadline


def test_trigger_and_wait_gives_up_at_the_deadline(monkeypatch):
    """A run that never completes must NOT poll forever.

    The fake transport raises a ``BaseException`` (not an ``Exception``):
    the poll loop catches ``Exception`` and would otherwise swallow the
    signal and keep polling, hanging the suite instead of failing it.
    """
    calls = {"n": 0}

    class _Stop(BaseException):
        pass

    def _fake_get(url, *_a, **_k):
        u = str(url).rstrip("/")
        if u.endswith("/user"):
            # The farm resolves the account name during construction.
            return _Response(200, payload={"login": "tester"})
        if u.endswith("/repos/u/r"):
            # The dispatch targets the repo's actual default branch.
            return _Response(200, payload={"default_branch": "main"})
        if u.endswith("workflows/build.yml/runs"):
            # The pre-dispatch listing: let it succeed so the method reaches
            # its poll loop, where the zero deadline must stop it.
            return _Response(200, payload={"total_count": 0,
                                           "workflow_runs": []})
        calls["n"] += 1
        raise _Stop("polled too many times: the deadline guard did not "
                    "stop the loop")

    def _fake_post(url, *_a, **_k):
        if "dispatches" in str(url):
            return _Response(204)
        return _Response(200)

    fake_requests = types.ModuleType("requests")
    fake_requests.get = _fake_get
    fake_requests.post = _fake_post
    fake_requests.put = lambda *a, **k: _Response(200)
    fake_requests.delete = lambda *a, **k: _Response(204)
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr(nutils.time, "sleep", lambda *_a: None)

    # A zero deadline: the loop must give up before polling at all.
    monkeypatch.setattr(nutils, "_GITHUB_WAIT_DEADLINE", 0)
    # GitHubBuildFarm sleeps 5s at the top of each poll iteration before the
    # deadline check, so with a zero deadline the loop runs its first poll
    # and then returns None at the guard.  The contract under test is the
    # OUTCOME: the wait terminates (does not run away), yielding None.
    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    assert farm.trigger_and_wait() is None
    assert calls["n"] <= 2, "the deadline did not stop the poll loop"


def test_download_artifacts_checks_the_status_code(monkeypatch, tmp_path):
    """An error response must fail closed, not download anything.

    GitHubBuildFarm (the farm that now ships) calls raise_for_status on
    the artifact listing, so a 403 raises instead of being parsed as an
    empty list -- the same property the Nuitka farm had, enforced by a
    different mechanism.
    """
    fake_requests = types.ModuleType("requests")
    fake_requests.get = lambda *a, **k: _Response(403, {"Retry-After": "0"})
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr(nutils.time, "sleep", lambda *_a: None)

    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    with pytest.raises(FakeHTTPError, match="HTTP 403"):
        farm.download_artifacts(1, str(tmp_path))
    assert not list(tmp_path.iterdir())


def test_download_artifacts_retries_once_on_429(monkeypatch, tmp_path):
    """A rate limit must be waited out, not treated as terminal."""
    seen = {"n": 0}

    def _fake_get(*_a, **_k):
        seen["n"] += 1
        if seen["n"] == 1:
            return _Response(429, {"Retry-After": "0"})
        return _Response(200, payload={"artifacts": []})

    fake_requests = types.ModuleType("requests")
    fake_requests.get = _fake_get
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr(nutils.time, "sleep", lambda *_a: None)

    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    farm.download_artifacts(1, str(tmp_path))
    assert seen["n"] == 2, "the rate-limited request was not retried"


def test_download_artifacts_preserves_each_matrix_runner_attestation(monkeypatch, tmp_path):
    """Matrix zips must not overwrite one another's runner-attestation.json."""

    # LA-1260 reconciliation: the zip gate refuses unsigned artifacts.
    # The test's subject is attestation preservation, so sign the fixture
    # blobs with a test key and configure verification.
    import scripts.artifact_sign as artifact_sign
    test_key = b"fixture-signing-key-for-attestation-test"
    monkeypatch.setenv("NIXON_ARTIFACT_KEY_HEX", test_key.hex())

    def _zip_bytes(blob_name, blob_bytes, attestation):
        blob_file = tmp_path / ("src-" + blob_name)
        blob_file.write_bytes(blob_bytes)
        sig = artifact_sign.sign_artifact(str(blob_file), test_key)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(blob_name, blob_bytes)
            zf.writestr(blob_name + ".sig.json", json.dumps(sig))
            zf.writestr("runner-attestation-" + blob_name + ".json", json.dumps(attestation))
        return buf.getvalue()

    linux_sha = hashlib.sha256(b"linux-blob").hexdigest()
    windows_sha = hashlib.sha256(b"windows-blob").hexdigest()
    # payload_sha256 is the hash of the common INPUT payload handed to every
    # matrix runner (see nx-runner-attestation/v1), so it is legitimately
    # identical across platforms. The platform-specific OUTPUT bytes are bound
    # through the per-artifact hashes, which must differ here so a swapped or
    # copied attestation is detectable.
    blobs = {
        "blob-payload.so": (b"linux-blob", {
            "payload_sha256": "a" * 64,
            "artifacts": {"payload.so": linux_sha},
            "runner": {"os": "Linux"}}),
        "blob-payload.pyd": (b"windows-blob", {
            "payload_sha256": "a" * 64,
            "artifacts": {"payload.pyd": windows_sha},
            "runner": {"os": "Windows"}}),
    }
    artifacts = [
        {"name": name, "archive_download_url": "https://example.invalid/" + name}
        for name in blobs
    ]
    downloads = {
        "https://example.invalid/" + name: _zip_bytes(
            name.replace("blob-", ""), data[0], data[1])
        for name, data in blobs.items()
    }
    calls = {"n": 0}

    def _fake_get(url, *args, **kwargs):
        calls["n"] += 1
        if url in downloads:
            return _Response(200, content=downloads[url])
        return _Response(200, payload={"artifacts": artifacts})

    fake_requests = types.ModuleType("requests")
    fake_requests.get = _fake_get
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr(nutils.time, "sleep", lambda *_a: None)

    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    farm.download_artifacts(1, str(tmp_path))

    assert (tmp_path / "payload.so").read_bytes() == b"linux-blob"
    assert (tmp_path / "payload.pyd").read_bytes() == b"windows-blob"
    linux_att = json.loads((tmp_path / "runner-attestation-payload.so.json").read_text())
    win_att = json.loads((tmp_path / "runner-attestation-payload.pyd.json").read_text())
    assert linux_att["runner"]["os"] == "Linux"
    assert win_att["runner"]["os"] == "Windows"
    assert linux_att["payload_sha256"] == win_att["payload_sha256"] == "a" * 64
    assert linux_att["artifacts"]["payload.so"] == hashlib.sha256(b"linux-blob").hexdigest()
    assert win_att["artifacts"]["payload.pyd"] == hashlib.sha256(b"windows-blob").hexdigest()
    assert linux_att["artifacts"]["payload.so"] != win_att["artifacts"]["payload.pyd"]
    assert not (tmp_path / "runner-attestation.json").exists()


def test_upload_file_waits_out_a_rate_limit(monkeypatch, tmp_path):
    """A 429 on upload must back off using Retry-After, not a fixed sleep."""
    slept = []
    monkeypatch.setattr(nutils.time, "sleep", lambda s: slept.append(s))

    src = tmp_path / "payload.py"
    src.write_text("x = 1\n", encoding="utf-8")

    put_statuses = [429, 201]

    def _fake_put(*_a, **_k):
        status = put_statuses.pop(0) if put_statuses else 201
        headers = {"Retry-After": "7"} if status == 429 else {}
        return _Response(status, headers)

    fake_requests = types.ModuleType("requests")
    fake_requests.get = lambda *a, **k: _Response(404)
    fake_requests.put = _fake_put
    fake_requests.post = lambda *a, **k: _Response(200)
    fake_requests.delete = lambda *a, **k: _Response(204)
    monkeypatch.setitem(sys.modules, "requests", fake_requests)

    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    assert farm.upload_file(str(src), "payload.py") is True
    # The rate-limited attempt must have waited exactly for the server's
    # Retry-After answer; a fixed/default backoff no longer passes.
    assert slept == [7.0]


def test_create_disposable_repo_does_not_post_when_repo_exists(monkeypatch):
    """Reused farm repos must not burn GitHub content-creation rate limit."""
    calls = {"get": 0, "post": 0}

    def _get(url, *args, **kwargs):
        calls["get"] += 1
        if url.endswith("/user"):
            return _Response(200, payload={"login": "u"})
        return _Response(200, payload={"name": "r"})

    def _post(*args, **kwargs):
        calls["post"] += 1
        return _Response(403, payload={"message": "secondary rate limit"})

    fake_requests = types.ModuleType("requests")
    fake_requests.get = _get
    fake_requests.post = _post
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    assert farm.create_disposable_repo() is True
    assert calls["post"] == 0


def test_create_disposable_repo_uses_get_before_post(monkeypatch):
    calls = []
    def _fake_get(url, *args, **kwargs):
        calls.append(("GET", url)); return _Response(200, payload={"name": "r"})
    def _fake_post(url, *args, **kwargs):
        calls.append(("POST", url)); return _Response(201)
    fake_requests = types.ModuleType("requests"); fake_requests.get = _fake_get; fake_requests.post = _fake_post
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    farm = nutils.GitHubBuildFarm.__new__(nutils.GitHubBuildFarm)
    farm.base_url = "https://api.github.com"; farm.headers = {}; farm.proxies = None; farm.username = "u"; farm.repo_name = "r"
    assert farm.create_disposable_repo() is True
    assert [m for m, _ in calls] == ["GET"]


def test_create_disposable_repo_does_not_treat_arbitrary_422_as_success(monkeypatch):
    def _fake_get(url, *args, **kwargs): return _Response(404)
    def _fake_post(url, *args, **kwargs): return _Response(422)
    fake_requests = types.ModuleType("requests"); fake_requests.get = _fake_get; fake_requests.post = _fake_post
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    farm = nutils.GitHubBuildFarm.__new__(nutils.GitHubBuildFarm)
    farm.base_url = "https://api.github.com"; farm.headers = {}; farm.proxies = None; farm.username = "u"; farm.repo_name = "r"
    assert farm.create_disposable_repo() is False


def test_farm_repo_cleanup_deletes_by_default():
    from types import SimpleNamespace
    from obfuscator.core import pipeline

    class Farm:
        def __init__(self):
            self.deleted = 0
        def delete_repo(self):
            self.deleted += 1
            return True

    farm = Farm()
    assert pipeline._farm_repo_cleanup_error(
        farm, SimpleNamespace(keep_farm_repo=False)) is None
    assert farm.deleted == 1


def test_farm_repo_cleanup_is_unconditional_no_retention_path_exists():
    """Operator directive: --keep-farm-repo is removed entirely. The repo
    contains the uploaded payload source, so deletion is unconditional --
    no attribute on args can retain it."""
    from types import SimpleNamespace
    from obfuscator.core import pipeline

    class Farm:
        def __init__(self):
            self.deleted = 0
        def delete_repo(self):
            self.deleted += 1
            return True

    farm = Farm()
    assert pipeline._farm_repo_cleanup_error(
        farm, SimpleNamespace(keep_farm_repo=True)) is None
    assert farm.deleted == 1, \
        "retention must be impossible: the repo carries the payload source"


def test_farm_repo_cleanup_failure_is_reported_for_fail_closed_caller():
    from types import SimpleNamespace
    from obfuscator.core import pipeline

    class Farm:
        def delete_repo(self):
            return False

    assert pipeline._farm_repo_cleanup_error(
        Farm(), SimpleNamespace(keep_farm_repo=False)) == 'delete_repo returned false'


def test_build_parser_has_no_keep_farm_repo_flag():
    """Operator directive: the retention escape hatch is removed entirely
    and must not come back in any spelling."""
    from obfuscator.core import pipeline
    import argparse
    parser, _subs = pipeline.build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    build = sub.choices['build']
    flattened = {x for a in build._actions for x in a.option_strings}
    assert '--keep-farm-repo' not in flattened
    assert not any('farm' in x for x in flattened), flattened


def _farm_transport(run_sequence, job_payload=None, dispatch_status=204,
                    discovery_counts=None):
    """Build a fake requests module driving trigger_and_wait.

    ``run_sequence`` is the list of run-listing payloads returned in order
    for the build.yml-pinned runs endpoint; ``job_payload`` is returned for
    the jobs endpoint; the dispatch POST returns ``dispatch_status``.
    Records every GET URL in ``discovery_counts['gets']``.
    """
    state = {"run_fetches": 0}
    discovery_counts = discovery_counts if discovery_counts is not None else {}

    def _fake_get(url, *_a, **_k):
        u = str(url).rstrip("/")
        discovery_counts.setdefault("gets", []).append(u)
        if u.endswith("/user"):
            return _Response(200, payload={"login": "tester"})
        if u.endswith("/repos/u/r"):
            return _Response(200, payload={"default_branch": "main"})
        if u.endswith("workflows/build.yml/runs"):
            idx = min(state["run_fetches"], len(run_sequence) - 1)
            state["run_fetches"] += 1
            return _Response(200, payload=run_sequence[idx])
        if "/actions/runs/" in u and u.endswith("/jobs"):
            return _Response(200, payload=job_payload or {"jobs": []})
        if "/actions/runs/" in u:
            # The run-status poll: mirror the newest sequence entry.
            return _Response(200, payload=run_sequence[-1].get(
                "run_status", {"status": "completed", "conclusion": "success"}))
        return _Response(404)

    def _fake_post(url, *_a, **_k):
        if "dispatches" in str(url):
            return _Response(dispatch_status)
        return _Response(200)

    fake_requests = types.ModuleType("requests")
    fake_requests.get = _fake_get
    fake_requests.post = _fake_post
    fake_requests.put = lambda *a, **k: _Response(200)
    fake_requests.delete = lambda *a, **k: _Response(204)
    return fake_requests


def _make_farm(monkeypatch, fake_requests):
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    monkeypatch.setattr(nutils.time, "sleep", lambda *_a: None)
    farm = nutils.GitHubBuildFarm("token")
    farm.username = "u"
    farm.repo_name = "r"
    return farm


def test_run_discovery_is_pinned_to_the_build_workflow(monkeypatch):
    """Decoy runs of OTHER workflows must not be picked as the build.

    The farm repo is reused across builds; pushes fire any stale
    push-triggered workflow still in it.  Run discovery pinned to
    ``workflows/build.yml/runs`` never even sees those runs -- measured
    2026-11-29 as a fast-failing decoy reading as a matrix failure while
    the real matrix jobs were still queued.
    """
    seq = [
        {"total_count": 0, "workflow_runs": []},                       # pre-dispatch
        {"total_count": 1, "workflow_runs": [{"id": 7}],               # the run appears
         "run_status": {"status": "completed", "conclusion": "success"}},
    ]
    rec = {}
    farm = _make_farm(monkeypatch, _farm_transport(seq, discovery_counts=rec))
    assert farm.trigger_and_wait() == 7
    runs_polls = [u for u in rec["gets"] if "runs" in u and "/jobs" not in u]
    assert runs_polls, "the discovery never polled the runs endpoint"
    assert all("workflows/build.yml/runs" in u or "/actions/runs/7" in u
               for u in runs_polls), (
        "run discovery must be pinned to build.yml, got: %s" % runs_polls)


def test_dispatch_failure_is_loud_and_immediate(monkeypatch, capsys):
    """A non-204 dispatch used to be DISCARDED: the wait then timed out
    five minutes later (or, worse, latched onto a decoy run).  It must
    fail immediately with the HTTP status visible."""
    seq = [{"total_count": 0, "workflow_runs": []}]
    farm = _make_farm(monkeypatch, _farm_transport(seq, dispatch_status=422))
    assert farm.trigger_and_wait() is None
    out = capsys.readouterr().out
    assert "dispatch FAILED" in out and "422" in out


def test_failed_matrix_jobs_render_failure_not_eternal_queue(monkeypatch, capsys):
    """A completed+failure job must surface as failure evidence.

    Measured 2026-11-29: the state map had no failure branch, so failed
    jobs rendered as queued forever; and the farm repo is deleted right
    after the build, so the per-job dump at failure time is the ONLY
    diagnostic that survives.
    """
    seq = [
        {"total_count": 0, "workflow_runs": []},
        {"total_count": 1, "workflow_runs": [{"id": 9}],
         "run_status": {"status": "completed", "conclusion": "failure"}},
    ]
    jobs = {"jobs": [{
        "name": "build-farm (windows-latest, payload.windows.exe)",
        "status": "completed", "conclusion": "failure",
        "started_at": None, "completed_at": None,
        "steps": [{"name": "Build payload", "conclusion": "failure"},
                  {"name": "Checkout", "conclusion": "success"}],
    }]}
    farm = _make_farm(monkeypatch, _farm_transport(seq, job_payload=jobs))
    assert farm.trigger_and_wait() is None
    out = capsys.readouterr().out
    assert "Build FAILED on GitHub side" in out
    assert "conclusion=failure" in out
    assert "step 'Build payload': failure" in out
