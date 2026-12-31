"""Operator-only GPU leases, SSH loopback transport and verified shard scheduling."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import select
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from schedule import check, num

ROOT = Path(__file__).resolve().parent
EXE = Path(os.getenv("FLOW", ROOT / "target/release/flashpoint-flow")).resolve()


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def dump(path, x):
    with path.open("x") as f:
        json.dump(x, f, sort_keys=True)


def alive(proc):
    return proc is None or proc.poll() is None


@contextlib.contextmanager
def lease(host):
    dev = host["device"]
    check(re.fullmatch("[a-zA-Z0-9_-]{1,100}", dev), "device")
    port = num(host["port"])
    check(1024 <= port <= 65535, "local port")
    proc = None
    with contextlib.ExitStack() as stack:
        if "ssh" in host:
            addr = host["ssh"]
            check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._@-]*", addr), "ssh destination")
            remote = num(host["remote_port"])
            check(1 <= remote <= 65535, "remote port")
            code = """import os,sys,fcntl,runpy,io
from pathlib import Path
os.umask(0o077)
d=Path.home()/'.flashpoint-flow-locks';d.mkdir(mode=0o700,exist_ok=True)
f=(d/sys.argv.pop(1)).open('a');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
exec(compile(sys.argv.pop(1),'sensor.py','exec'))
sys.stdout.flush();sys.stdin.read()"""
            command = shlex.join(
                [
                    "python3",
                    "-c",
                    code,
                    dev,
                    (ROOT / "sensor.py").read_text(),
                    "--gpu",
                    str(num(host.get("gpu", 0))),
                ]
                + (["--unified"] if host["unified"] else [])
            )
            proc = subprocess.Popen(
                [
                    "ssh",
                    "-T",
                    "-oBatchMode=yes",
                    "-oStrictHostKeyChecking=yes",
                    "-oExitOnForwardFailure=yes",
                    "-oConnectTimeout=5",
                    "-oServerAliveInterval=5",
                    "-oServerAliveCountMax=2",
                    "-L",
                    f"127.0.0.1:{port}:127.0.0.1:{remote}",
                    addr,
                    command,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )

            def release():
                proc.stdin.close()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()

            stack.callback(release)
            check(select.select([proc.stdout], [], [], 12)[0], "lease timeout")
            obs = json.loads(proc.stdout.readline())
        else:
            d = Path.home() / ".flashpoint-flow-locks"
            d.mkdir(mode=0o700, exist_ok=True)
            file = stack.enter_context((d / dev).open("a"))
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            obs = json.loads(subprocess.check_output(host["sensor"], timeout=10))
        check(
            obs["device"] == dev
            and obs["unified"] is host["unified"]
            and -2 <= time.time() - num(obs["at"]) <= 15,
            "wrong device or stale telemetry",
        )
        check(
            num(obs["util"]) <= num(host["max_util"]) <= 100
            and num(obs["ram_mib"]) >= num(host["min_ram_mib"]),
            "device pressure",
        )
        free = num(obs["free_mib"])
        load = num(host["load_mib"])
        reserve = num(host["reserve_mib"])
        check(
            load > 0
            and free >= load + reserve
            and (not obs["unified"] or free <= obs["ram_mib"]),
            "memory pressure",
        )
        check(alive(proc), "lease lost")
        yield obs, proc


def distribute(ids, workers):
    loads = {k: [] for k in workers}
    check(workers and len(ids) == len(set(ids)), "no admitted hosts or duplicate IDs")
    for i in ids:
        name = min(workers, key=lambda k: (len(loads[k]) / workers[k], k))
        loads[name].append(i)
    return {k: v for k, v in loads.items() if v}


def verify(root, plan, model):
    h = json.loads((root / "header.json").read_bytes())["inputs"]
    check(
        h["binary"] == sha(EXE.read_bytes())
        and h["manifest"] == sha(json.dumps(plan, sort_keys=True).encode()),
        "binary or plan drift",
    )
    rows = json.loads(subprocess.check_output([EXE, "verify", root]))["records"]
    check([x["item"] for x in rows] == [x["id"] for x in plan["items"]], "shard drift")
    for row, item in zip(rows, plan["items"]):
        check(
            row["stage"] == plan["stages"][0]["id"]
            and row["objects"]
            == {k: sha(plan["objects"][k]["text"].encode()) for k in item["evidence"]}
            and (row["model"] == model if item["evidence"] else not row["model"]),
            "unexpected reviewer or input",
        )
    return rows


def dispatch(plan, hosts, root):
    check(
        len(plan["stages"]) == 1
        and plan["stages"][0]["kind"] == "inference"
        and not plan.get("variants"),
        "single independent inference stage only",
    )
    check(
        len(plan["items"]) <= num(plan["max_calls"])
        and all("text" in o for o in plan["objects"].values()),
        "call ceiling or external object",
    )
    check(len({h["port"] for h in hosts.values()}) == len(hosts), "duplicate ports")
    check(len({h["device"] for h in hosts.values()}) == len(hosts), "duplicate devices")
    root.mkdir(mode=0o700)
    jobs = {}
    rejected = {}
    start = time.monotonic()
    with contextlib.ExitStack() as stack:
        for k, h in sorted(hosts.items()):
            check(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", k), "bad host")
            try:
                obs, proc = stack.enter_context(lease(h))
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                rejected[k] = type(e).__name__
                continue
            jobs[k] = (obs, proc)
        rates = {
            k: min(10000, num(hosts[k].get("weight", 1))) * max(1, 100 - obs["util"])
            for k, (obs, _) in jobs.items()
        }
        check(all(rates.values()), "bad weight")
        items = {x["id"]: x for x in plan["items"]}
        allocation = distribute([x["id"] for x in plan["items"]], rates)
        dump(
            root / "allocation.json",
            {
                "rejected": rejected,
                "allocation": allocation,
                "telemetry": {k: x[0] for k, x in jobs.items()},
                "manifest": sha(json.dumps(plan, sort_keys=True).encode()),
            },
        )

        def worker(k):
            obs, proc = jobs[k]
            host = hosts[k]
            cfg = host["config"].copy()
            check(
                cfg["provider"] == "ollama"
                and "endpoint" not in cfg
                and not cfg.get("bearer"),
                "only local or forwarded Ollama",
            )
            cfg["endpoint"] = f"http://127.0.0.1:{host['port']}/api/chat"
            ids = allocation[k]
            size = num(host.get("batch_size", 32))
            check(1 <= size <= 256, "batch size")
            check(
                len(ids) <= num(cfg["max_calls"])
                and len(ids)
                * (
                    cfg.get("max_input_tokens", 4096)
                    + cfg.get("max_output_tokens", 512)
                )
                <= num(cfg["token_budget"]),
                "insufficient shard budget",
            )
            check(
                len(ids) <= cfg.get("rpm", 30),
                "shard exceeds conservative single-window rpm cap",
            )
            stage = dict(
                plan["stages"][0],
                profile="worker",
                concurrency=host.get("concurrency", 1),
            )
            result = []
            for offset in range(0, len(ids), size):
                subset = [items[i] for i in ids[offset : offset + size]]
                sub = dict(
                    plan,
                    items=subset,
                    objects={
                        o: plan["objects"][o] for i in subset for o in i["evidence"]
                    },
                    stages=[stage],
                    max_calls=len(subset),
                )
                name = f"{k}-{offset:08d}"
                manifest = root / (name + ".json")
                dump(manifest, sub)
                dest = root / ("run-" + name)
                check(
                    alive(proc) and (offset or time.time() - obs["at"] <= 15),
                    "lease expired before submission",
                )
                with subprocess.Popen(
                    [EXE, "run", manifest, dest],
                    env={"FP_FLOW_INFER_worker": json.dumps(cfg)},
                    stdout=subprocess.DEVNULL,
                ) as child:
                    while child.poll() is None:
                        if not alive(proc):
                            child.kill()
                            raise RuntimeError(
                                "lost host lease; reconcile before retry"
                            )
                        try:
                            child.wait(timeout=0.25)
                        except subprocess.TimeoutExpired:
                            pass
                    check(
                        child.returncode == 0 and alive(proc),
                        "incomplete shard; no automatic replay",
                    )
                result.extend(verify(dest, sub, cfg["model"]))
            return result

        with ThreadPoolExecutor(max_workers=min(32, len(allocation))) as pool:
            results = list(pool.map(worker, allocation))
        rows = {x["item"]: x for batch in results for x in batch}
        check(set(rows) == set(items), "incomplete fleet")
        dump(
            root / "complete.json",
            {
                "count": len(rows),
                "seconds": time.monotonic() - start,
                "receipts": {k: x["hash"] for k, x in rows.items()},
            },
        )
        return rows


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("hosts", type=Path)
    p.add_argument("plan", type=Path)
    p.add_argument("new", type=Path)
    a = p.parse_args()
    print(
        len(
            dispatch(
                json.loads(a.plan.read_text()), json.loads(a.hosts.read_text()), a.new
            )
        )
    )
