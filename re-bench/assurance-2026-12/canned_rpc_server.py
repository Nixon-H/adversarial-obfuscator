"""Canned eth JSON-RPC responder — the attacker runs their own chain node.
Serves eth_chainId + eth_call(ownerOf) answers matching the licence exactly."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

lic = json.load(open("/home/nixon/absmax-scratch/attack-exp/licence.json"))
chain = (lic.get("payload") or {}).get("chain") or {}
OWNER = str(chain.get("owner", "")).lower().replace("0x", "")
CID = int(chain.get("chain_id", 0))

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            method = json.loads(body.decode()).get("method", "")
        except Exception:
            method = ""
        if method == "eth_chainId":
            result = hex(CID)
        elif method == "eth_call":
            result = "0x" + "0" * 24 + OWNER
        else:
            result = "0x"
        out = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    def log_message(self, *a):
        pass

HTTPServer(("127.0.0.1", 8545), H).serve_forever()
