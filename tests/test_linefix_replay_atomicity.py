"""LA-195 regression pin: replay rejection is atomic — concurrent same-nonce
requests yield exactly one execution."""
import sys, os, json, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_concurrent_replay_exactly_one_execution():
    from obfuscator.remote_exec import RemoteRegistry, sign_request
    reg = RemoteRegistry(b"secret")
    reg.register("f", lambda *a: "ok")
    sig = sign_request(b"secret", "f", [1], "shared-nonce", 1000.0)
    body = json.dumps({
        "version": 1, "function": "f", "args": [1], "kwargs": {},
        "nonce": "shared-nonce", "timestamp": 1000.0, "signature": sig,
    }).encode()
    successes = []
    lock = threading.Lock()
    barrier = threading.Barrier(16)

    def worker():
        barrier.wait()
        out = json.loads(reg.handle(body, now=1000.0))
        with lock:
            if isinstance(out, dict) and out.get("result") == "ok":
                successes.append(out)

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(successes) == 1
