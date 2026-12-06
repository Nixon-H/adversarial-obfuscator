"""LA-243 regression pins: --resume must wait on the supplied run id
without dispatching a new workflow run."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_resume_passes_run_id_at_call_site():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    assert "farm.trigger_and_wait(resume_run_id=resume_id)" in src
    # the old drop-the-id call must be gone from the resume branch
    branch = src.split("if resume_id:", 1)[1][:300]
    assert "trigger_and_wait()" not in branch


def test_resume_skips_dispatch_and_discovery():
    # behavioral: a farm object whose HTTP layer records calls must see no
    # dispatch POST when resuming, and the wait must target the supplied id.
    from obfuscator.core.utils import GitHubBuildFarm
    farm = GitHubBuildFarm.__new__(GitHubBuildFarm)
    farm.base_url = "https://api.example"
    farm.username = "u"
    farm.repo_name = "r"
    farm.headers = {}
    farm.proxies = None
    calls = []
    import types
    fake_requests = types.SimpleNamespace()
    def fake_get(url, **kw):
        calls.append(("GET", url))
        class R:
            status_code = 200
            def json(self):
                if url.endswith("/jobs"):
                    return {"jobs": []}
                return {"status": "completed", "conclusion": "success",
                        "total_count": 0, "workflow_runs": []}
        return R()
    def fake_post(url, **kw):
        calls.append(("POST", url))
        class R:
            status_code = 204
            text = ""
        return R()
    fake_requests.get = fake_get
    fake_requests.post = fake_post
    import obfuscator.core.utils as utils
    # patch the requests import inside the methods
    real_import = __import__
    import builtins
    def patched_import(name, *args, **kwargs):
        if name == "requests":
            return fake_requests
        return real_import(name, *args, **kwargs)
    builtins.__import__ = patched_import
    try:
        result = farm.trigger_and_wait(resume_run_id="12345")
    finally:
        builtins.__import__ = real_import
    posts = [c for c in calls if c[0] == "POST"]
    assert posts == [], "resume dispatched a new workflow run: %r" % (posts,)
    job_polls = [c for c in calls if "/runs/12345/jobs" in c[1]]
    assert job_polls, "wait never targeted the supplied run id"
    assert result == 12345


def test_nonnumeric_resume_id_rejected():
    from obfuscator.core.utils import GitHubBuildFarm
    farm = GitHubBuildFarm.__new__(GitHubBuildFarm)
    farm.base_url = "https://api.example"
    farm.username = "u"
    farm.repo_name = "r"
    farm.headers = {}
    farm.proxies = None
    assert farm.trigger_and_wait(resume_run_id="abc-not-a-run") is None
