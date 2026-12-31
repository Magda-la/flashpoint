"""Synthetic transport contract, not an inference benchmark."""

import json, os, tempfile, threading, subprocess, shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

calls = []


class Adapter(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["content-length"])))
        calls.append(req["model"])
        answer = dict(
            decision="pending",
            citations=[
                dict(
                    id="source",
                    quote="missing" if self.path == "/invalid" else "pending",
                )
            ],
        )
        content = json.dumps(answer)
        self.send_response(500 if self.path == "/stop" else 200)
        self.end_headers()
        self.wfile.write(
            json.dumps(
                dict(
                    message=dict(content=content),
                    model=req["model"],
                    done=True,
                    done_reason="stop",
                    prompt_eval_count=100,
                    eval_count=12,
                )
            ).encode()
        )


exe = os.getenv("FLOW", "target/debug/flashpoint-flow")
with HTTPServer(("127.0.0.1", 0), Adapter) as srv, tempfile.TemporaryDirectory() as d:
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    p = Path(d)
    m = p / "review.json"
    shutil.copy("examples/gate.wat", p)
    shutil.copy("examples/review.json", p)
    for mode in ["ok", "invalid", "stop", "alias", "limit"]:
        calls.clear()
        env = os.environ.copy()
        for name in ["first", "second"]:
            env["FP_FLOW_INFER_" + name] = json.dumps(
                dict(
                    model="same" if mode == "alias" else name,
                    provider="ollama",
                    endpoint=f"http://127.0.0.1:{srv.server_port}/{mode}",
                    max_calls=1 if mode == "limit" else 4,
                    token_budget=20000,
                    input_usd_per_million=1,
                    output_usd_per_million=2,
                )
            )

        def cli(cmd):
            return subprocess.run([exe, cmd, m, p / mode], env=env, capture_output=True)

        r = cli("run")
        if mode in ["alias", "limit"]:
            assert r.returncode and not calls
        elif mode == "stop":
            assert r.returncode and cli("resume").returncode and len(calls) == 1
        else:
            assert not r.returncode and len(calls) == 4, r.stderr
            by = {x["id"]: x for x in json.loads(r.stdout)["records"]}
            assert by["baseline/review/a"]["status"] == (
                "held" if mode == "invalid" else "ok"
            )
            assert by["baseline/first/a"]["cost_usd"] == 0.000124
            if mode == "ok":
                assert by["primary/second/a"]["proofs"][0]["length"] == 7
    srv.shutdown()
    print(
        "PASS two reviewers, prices, bad citations, no resubmission, budgets, model aliases"
    )
