"""Provider-independent CI orchestration interface.

One interface, two implementations: GitHub Actions and GitLab CI. The rest
of the system (CLI, retrieval, selection) talks ONLY to this interface —
provider specifics never leak upward.

Every method returns structured results or raises CIError with token-free
messages. Methods are deliberately narrow; provider-specific extras live
behind the interface, not in it.
"""
import base64
import os
import json
import time

import requests

from .auth import redact

REQUEST_TIMEOUT = 30


class CIError(Exception):
    """Provider operation failure. Messages are pre-scrubbed of tokens."""

    def __init__(self, message, token=None, status=None):
        super().__init__(redact(message, token) if token else message)
        self.status = status



def _iso_epoch(value):
    """GitHub/GitLab timestamps are ISO-8601 strings; comparisons against
    dispatch wall-clock need epoch seconds. Unparseable input -> 0.0, which
    sorts oldest-first and never masquerades as fresh."""
    if not value or isinstance(value, (int, float)):
        return float(value or 0.0)
    try:
        from datetime import datetime, timezone
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0

class RunInfo:
    """Normalized workflow-run/pipeline status across providers."""

    def __init__(self, run_id, status, conclusion, commit_sha, url,
                 created_at=None, raw=None):
        self.run_id = str(run_id)
        self.status = status            # queued|in_progress|completed
        self.conclusion = conclusion    # success|failure|cancelled|None
        self.commit_sha = commit_sha
        self.url = url
        self.created_at = created_at
        self.raw = raw or {}

    @property
    def done(self):
        return self.status == "completed"

    @property
    def succeeded(self):
        return self.done and self.conclusion == "success"


class ArtifactInfo:
    def __init__(self, artifact_id, name, size, expired=False, raw=None):
        self.artifact_id = str(artifact_id)
        self.name = name
        self.size = size
        self.expired = expired
        self.raw = raw or {}


class CIProvider:
    """The common interface. Concrete providers must implement every method."""

    name = "abstract"

    def __init__(self, token, api_url=None):
        self.token = token
        self.api_url = api_url

    # -- identity ---------------------------------------------------------
    def whoami(self):
        raise NotImplementedError

    # -- repository discovery/selection -----------------------------------
    def list_repositories(self, search=None, limit=30):
        raise NotImplementedError

    def get_repository(self, full_name):
        raise NotImplementedError

    def create_repository(self, name, private=True, description=None):
        """Explicit-only creation. Callers must have obtained user consent;
        nothing in this library creates repositories as a side effect."""
        raise NotImplementedError

    # -- file/workflow configuration --------------------------------------
    def put_file(self, repo, path, content_bytes, message, branch=None):
        raise NotImplementedError

    def get_file(self, repo, path, ref=None):
        raise NotImplementedError

    def create_branch(self, repo, branch, from_ref):
        raise NotImplementedError

    # -- workflow/pipeline control ----------------------------------------
    def dispatch_workflow(self, repo, workflow_ref, ref, inputs=None):
        raise NotImplementedError

    def list_runs(self, repo, workflow_ref=None, branch=None, limit=10):
        raise NotImplementedError

    def get_run(self, repo, run_id):
        raise NotImplementedError

    def list_jobs(self, repo, run_id):
        raise NotImplementedError

    # -- artifacts ----------------------------------------------------------
    def list_artifacts(self, repo, run_id):
        raise NotImplementedError

    def download_artifact(self, repo, artifact_id, dest_path):
        raise NotImplementedError

    # -- convenience --------------------------------------------------------
    def wait_for_run(self, repo, run_id, timeout=3600, poll=20, progress=None):
        deadline = time.time() + timeout
        while True:
            info = self.get_run(repo, run_id)
            if progress:
                progress(info)
            if info.done:
                return info
            if time.time() > deadline:
                raise CIError("run %s did not complete within %ds"
                              % (run_id, timeout), token=self.token)
            time.sleep(poll)


def _check(resp, token, what):
    """raise_for_status with token-safe messages and status capture."""
    if resp.status_code >= 400:
        body = ""
        try:
            body = resp.text[:300]
        except Exception:
            pass
        raise CIError("%s failed: HTTP %d %s" % (what, resp.status_code, body),
                      token=token, status=resp.status_code)
    return resp


# --------------------------------------------------------------------------
# GitHub Actions
# --------------------------------------------------------------------------

class GitHubProvider(CIProvider):
    name = "github"

    def __init__(self, token, api_url="https://api.github.com"):
        super().__init__(token, api_url)
        self.headers = {
            "Authorization": "token %s" % token,
            "Accept": "application/vnd.github.v3+json",
        }

    def _get(self, path, **kw):
        r = requests.get(self.api_url + path, headers=self.headers,
                         timeout=REQUEST_TIMEOUT, **kw)
        return _check(r, self.token, "GET %s" % path)

    def _post(self, path, payload=None, expected=(200, 201, 204), **kw):
        r = requests.post(self.api_url + path, headers=self.headers,
                          json=payload or {}, timeout=REQUEST_TIMEOUT, **kw)
        if r.status_code not in expected:
            _check(r, self.token, "POST %s" % path)
        return r

    def whoami(self):
        data = self._get("/user").json()
        return {"login": data.get("login"), "id": data.get("id")}

    def list_repositories(self, search=None, limit=30):
        if search:
            r = self._get("/search/repositories",
                          params={"q": search + " in:name", "per_page": limit})
            items = r.json().get("items", [])
        else:
            r = self._get("/user/repos",
                          params={"per_page": min(limit, 100),
                                  "sort": "updated"})
            items = r.json()
        return [{"full_name": it.get("full_name"),
                 "private": it.get("private"),
                 "default_branch": it.get("default_branch"),
                 "permissions": it.get("permissions") or {}}
                for it in items[:limit]]

    def get_repository(self, full_name):
        try:
            data = self._get("/repos/" + full_name).json()
        except CIError as e:
            if e.status == 404:
                return None
            raise
        return {"full_name": data.get("full_name"),
                "private": data.get("private"),
                "default_branch": data.get("default_branch"),
                "permissions": data.get("permissions") or {},
                "owner": (data.get("owner") or {}).get("login")}

    def create_repository(self, name, private=True, description=None):
        payload = {"name": name, "private": bool(private), "auto_init": True}
        if description:
            payload["description"] = description
        r = self._post("/user/repos", payload)
        data = r.json()
        return {"full_name": data.get("full_name"),
                "private": data.get("private"),
                "default_branch": data.get("default_branch")}

    def get_file(self, repo, path, ref=None):
        params = {"ref": ref} if ref else {}
        try:
            r = self._get("/repos/%s/contents/%s" % (repo, path), params=params)
        except CIError as e:
            if e.status == 404:
                return None
            raise
        data = r.json()
        if data.get("encoding") == "base64" and data.get("content"):
            return base64.b64decode(data["content"])
        return None

    def put_file(self, repo, path, content_bytes, message, branch=None):
        payload = {
            "message": message,
            "content": base64.b64encode(content_bytes).decode(),
        }
        if branch:
            payload["branch"] = branch
        # contents API requires the current blob sha when updating
        try:
            existing = self._get("/repos/%s/contents/%s" % (repo, path),
                                 params={"ref": branch} if branch else {})
            sha = existing.json().get("sha")
            if sha:
                payload["sha"] = sha
        except CIError:
            pass
        r = requests.put(self.api_url + "/repos/%s/contents/%s" % (repo, path),
                         headers=self.headers, json=payload,
                         timeout=REQUEST_TIMEOUT)
        _check(r, self.token, "PUT %s" % path)
        return True

    def create_branch(self, repo, branch, from_ref):
        # resolve from_ref (branch or sha) to a sha
        try:
            ref = self._get("/repos/%s/git/ref/heads/%s" % (repo, from_ref))
            sha = ref.json()["object"]["sha"]
        except CIError:
            sha = from_ref  # already a sha
        payload = {"ref": "refs/heads/" + branch, "sha": sha}
        r = self._post("/repos/%s/git/refs" % repo, payload,
                       expected=(200, 201, 422))
        if r.status_code == 422:
            return False  # already exists
        _check(r, self.token, "create branch %s" % branch)
        return True

    def dispatch_workflow(self, repo, workflow_ref, ref, inputs=None):
        payload = {"ref": ref}
        if inputs:
            payload["inputs"] = {k: str(v) for k, v in inputs.items()}
        r = self._post("/repos/%s/actions/workflows/%s/dispatches"
                       % (repo, workflow_ref), payload, expected=(204,))
        return r.status_code == 204

    def list_runs(self, repo, workflow_ref=None, branch=None, limit=10):
        if workflow_ref:
            path = "/repos/%s/actions/workflows/%s/runs" % (repo, workflow_ref)
        else:
            path = "/repos/%s/actions/runs" % repo
        params = {"per_page": limit}
        if branch:
            params["branch"] = branch
        data = self._get(path, params=params).json()
        return [self._run_info(w) for w in data.get("workflow_runs", [])]

    def _run_info(self, w):
        return RunInfo(
            run_id=w.get("id"),
            status=w.get("status"),
            conclusion=w.get("conclusion"),
            commit_sha=w.get("head_sha"),
            url=w.get("html_url"),
            created_at=_iso_epoch(w.get("created_at")),
            raw=w,
        )

    def get_run(self, repo, run_id):
        data = self._get("/repos/%s/actions/runs/%s" % (repo, run_id)).json()
        return self._run_info(data)

    def list_jobs(self, repo, run_id):
        data = self._get("/repos/%s/actions/runs/%s/jobs" % (repo, run_id),
                         params={"per_page": 100}).json()
        return [{"id": j.get("id"), "name": j.get("name"),
                 "status": j.get("status"), "conclusion": j.get("conclusion")}
                for j in data.get("jobs", [])]

    def list_artifacts(self, repo, run_id):
        data = self._get("/repos/%s/actions/runs/%s/artifacts"
                         % (repo, run_id), params={"per_page": 100}).json()
        return [ArtifactInfo(a.get("id"), a.get("name"),
                             a.get("size_in_bytes") or 0,
                             expired=bool(a.get("expired")), raw=a)
                for a in data.get("artifacts", [])]

    def download_artifact(self, repo, artifact_id, dest_path):
        url = self.api_url + "/repos/%s/actions/artifacts/%s/zip" % (repo, artifact_id)
        r = requests.get(url, headers=self.headers, timeout=120, stream=True)
        _check(r, self.token, "artifact download")
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        return dest_path



# --------------------------------------------------------------------------
# glab-api transport — uses the live OAuth CLI session instead of a static
# token. glab's browser sign-in stores only a refresh token in its config
# (token: null) and exchanges it internally at runtime, so a raw bearer
# token cannot be read from disk; `glab api` IS the authenticated transport.
# --------------------------------------------------------------------------

class _GlabResponse:
    """Minimal requests-Response surface the provider consumes."""

    def __init__(self, status_code, content):
        self.status_code = status_code
        self.content = content

    def json(self):
        if not self.content:
            return {}
        return json.loads(self.content.decode("utf-8"))

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class GlabTransport:
    """requests-like shim shelling out to `glab api`."""

    def __init__(self, glab_bin=None):
        import shutil
        glab_bin = glab_bin or shutil.which("glab")
        if not glab_bin:
            # local user installs (pip-style) are not always on the PATH a
            # non-interactive process inherits — the standard local-bin path
            # is the documented install location used by our own installer
            cand = os.path.join(os.path.expanduser("~"), ".local", "bin", "glab")
            if os.path.isfile(cand):
                glab_bin = cand
        self.glab = glab_bin or "glab"

    @staticmethod
    def _strip_base(url):
        # glab api wants the endpoint path; it prepends /api/v4 itself
        for base in ("https://gitlab.com/api/v4",):
            if url.startswith(base):
                return url[len(base):]
        return url

    def _call(self, method, url, params=None, json_body=None, timeout=120):
        import subprocess, tempfile, urllib.parse, re as _re, shutil
        ep = self._strip_base(url)
        if params:
            ep += ("&" if "?" in ep else "?") + urllib.parse.urlencode(params)
        argv = [self.glab, "api", ep, "-X", method]
        body_file = None
        if json_body is not None:
            body_file = tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False)
            json.dump(json_body, body_file)
            body_file.close()
            # glab does not infer the media type from --input (measured:
            # pipeline creation answered HTTP 415 without this)
            argv += ["--input", body_file.name,
                     "-H", "Content-Type: application/json"]
        try:
            proc = subprocess.run(argv, capture_output=True, timeout=timeout)
        finally:
            if body_file is not None:
                try:
                    os.unlink(body_file.name)
                except OSError:
                    pass
        # glab exits 0 even on HTTP errors (measured: a 404 returned rc=0)
        # — the status must be parsed from stderr regardless of exit code,
        # or every API error masquerades as a 200 whose json body merely
        # lacks the expected fields (silent-misbehavior class).
        err = proc.stderr.decode("utf-8", "replace")
        m = _re.search(r"HTTP (\d{3})", err) or _re.search(r"\b([45]\d{2})\b", err)
        if m:
            return _GlabResponse(int(m.group(1)), proc.stdout)
        if proc.returncode == 0:
            return _GlabResponse(200, proc.stdout)
        return _GlabResponse(500, proc.stdout)

    def get(self, url, headers=None, timeout=60, params=None, stream=False, **kw):
        return self._call("GET", url, params=params, timeout=timeout or 120)

    def post(self, url, headers=None, json=None, timeout=60, **kw):
        return self._call("POST", url, json_body=json, timeout=timeout or 120)

    def put(self, url, headers=None, json=None, timeout=60, **kw):
        return self._call("PUT", url, json_body=json, timeout=timeout or 120)


# --------------------------------------------------------------------------
# GitLab CI
# --------------------------------------------------------------------------

class GitLabProvider(CIProvider):
    """GitLab CI (API v4). Pipelines ≈ workflow runs; job artifacts ≈ artifacts.

    VERIFICATION STATUS: implemented against the documented API v4 surface;
    live verification requires a user-controlled GitLab account and is
    reported honestly in the deliverables — never inferred from code alone.
    """

    name = "gitlab"

    def __init__(self, token, api_url="https://gitlab.com/api/v4", transport=None):
        super().__init__(token, api_url)
        self.headers = {"PRIVATE-TOKEN": token} if token else {}
        self._req = GlabTransport() if transport == "glab" else requests

    def _get(self, path, **kw):
        r = self._req.get(self.api_url + path, headers=self.headers,
                         timeout=REQUEST_TIMEOUT, **kw)
        return _check(r, self.token, "GET %s" % path)

    def _post(self, path, payload=None, expected=(200, 201, 204), **kw):
        r = self._req.post(self.api_url + path, headers=self.headers,
                          json=payload or {}, timeout=REQUEST_TIMEOUT, **kw)
        if r.status_code not in expected:
            _check(r, self.token, "POST %s" % path)
        return r

    @staticmethod
    def _esc(project):
        # project path url-encoding: group/proj -> group%2Fproj
        return project.replace("/", "%2F") if "/" in project else project

    def whoami(self):
        data = self._get("/user").json()
        return {"login": data.get("username"), "id": data.get("id")}

    def list_repositories(self, search=None, limit=30):
        params = {"per_page": min(limit, 100), "membership": True,
                  "order_by": "updated_at"}
        if search:
            params["search"] = search
        data = self._get("/projects", params=params).json()
        return [{"full_name": p.get("path_with_namespace"),
                 "private": p.get("visibility") != "public",
                 "default_branch": p.get("default_branch"),
                 "permissions": {}}
                for p in data[:limit]]

    def get_repository(self, full_name):
        try:
            data = self._get("/projects/" + self._esc(full_name)).json()
        except CIError as e:
            if e.status == 404:
                return None
            raise
        return {"full_name": data.get("path_with_namespace"),
                "private": data.get("visibility") != "public",
                "default_branch": data.get("default_branch"),
                "permissions": {},
                "id": data.get("id")}

    def create_repository(self, name, private=True, description=None):
        payload = {"name": name,
                   "visibility": "private" if private else "public",
                   "initialize_with_readme": True}
        if description:
            payload["description"] = description
        r = self._post("/projects", payload)
        data = r.json()
        return {"full_name": data.get("path_with_namespace"),
                "private": data.get("visibility") != "public",
                "default_branch": data.get("default_branch")}

    def get_file(self, repo, path, ref=None):
        import urllib.parse
        ep = urllib.parse.quote(path, safe="")
        params = {"ref": ref} if ref else {}
        try:
            r = self._get("/projects/%s/repository/files/%s"
                          % (self._esc(repo), ep), params=params)
        except CIError as e:
            if e.status == 404:
                return None
            raise
        data = r.json()
        if data.get("encoding") == "base64" and data.get("content"):
            return base64.b64decode(data["content"])
        return None

    def put_file(self, repo, path, content_bytes, message, branch=None):
        import urllib.parse
        ep = urllib.parse.quote(path, safe="")
        payload = {
            "branch": branch or "main",
            "commit_message": message,
            "encoding": "base64",
            "content": base64.b64encode(content_bytes).decode(),
        }
        base = "/projects/%s/repository/files/%s" % (self._esc(repo), ep)
        try:
            r = self._post(base, payload, expected=(200, 201))
            return r.status_code in (200, 201)
        except CIError as e:
            if e.status == 400:
                # file exists → update path uses PUT
                r = self._req.put(self.api_url + base, headers=self.headers,
                                 json=payload, timeout=REQUEST_TIMEOUT)
                _check(r, self.token, "PUT %s" % path)
                return True
            raise

    def create_branch(self, repo, branch, from_ref):
        r = self._post("/projects/%s/repository/branches" % self._esc(repo),
                       {"branch": branch, "ref": from_ref},
                       expected=(200, 201, 400, 409))
        return r.status_code in (200, 201)

    def dispatch_workflow(self, repo, workflow_ref, ref, inputs=None):
        # GitLab: trigger a pipeline for a ref; variables ≈ inputs.
        variables = []
        for k, v in (inputs or {}).items():
            variables.append({"key": str(k), "value": str(v)})
        payload = {"ref": ref}
        if variables:
            payload["variables"] = variables
        r = self._post("/projects/%s/pipeline" % self._esc(repo), payload,
                       expected=(200, 201))
        data = r.json() if r.content else {}
        return data.get("id")

    def list_runs(self, repo, workflow_ref=None, branch=None, limit=10):
        params = {"per_page": limit}
        if branch:
            params["ref"] = branch
        data = self._get("/projects/%s/pipelines" % self._esc(repo),
                         params=params).json()
        return [self._run_info(p) for p in data]

    def _run_info(self, p):
        status_map = {"created": "queued", "waiting_for_resource": "queued",
                      "preparing": "queued", "pending": "queued",
                      "running": "in_progress",
                      "success": "completed", "failed": "completed",
                      "canceled": "completed", "skipped": "completed",
                      "manual": "queued", "scheduled": "queued"}
        raw_status = p.get("status")
        status = status_map.get(raw_status, "in_progress")
        conclusion = None
        if status == "completed":
            conclusion = {"success": "success", "failed": "failure",
                          "canceled": "cancelled"}.get(raw_status, "failure")
        return RunInfo(
            run_id=p.get("id"),
            status=status,
            conclusion=conclusion,
            commit_sha=p.get("sha"),
            url=p.get("web_url"),
            created_at=_iso_epoch(p.get("created_at")),
            raw=p,
        )

    def get_run(self, repo, run_id):
        data = self._get("/projects/%s/pipelines/%s"
                         % (self._esc(repo), run_id)).json()
        return self._run_info(data)

    def list_jobs(self, repo, run_id):
        data = self._get("/projects/%s/pipelines/%s/jobs"
                         % (self._esc(repo), run_id),
                         params={"per_page": 100}).json()
        return [{"id": j.get("id"), "name": j.get("name"),
                 "status": j.get("status"),
                 "conclusion": j.get("status")}
                for j in data]

    def list_artifacts(self, repo, run_id):
        # GitLab artifacts are per-JOB, not per-pipeline: enumerate jobs that
        # produced artifacts and expose one ArtifactInfo per job.
        out = []
        for job in self.list_jobs(repo, run_id):
            detail = {}
            try:
                detail = self._get("/projects/%s/jobs/%s"
                                   % (self._esc(repo), job["id"])).json()
            except CIError:
                pass
            arts = detail.get("artifacts") or []
            if arts:
                out.append(ArtifactInfo(
                    artifact_id=job["id"],   # job id IS the artifact handle
                    name=job["name"],
                    size=sum(a.get("size", 0) or 0 for a in arts),
                    raw={"job": job, "artifacts": arts}))
        return out

    def download_artifact(self, repo, artifact_id, dest_path):
        # artifact_id is the job id (see list_artifacts)
        url = self.api_url + "/projects/%s/jobs/%s/artifacts" % (
            self._esc(repo), artifact_id)
        r = self._req.get(url, headers=self.headers, timeout=120, stream=True)
        _check(r, self.token, "artifact download")
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        return dest_path


PROVIDERS = {"github": GitHubProvider, "gitlab": GitLabProvider}


def get_provider(name, token, api_url=None, transport=None):
    cls = PROVIDERS.get(name)
    if cls is None:
        raise CIError("unknown provider %r (have: %s)"
                      % (name, ", ".join(sorted(PROVIDERS))))
    kw = {}
    if api_url:
        kw["api_url"] = api_url
    if transport and name == "gitlab":
        kw["transport"] = transport
    return cls(token, **kw)
