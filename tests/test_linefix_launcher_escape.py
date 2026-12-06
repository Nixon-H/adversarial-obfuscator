"""LA-246 regression pin: the trust-launcher feature — which interpolated
payload/output filenames into generated batch and shell launcher content
without any shell/command escaping — was removed entirely by operator
directive (commit 2dba7145).  This pin guards against reintroduction of
the unescaped-interpolation shape in any generated launcher content."""
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sources():
    for root, dirs, files in os.walk(os.path.join(REPO, "obfuscator")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(root, f)


def test_trust_launcher_feature_not_reintroduced():
    for path in _sources():
        src = open(path, encoding="utf-8").read()
        assert "generate_trust_launchers" not in src, path
        assert "generate_dummy_cert" not in src, path
        assert "Smart-Launcher" not in src, path


def test_no_unescaped_filename_interpolation_into_batch_or_shell():
    """The vulnerable shape: a filename interpolated into batch `%*` or
    shell command text inside a generated launcher script.  Any future
    launcher feature must build commands with proper escaping (e.g.
    shlex.quote / argv arrays), never f-string interpolation into
    command syntax."""
    for path in _sources():
        src = open(path, encoding="utf-8").read()
        # batch: python "{name}" %* — filename inside double quotes in a
        # batch command line
        assert 'python "{filename}" %*' not in src, path
        assert 'python3 "$(dirname "$0")/{filename}"' not in src, path
        # generic shape: f-string interpolating a filename variable into a
        # batch `%*` passthrough line
        assert '%*' not in src or '.bat' not in src, (
            "batch-passthrough launcher content reappeared in " + path)
