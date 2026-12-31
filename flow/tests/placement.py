"""Exercise real subprocesses against two synthetic loopback providers."""

import json, sys, tempfile, threading, unittest
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fleet import dispatch, lease


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.sent += 1
        if self.server.sent > self.server.limit:
            self.send_error(500)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {
                    "model": body["model"],
                    "done": True,
                    "prompt_eval_count": 10,
                    "eval_count": 6,
                    "message": {
                        "content": json.dumps({"source": 1, "decision": "yes"})
                    },
                }
            ).encode()
        )


class Placement(unittest.TestCase):
    def test_distribute(self):
        with ExitStack() as stack:
            hosts = {}
            servers = []
            d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            plan = {
                "version": 1,
                "items": [dict(id=f"a{i}", evidence=["e"]) for i in range(11)],
                "objects": {"e": {"text": "yes", "class": "primary"}},
                "stages": [
                    dict(
                        id="s",
                        kind="inference",
                        profile="test",
                        choices=["yes"],
                        prompt="Answer.",
                    )
                ],
                "max_calls": 11,
            }
            for k in ["one", "two"]:
                srv = HTTPServer(("127.0.0.1", 0), Handler)
                servers.append(srv)
                srv.sent = 0
                srv.limit = 100
                stack.callback(srv.server_close)
                stack.callback(srv.shutdown)
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                dev = "fixture-" + str(srv.server_port)
                sensor = [
                    sys.executable,
                    "-c",
                    f'import json,time;print(json.dumps(dict(at=int(time.time()),device="{dev}",ram_mib=1000,free_mib=900,util=5,unified=True)))',
                ]
                hosts[k] = dict(
                    port=srv.server_port,
                    batch_size=3,
                    device=dev,
                    unified=True,
                    sensor=sensor,
                    min_ram_mib=500,
                    max_util=60,
                    reserve_mib=200,
                    load_mib=400,
                    config=dict(
                        model=k,
                        provider="ollama",
                        indexed=True,
                        max_calls=20,
                        token_budget=100000,
                    ),
                )
            rows = dispatch(plan, hosts, d / "both")
            self.assertEqual(len(rows), 11)
            self.assertEqual([s.sent for s in servers], [6, 5])
            self.assertEqual({v["model"] for v in rows.values()}, set(hosts))
            with lease(hosts["one"]):
                rows = dispatch(plan, hosts, d / "contention")
                self.assertEqual({v["model"] for v in rows.values()}, {"two"})
            servers[0].limit = 9
            with self.assertRaises(ValueError):
                dispatch(plan, {"one": hosts["one"]}, d / "partial")
            self.assertTrue((d / "partial/run-one-00000000/report.json").is_file())
            self.assertFalse((d / "partial/complete.json").exists())
            self.assertEqual(servers[0].sent, 10)


if __name__ == "__main__":
    unittest.main()
