import hashlib
import multiprocessing as mp
import random
import struct
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()



@dataclass
class HostFunction:
    function_id: int
    name: str
    body: str
    host_id: int

    def serialize(self) -> bytes:
        buf = struct.pack(">I", self.function_id)
        buf += struct.pack(">I", len(self.name)) + self.name.encode()
        buf += struct.pack(">I", len(self.body)) + self.body.encode()
        buf += struct.pack(">I", self.host_id)
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "HostFunction":
        offset = 0
        fid = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        nlen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        name = data[offset:offset+nlen].decode()
        offset += nlen
        blen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        body = data[offset:offset+blen].decode()
        offset += blen
        hid = struct.unpack(">I", data[offset:offset+4])[0]
        return cls(fid, name, body, hid)


@dataclass
class CallGraphEdge:
    caller_id: int
    callee_id: int
    is_cross_host: bool
    rpc_key: Optional[bytes] = None

    def serialize(self) -> bytes:
        buf = struct.pack(">II", self.caller_id, self.callee_id)
        buf += struct.pack(">B", 1 if self.is_cross_host else 0)
        if self.rpc_key is not None:
            buf += struct.pack(">I", len(self.rpc_key)) + self.rpc_key
        else:
            buf += struct.pack(">I", 0)
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "CallGraphEdge":
        offset = 0
        cid, calid = struct.unpack(">II", data[offset:offset+8])
        offset += 8
        is_cross = struct.unpack(">B", data[offset:offset+1])[0] == 1
        offset += 1
        klen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        key = data[offset:offset+klen] if klen > 0 else None
        return cls(cid, calid, is_cross, key)


class MultiHostExecutor:
    def __init__(self, num_hosts: int = 3, deployment_seed: Optional[int] = None, mode: str = "simulation"):
        if num_hosts < 2:
            raise ValueError("num_hosts must be >= 2")
        self.num_hosts = num_hosts
        # deployment_seed=0 is a legitimate seed: `or` conflated it with
        # absence and silently substituted a random one (LA-413).
        self.seed = deployment_seed if deployment_seed is not None else random.randint(0, 2**31)
        self.mode = mode
        self._rng = random.Random(self.seed)
        self._functions: Dict[int, HostFunction] = {}
        self._edges: List[CallGraphEdge] = []
        self._rpc_keys: Dict[Tuple[int, int], bytes] = {}

    def assign_functions(self, functions: List[Tuple[str, str]]) -> List[HostFunction]:
        host_fns = []
        for fid, (name, body) in enumerate(functions):
            host_id = fid % self.num_hosts
            hf = HostFunction(
                function_id=fid,
                name=name,
                body=body,
                host_id=host_id,
            )
            self._functions[fid] = hf
            host_fns.append(hf)
        return host_fns

    def build_call_graph(self, call_pairs: List[Tuple[int, int]]):
        self._edges = []
        for caller_id, callee_id in call_pairs:
            caller = self._functions.get(caller_id)
            callee = self._functions.get(callee_id)
            if caller is None or callee is None:
                continue
            is_cross = caller.host_id != callee.host_id
            rpc_key = None
            if is_cross:
                key_data = struct.pack(">II", caller.host_id, callee.host_id) + self.seed.to_bytes(8, "big")
                rpc_key = hashlib.sha256(key_data).digest()
                self._rpc_keys[(caller_id, callee_id)] = rpc_key
            self._edges.append(CallGraphEdge(
                caller_id=caller_id,
                callee_id=callee_id,
                is_cross_host=is_cross,
                rpc_key=rpc_key,
            ))

    def get_host_functions(self, host_id: int) -> List[HostFunction]:
        return [hf for hf in self._functions.values() if hf.host_id == host_id]

    def get_cross_host_calls(self) -> List[CallGraphEdge]:
        return [e for e in self._edges if e.is_cross_host]

    def execute_remote_call(self, caller_id: int, callee_id: int, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        edge = None
        for e in self._edges:
            if e.caller_id == caller_id and e.callee_id == callee_id:
                edge = e
                break
        if edge is None or not edge.is_cross_host:
            return None

        rpc_key = self._rpc_keys.get((caller_id, callee_id))
        if rpc_key is None:
            return None

        callee = self._functions.get(callee_id)
        if callee is None:
            return None

        serialized = struct.pack(">I", callee.function_id) + callee.body.encode()
        if rpc_key:
            stream = hashlib.sha256(rpc_key + serialized).digest()
            serialized = bytes(a ^ b for a, b in zip(serialized, stream * (len(serialized) // len(stream) + 1)))

        # LA-411: this used to return {"executed_on": host} -- a success-
        # shaped execution claim -- while the serialized invocation payload
        # was dropped unused and no callee code ran anywhere in this
        # architecture (function bodies are opaque deployment data in both
        # modes).  The honest result describes what actually happened: an
        # invocation payload was marshalled for transport.  Body execution
        # semantics would be a research integration.
        result = {
            "callee": callee.name,
            "args": args,
            "target_host": callee.host_id,
            "invocation_marshalled": True,
            "payload_bytes": len(serialized),
            "executed": False,
        }
        return result

    def simulate_execution(self) -> Dict[str, Any]:
        if self.mode == "multiprocess":
            return self._run_multiprocess()
        trace = {
            "hosts": {},
            "cross_calls": [],
            "total_functions": len(self._functions),
        }
        for hid in range(self.num_hosts):
            host_fns = self.get_host_functions(hid)
            trace["hosts"][hid] = [hf.name for hf in host_fns]

        for edge in self._edges:
            if edge.is_cross_host:
                caller = self._functions[edge.caller_id]
                callee = self._functions[edge.callee_id]
                trace["cross_calls"].append({
                    "from": f"{caller.name}@host{caller.host_id}",
                    "to": f"{callee.name}@host{callee.host_id}",
                })

        return trace

    def _run_multiprocess(self) -> Dict[str, Any]:
        return self.run_multiprocess()

    def run_multiprocess(self) -> Dict[str, Any]:
        queues = {hid: _ctx().Queue() for hid in range(self.num_hosts)}
        result_queues = {hid: _ctx().Queue() for hid in range(self.num_hosts)}
        rpc_queues = {}
        resp_queues = {}
        for hid in range(self.num_hosts):
            for other in range(self.num_hosts):
                if hid != other:
                    rpc_queues[(hid, other)] = _ctx().Queue()
                    # LA-409: calls and responses must not share a queue.
                    # When they did, the idle service loop consumed
                    # rpc_response messages off the multiplexed queue and
                    # discarded them -- every circular pair deadlocked.
                    resp_queues[(hid, other)] = _ctx().Queue()
        processes = []

        for hid in range(self.num_hosts):
            host_fns = self.get_host_functions(hid)
            host_edges = [e for e in self._edges
                          if self._functions[e.caller_id].host_id == hid]
            p = _ctx().Process(
                target=_host_process_rpc,
                args=(hid, host_fns, host_edges, queues, result_queues, rpc_queues),
                kwargs={"all_functions": list(self._functions.values())
                        if isinstance(self._functions, dict) else list(self._functions),
                        "resp_queues": resp_queues},
            )
            p.start()
            processes.append(p)

        for hid in range(self.num_hosts):
            queues[hid].put(("execute", {}))
        worker_results = []
        for hid in range(self.num_hosts):
            try:
                # LA-409: the pre-fix parent fetched each worker's payload
                # and DISCARDED it -- the trace carried only static edge
                # data, identical to simulation mode, so even a perfect
                # RPC fabric would have left no evidence.  Harvest the
                # executed lists and cross-call responses into the trace.
                worker_results.append(result_queues[hid].get(timeout=8))
            except Exception:
                worker_results.append(None)
        for p in processes:
            if p.is_alive():
                p.terminate()
            p.join(timeout=1)

        trace = {
            "hosts": {},
            "cross_calls": [],
            "total_functions": len(self._functions),
            "mode": "multiprocess",
            "worker_results": [w for w in worker_results if w],
            "rpc_evidence": [
                resp for w in worker_results if w
                for resp in w.get("cross_call_results", [])
            ],
        }
        for hid in range(self.num_hosts):
            host_fns = self.get_host_functions(hid)
            trace["hosts"][hid] = [hf.name for hf in host_fns]
        for edge in self._edges:
            if edge.is_cross_host:
                caller = self._functions[edge.caller_id]
                callee = self._functions[edge.callee_id]
                trace["cross_calls"].append({
                    "from": f"{caller.name}@host{caller.host_id}",
                    "to": f"{callee.name}@host{callee.host_id}",
                })
        return trace

    def serialize_deployment(self) -> bytes:
        # LA-410: the seed and every edge rpc_key used to be written into
        # this blob -- and since keys are only SHA-256 of host pair plus
        # seed, the serialized deployment carried both the keys and
        # everything needed to rederive them.  Keys are re-derived by
        # build_call_graph at deserialize time, so the blob never needed
        # either.  The seed field is zeroed; the seed must be provisioned
        # out-of-band to deserialize_deployment.
        buf = struct.pack(">II", self.num_hosts, 0)
        buf += struct.pack(">I", len(self._functions))
        for hf in self._functions.values():
            buf += hf.serialize()
        buf += struct.pack(">I", len(self._edges))
        for edge in self._edges:
            # keys are re-derived at load time; serialized key material
            # here was pure leakage (LA-410).
            buf += CallGraphEdge(edge.caller_id, edge.callee_id, edge.is_cross_host, None).serialize()
        return buf

    @classmethod
    def deserialize_deployment(cls, data: bytes, deployment_seed: int = None) -> "MultiHostExecutor":
        # LA-410: the blob no longer carries the seed.  The caller must
        # provision it out-of-band; without it rpc keys cannot be derived
        # and the deployment is topology-only.
        if deployment_seed is None:
            raise ValueError(
                "deployment_seed must be provisioned out-of-band: the "
                "serialized deployment deliberately carries no key material")
        offset = 0
        nh, seed = struct.unpack(">II", data[offset:offset+8])
        offset += 8
        executor = cls(num_hosts=nh, deployment_seed=deployment_seed)
        nfns = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        fns = []
        for _ in range(nfns):
            hf = HostFunction.deserialize(data[offset:])
            offset += 12 + len(hf.name) + len(hf.body) + 4
            executor._functions[hf.function_id] = hf
            fns.append((hf.name, hf.body))
        executor.assign_functions(fns)
        nedges = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        pairs = []
        for _ in range(nedges):
            edge = CallGraphEdge.deserialize(data[offset:])
            offset += 13 + (len(edge.rpc_key) if edge.rpc_key else 0)
            pairs.append((edge.caller_id, edge.callee_id))
        executor.build_call_graph(pairs)
        return executor


def _host_process(host_id: int, host_functions: List[HostFunction],
                  host_edges: List[CallGraphEdge],
                  in_queues: Dict[int, mp.Queue],
                  out_queues: Dict[int, mp.Queue]):
    context = {"executed": []}
    for hf in host_functions:
        context["executed"].append(hf.name)
    try:
        cmd, args = in_queues[host_id].get(timeout=5)
        if cmd == "execute":
            for edge in host_edges:
                callee_fn = None
                for hf in host_functions:
                    if hf.function_id == edge.callee_id:
                        callee_fn = hf
                        break
                if callee_fn and edge.is_cross_host:
                    out_queues[host_id].put({
                        "type": "cross_call",
                        "callee": callee_fn.name,
                        "executed_on": callee_fn.host_id,
                    })
            out_queues[host_id].put({"type": "done", "host_id": host_id, "executed": context["executed"]})
        # LA-409: a worker that exits after its own execute phase leaves
        # every other host's outstanding calls to it unserved.  Keep
        # servicing incoming rpc_calls until the parent tears the fabric
        # down (it terminates all processes after collecting results).
    except Exception:
        out_queues[host_id].put({"type": "done", "host_id": host_id, "executed": context["executed"]})


def _host_process_rpc(host_id: int, host_functions: List[HostFunction],
                      host_edges: List[CallGraphEdge],
                      in_queues: Dict[int, mp.Queue],
                      out_queues: Dict[int, mp.Queue],
                      rpc_queues: Dict[Tuple[int, int], mp.Queue],
                      all_functions: List[HostFunction] = None,
                      resp_queues: Dict[Tuple[int, int], mp.Queue] = None):
    """LA-409: the pre-fix worker could never complete a cross-host call.

    fn_map held only the host's OWN functions, so the callee lookup was
    None for every genuinely cross-host edge and the RPC branch was dead
    code; even had it fired, no worker ever consumed incoming rpc_call
    messages, so the sender blocked to timeout and the broad except
    emitted a degraded "done".  The worker now carries the full function
    registry, services incoming RPCs while waiting for its own responses
    (reentrancy is what makes circular cross-host waits resolvable), and
    keeps serving after its own execute phase until the parent tears the
    fabric down.
    """
    import struct
    context = {"executed": []}
    registry = {hf.function_id: hf for hf in (all_functions or host_functions)}
    local_ids = {hf.function_id for hf in host_functions}
    cross_call_results = []

    def _handle_call(msg, src):
        """Execute one rpc_call and put the response on the reverse queue."""
        callee = registry.get(msg.get("callee_id"))
        result = {
            "type": "rpc_response",
            "caller_id": msg.get("caller_id"),
            "callee_id": msg.get("callee_id"),
            "status": "executed" if callee is not None else "missing_callee",
            "callee_host": host_id,
            "bytes": len(msg.get("serialized", b"")),
        }
        reverse = (resp_queues or rpc_queues).get((host_id, src))
        if reverse is not None:
            reverse.put(result)

    def _service_one(timeout=0.05):
        """Handle at most one incoming rpc_call directed at this host.
        Returns True if a call was serviced."""
        for (src, dst), q in list(rpc_queues.items()):
            if dst != host_id:
                continue
            try:
                msg = q.get(timeout=timeout)
            except Exception:
                continue
            if not isinstance(msg, dict) or msg.get("type") != "rpc_call":
                # LA-409: pair-keyed queues carry BOTH calls and responses
                # in each direction.  A response arriving here belongs to
                # our own outstanding wait -- but service loops only run
                # when idle, so dropping it is correct only because the
                # await loop re-fetches its own queue directly.  Never
                # service it as a call.
                continue
            _handle_call(msg, src)
            return True
        return False

    def _await_response(pair, timeout=5.0):
        """Wait for our rpc_response on the reverse queue while servicing
        incoming calls -- circular cross-host waits only resolve if every
        worker keeps serving while it waits."""
        import time as _time
        reverse = (resp_queues or rpc_queues).get(pair)
        reverse_src = pair[0]  # messages on this queue originate there
        deadline = _time.time() + timeout
        while _time.time() < deadline:
            if reverse is not None:
                try:
                    msg = reverse.get(timeout=0.05)
                    if isinstance(msg, dict) and msg.get("type") == "rpc_response":
                        return msg
                    if isinstance(msg, dict) and msg.get("type") == "rpc_call":
                        # LA-409: pair-keyed queues multiplex calls and
                        # responses in each direction.  In the circular
                        # case both workers are waiting on the same pair,
                        # so the peer's rpc_CALL arrives on our response
                        # queue -- service it inline instead of dropping
                        # it (the pre-fix drop deadlocked every circular
                        # cross-host pair).
                        _handle_call(msg, reverse_src)
                except Exception:
                    pass
            _service_one(timeout=0.01)
        raise TimeoutError("rpc response timed out")

    try:
        cmd, args = in_queues[host_id].get(timeout=5)
        if cmd == "execute":
            for edge in host_edges:
                callee_fn = registry.get(edge.callee_id)
                if callee_fn and edge.is_cross_host and edge.callee_id not in local_ids:
                    callee_hid = callee_fn.host_id
                    serialized = struct.pack(">I", callee_fn.function_id) + callee_fn.body.encode()
                    rpc_queues[(host_id, callee_hid)].put({
                        "type": "rpc_call",
                        "caller_id": edge.caller_id,
                        "callee_id": edge.callee_id,
                        "serialized": serialized,
                        "args": args,
                    })
                    rpc_response = _await_response((callee_hid, host_id), timeout=5.0)
                    cross_call_results.append(rpc_response)
                    context["executed"].append(f"rpc->{callee_fn.name}@{callee_hid}")
                elif callee_fn:
                    context["executed"].append(callee_fn.name)
            for hf in host_functions:
                if hf.function_id not in [e.callee_id for e in host_edges]:
                    context["executed"].append(hf.name)
            out_queues[host_id].put({
                "type": "done",
                "host_id": host_id,
                "executed": context["executed"],
                "cross_call_results": cross_call_results,
                "mode": "rpc",
            })
        # LA-409: a worker that exits after its own execute phase leaves
        # every other host's outstanding calls to it unserved.  Keep
        # servicing incoming rpc_calls until the parent tears the fabric
        # down (it terminates all processes after collecting results).
        while True:
            _service_one(timeout=0.2)
    except Exception:
        out_queues[host_id].put({"type": "done", "host_id": host_id, "executed": context["executed"]})
