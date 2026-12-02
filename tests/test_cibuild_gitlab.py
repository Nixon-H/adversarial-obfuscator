"""GitLab provider behavior — mocked API, no network. Real-service
verification status is documented in docs/NATIVE_DISTRIBUTION.md."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest

from obfuscator.cibuild import providers as prov


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = str(self._body).encode()
        self.headers = {}

    def json(self):
        return self._body


def test_gitlab_pipeline_id_returned(monkeypatch):
    """Dispatch returns the pipeline id directly (unlike GitHub)."""
    calls = {}

    def fake_post(url, **kw):
        calls["url"] = url
        return _Resp(201, {"id": 991, "web_url": "https://gitlab/x/pipelines/991"})

    monkeypatch.setattr(prov.requests, "post", fake_post)
    gl = prov.GitLabProvider("glpat-test")
    result = gl.dispatch_workflow("grp/proj", ".gitlab-ci.yml", "main")
    assert result == 991 or str(result) == "991"


def test_gitlab_wait_success(monkeypatch):
    def fake_get(url, **kw):
        if "/pipelines/5" in url:
            return _Resp(200, {"id": 5, "status": "success", "sha": "abc123",
                               "web_url": "u"})
        return _Resp(404, {"message": "not found"})

    monkeypatch.setattr(prov.requests, "get", fake_get)
    gl = prov.GitLabProvider("glpat-test")
    info = gl.wait_for_run("p", 5, timeout=5)
    assert info.succeeded


def test_gitlab_failure_raises_workflow_failure(monkeypatch):
    def fake_get(url, **kw):
        return _Resp(200, {"id": 5, "status": "failed", "sha": "abc",
                           "web_url": "u"})

    monkeypatch.setattr(prov.requests, "get", fake_get)
    gl = prov.GitLabProvider("glpat-test")
    info = gl.wait_for_run("p", 5, timeout=5)
    assert not info.succeeded


def test_token_redaction_in_errors(monkeypatch):
    def fake_get(url, **kw):
        r = _Resp(401, {"message": "bad token glpat-secretvalue123"})
        return r

    monkeypatch.setattr(prov.requests, "get", fake_get)
    gl = prov.GitLabProvider("glpat-secretvalue123")
    with pytest.raises(prov.CIError) as exc:
        gl.whoami()
    assert "glpat-secretvalue123" not in str(exc.value)
