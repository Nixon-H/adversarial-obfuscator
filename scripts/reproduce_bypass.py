"""Independent reproduction of the self-check-call bypass.

Claim under test: patching the single line `_nx_self_check()` to `pass`
disables the whole integrity gate, and the payload still runs.

The probe reports this; this script reproduces it outside the probe so the
finding does not rest on the probe's own code.

Run: python3 -I reproduce_bypass.py <artefact> [output_marker]
"""
import os
import shutil
import subprocess
import sys
import tempfile


def _validated(path):
    if not path:
        raise ValueError("artefact path required")
    full = os.path.realpath(os.path.abspath(path))
    if not os.path.isfile(full):
        raise ValueError("not a regular file: %r" % (path,))
    return full


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    try:
        art = _validated(sys.argv[1])
    except ValueError as exc:
        raise SystemExit(str(exc))
    marker = sys.argv[2] if len(sys.argv) > 2 else None

    with open(art, encoding="utf-8", errors="surrogateescape") as fh:
        src = fh.read()

    workdir = tempfile.mkdtemp(prefix="bypass-")
    # LA-833: temp directories were never removed, leaking artifact
    # copies onto the host.  Cleanup is registered now -- best-effort,
    # never masking the verdict.
    import atexit as _atexit
    _atexit.register(lambda: shutil.rmtree(workdir, ignore_errors=True))
    control = os.path.join(workdir, "control.py")
    shutil.copyfile(art, control)

    # LA-834: the pre-fix regex-patched raw text -- a match inside a
    # string literal or comment would be rewritten as if it were the
    # call, and trivial formatting variance broke the probe entirely.
    # The edit is now AST-located: the parse tree identifies real
    # expression-statement calls to _nx_self_check() with exact source
    # positions, so strings/comments never match and any formatting the
    # parser accepts is handled.
    import ast as _ast
    try:
        tree = _ast.parse(src)
    except SyntaxError:
        raise SystemExit("artifact does not parse as Python; nothing to test")
    lines = src.splitlines(keepends=True)
    call_line = None
    call_col = 0
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Expr) and isinstance(node.value, _ast.Call):
            func = node.value.func
            if isinstance(func, _ast.Name) and func.id == "_nx_self_check":
                call_line = node.lineno
                call_col = node.col_offset
                break
    hits = 1 if call_line is not None else 0
    if call_line is None:
        raise SystemExit("pattern did not match; nothing to test")
    idx = call_line - 1
    original_line = lines[idx]
    indent = original_line[:call_col]
    lines[idx] = indent + "pass  # self-check call removed\n"
    patched = "".join(lines)
    victim = os.path.join(workdir, "patched.py")
    with open(victim, "w", encoding="utf-8",
              errors="surrogateescape") as fh:
        fh.write(patched)

    def run(path, tag):
        # LA-833: the pre-fix passed the FULL inherited environment to
        # every artifact execution -- any secret in the reproducer's
        # environment was readable by the untrusted payload under test.
        # Executions now run with a minimal scrubbed environment: PATH
        # and interpreter essentials only, every credential/token/key
        # variable stripped.
        scrubbed = {
            k: v for k, v in os.environ.items()
            if k in ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "SYSTEMROOT", "TEMP", "TMP")
        }
        scrubbed["NIXON_LOG_REDIRECT"] = "0"
        # LA-835: each artifact gets an isolated cwd.  Running control and
        # patched copies in one directory let payload-created state carry
        # into the next verdict.
        isolated = os.path.join(workdir, "run-" + tag)
        os.makedirs(isolated, exist_ok=True)
        p = subprocess.run([sys.executable, path], cwd=isolated,
                           capture_output=True, text=True, timeout=120,
                           env=scrubbed,
                           shell=False)
        out = (p.stdout or "") + (p.stderr or "")
        ok = p.returncode == 0
        if marker is not None:
            ok = ok and (marker in out)
        return p.returncode, ok, out, out.strip()[-160:].replace("\n", " ")

    c_rc, c_ok, c_out, c_tail = run(control, "control")
    p_rc, p_ok, p_out, p_tail = run(victim, "patched")
    print("self-check call sites matched: %d" % hits)
    print("control: rc=%s payload_ran=%s  %s" % (c_rc, c_ok, c_tail))
    print("patched: rc=%s payload_ran=%s  %s" % (p_rc, p_ok, p_tail))
    print('scope: single AST-located edit probe; negative results cover this edit shape only')
    if not c_ok:
        print("\nINVALID-EVIDENCE: control payload did not run; patched outcome is uninterpretable.")
        return 2
    if p_ok:
        same_observed_behavior = (p_rc == c_rc and p_out == c_out)
        if same_observed_behavior:
            print("\nBEHAVIOR-PRESERVING BYPASS OBSERVED FOR THE TESTED INVOCATION: "
                  "the single edited artifact reproduced the control's observable rc/output.")
            print("scope-limit: this is evidence for this artifact/input/edit, not a general "
                  "proof that every integrity gate or attacker strategy fails.")
            return 1
        print("\nINCONCLUSIVE: payload execution observed after the edit, but observable "
              "behavior differs from control; this is not evidence of a behavior-preserving bypass.")
        return 2
    print("\nNo bypass observed for this single edit shape on this invocation.")
    print("scope-limit: absence is not proof that other edits cannot bypass the gate.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
