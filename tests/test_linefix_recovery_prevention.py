"""LA-437/LA-438: recovery prevention honest outcomes + no plaintext retention.

run_multiprocess discarded every worker outcome and returned True
unconditionally; the coordinator retained the complete plaintext
algorithm centrally.  Workers now must all report exact op counts or
the run fails; only the algorithm length is kept.
"""
import os
import subprocess
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

WITNESS = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer

    def main():
        rp = ExecutionRecoveryPreventer(num_nodes=3, mode="interleaved")
        ops = ["op_%%d" %% i for i in range(30)]
        ok = rp.run_multiprocess(ops)
        print("HONEST_TRUE" if ok else "UNEXPECTED_FALSE")
        print("NO_PLAINTEXT" if getattr(rp, "_full_algorithm", None) is None else "PLAINTEXT_RETAINED")

    if __name__ == "__main__":
        main()
""" % ROOT)

SABOTAGE = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    import scripts.distributed.recovery_prevention as rpmod
    from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer

    def broken_worker(node_id, visible_ops, queue, noise_queue):
        queue.put((node_id, 999, b"wrong"))
        noise_queue.put([])

    def main():
        rpmod._slice_process = broken_worker
        rp = ExecutionRecoveryPreventer(num_nodes=3, mode="interleaved")
        ops = ["op_%%d" %% i for i in range(20)]
        ok = rp.run_multiprocess(ops)
        print("SABOTAGE_DETECTED" if ok is False else "SABOTAGE_MISSED")

    if __name__ == "__main__":
        main()
""" % ROOT)


def _run(script, tmp_path, name):
    p = tmp_path / name
    p.write_text(script)
    r = subprocess.run([sys.executable, str(p)], capture_output=True,
                       text=True, timeout=60, cwd=ROOT)
    return r.stdout + r.stderr


def test_honest_run_reports_true(tmp_path):
    out = _run(WITNESS, tmp_path, "rp_honest.py")
    assert "HONEST_TRUE" in out, "honest run did not pass: %s" % out[-200:]


def test_sabotage_yields_false(tmp_path):
    out = _run(SABOTAGE, tmp_path, "rp_sabotage.py")
    assert "SABOTAGE_DETECTED" in out, \
        "wrong op counts must fail the run: %s" % out[-200:]


def test_no_plaintext_algorithm_retention(tmp_path):
    out = _run(WITNESS, tmp_path, "rp_plaintext.py")
    assert "NO_PLAINTEXT" in out


def test_source_has_no_plaintext_field():
    src = open(os.path.join(ROOT, "scripts", "distributed",
                            "recovery_prevention.py"), encoding="utf-8").read()
    assert 'self._full_algorithm = ' not in src, \
        "central plaintext retention must never come back"
    assert "return True\n" not in src.split("run_multiprocess")[1].split("def ")[0].replace(
        "        return True", "", 1) or "worker_outcomes" in src
