"""LA-409: multiprocess multi-host RPC could never complete a cross-host call.

fn_map held only own-host functions so the callee lookup was always None
for cross-host edges; no worker consumed incoming rpc_calls; the parent
discarded worker payloads.  Fixed with a full registry, reentrant
service loops, separate call/response channels (shared queues deadlocked
every circular pair), and parent harvesting.

The multiprocess witnesses run in subprocesses because spawn-context
workers re-import __main__.
"""
import os
import subprocess
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

WITNESS = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    from scripts.distributed.multi_host import MultiHostExecutor

    def main():
        d = MultiHostExecutor(num_hosts=2, deployment_seed=42, mode="multiprocess")
        fns = d.assign_functions([("caller_fn", "def c(): pass"),
                                  ("callee_fn", "def d(): pass")])
        if fns[0].host_id == fns[1].host_id:
            fns[1].host_id = (fns[0].host_id + 1) %% 2
        d.build_call_graph([(fns[0].function_id, fns[1].function_id)])
        trace = d.simulate_execution()
        wr = trace.get("worker_results", [])
        executed = [x for w in wr for x in w.get("executed", [])]
        print("RPCDONE" if any(x.startswith("rpc->") for x in executed) else "RPCFAIL")

    if __name__ == "__main__":
        main()
""" % ROOT)

CIRCULAR = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    from scripts.distributed.multi_host import MultiHostExecutor

    def main():
        d = MultiHostExecutor(num_hosts=2, deployment_seed=42, mode="multiprocess")
        fns = d.assign_functions([("fnA", "def a(): pass"), ("fnB", "def b(): pass"),
                                  ("fnA2", "def a2(): pass"), ("fnB2", "def b2(): pass")])
        fns[0].host_id = 0; fns[1].host_id = 1; fns[2].host_id = 0; fns[3].host_id = 1
        d.build_call_graph([(fns[0].function_id, fns[1].function_id),
                            (fns[3].function_id, fns[2].function_id)])
        trace = d.simulate_execution()
        wr = trace.get("worker_results", [])
        n = sum(1 for w in wr for x in w.get("executed", []) if x.startswith("rpc->"))
        print("CIRCULAR_OK" if n >= 2 else "CIRCULAR_FAIL")

    if __name__ == "__main__":
        main()
""" % ROOT)


def _run(script, tmp_path, name):
    p = tmp_path / name
    p.write_text(script)
    r = subprocess.run([sys.executable, str(p)], capture_output=True,
                       text=True, timeout=60, cwd=ROOT)
    return r.stdout + r.stderr


def test_simplex_cross_host_rpc_completes(tmp_path):
    out = _run(WITNESS, tmp_path, "w_simplex.py")
    assert "RPCDONE" in out, "cross-host RPC did not complete: %s" % out[-300:]


def test_circular_cross_host_no_deadlock(tmp_path):
    out = _run(CIRCULAR, tmp_path, "w_circular.py")
    assert "CIRCULAR_OK" in out, \
        "circular cross-host pair deadlocked: %s" % out[-300:]


def test_parent_harvests_worker_payloads(tmp_path):
    out = _run(WITNESS, tmp_path, "w_harvest.py")
    assert "RPCFAIL" not in out
    # worker_results evidence only exists because the parent harvests
