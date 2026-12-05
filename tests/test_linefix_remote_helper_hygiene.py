"""LA-194 regression pins: the embedded remote helper never collides with
payload bindings — deterministic escalation, no-collision path unchanged."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PRE = "from obfuscator.remote_exec import remote\n\n"


def test_payload_helper_binding_survives():
    import obfuscator.remote_exec as re_
    src = (PRE + "def _nx_call_remote(*a, **k):\n    return 'mine'\n\n"
           "@remote\ndef secret_op(x):\n    return x * 2\n\nprint(_nx_call_remote())\n")
    client, remote = re_.split_module(src)
    compile(client, "<c>", "exec")
    assert "_nx_call_remote__1" in client
    ns = {}
    exec(client, ns)
    assert ns["_nx_call_remote"]() == "mine"


def test_no_collision_keeps_standard_spelling():
    import obfuscator.remote_exec as re_
    client, _ = re_.split_module(PRE + "@remote\ndef op(x):\n    return x\n")
    assert "_nx_call_remote__" not in client
    assert "def _nx_call_remote(" in client


def test_escalation_is_deterministic():
    import obfuscator.remote_exec as re_
    src = PRE + "def _nx_call_remote():\n    pass\n\n@remote\ndef op(x):\n    return x\n"
    c1, _ = re_.split_module(src)
    c2, _ = re_.split_module(src)
    assert c1 == c2
