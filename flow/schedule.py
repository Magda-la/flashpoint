"""Single-coordinator locked admission for trusted local operator policies."""

import argparse, fcntl, hashlib, json, math, os, re, subprocess, sys, tempfile, time, itertools
from pathlib import Path


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def num(x):
    check(type(x) is int and 0 <= x < 10**12, "expected bounded non-negative integer")
    return x


def score(report, truth, stage):
    # labels are held separately, never passed to the model
    answers = {}
    for row in report["records"]:
        if row["variant"] == "baseline" and row["stage"] == stage:
            check(row["item"] not in answers, "duplicate result")
            answers[row["item"]] = row
    check(set(answers) == set(truth) and truth, "incomplete calibration")
    models = {r["model"] for r in answers.values()}
    check(len(models) == 1 and "" not in models, "expected one model")
    return dict(
        model=models.pop(),
        tested=len(truth),
        correct=sum(
            r["status"] == "ok" and r["decision"] == truth[i]
            for i, r in answers.items()
        ),
    )


def choose(plan, policy, obs):
    routes = policy["routes"]
    pool = policy["pool"]
    candidates = []
    needs = []
    variants = 1 + len(plan.get("variants", {}))
    count = len(plan["items"]) * variants
    for stage in plan["stages"]:
        if stage["kind"] != "inference":
            continue
        route = routes[stage["profile"]]
        options = []
        needs.append(stage)
        for name in route["allow"]:
            c = pool[name]
            cfg = c["config"]
            q = c["quality"]
            n = num(q["tested"])
            k = num(q["correct"])
            check(
                k <= n and n and q["model"] == cfg["model"], "invalid model calibration"
            )
            if (
                n < num(route["min_tests"])
                or k * 10000 < n * num(route["min_bps"])
                or not set(route["capabilities"]) <= set(c["capabilities"])
            ):
                continue
            inp = num(cfg.get("max_input_tokens", 4096))
            out = num(cfg.get("max_output_tokens", 512))
            price = inp * num(cfg["input_usd_per_million"]) + out * num(
                cfg["output_usd_per_million"]
            )
            if (
                price > num(route["max_micro_usd"])
                or num(cfg["max_calls"]) < count
                or num(cfg["token_budget"]) < count * (inp + out)
            ):
                continue
            if stage.get("concurrency", 1) > cfg.get("concurrency", 2):
                continue
            check(num(c["load_mib"]) > 0, "missing footprint")
            options.append((name, price, k * 10000 // n))
        check(options, "no eligible model")
        candidates.append(options)
    check(
        len(needs) <= 12 and needs and math.prod(map(len, candidates)) <= 100000,
        "invalid search size",
    )
    best = None
    for combo in itertools.product(*candidates):
        names = [x[0] for x in combo]
        models = [pool[x]["config"]["model"] for x in names]
        if len(set(models)) != len(models):
            continue
        mem = sum(pool[x]["load_mib"] for x in names)
        if mem + num(policy["reserve_mib"]) > obs["free_mib"]:
            continue
        cost = sum(x[1] * count for x in combo)
        if cost > num(policy["max_total_micro_usd"]):
            continue
        rank = (cost, -sum(x[2] for x in combo), mem, names)
        if best is None or rank < best:
            best = rank
    check(best, "insufficient GPU, budget or model independence")
    cost, q, mem, names = best
    return dict(
        selected={s["id"]: x for s, x in zip(needs, names)},
        load_mib=mem,
        ceiling_micro_usd=cost,
    )


def observe(policy):
    cmd = policy["sensor"]
    check(
        isinstance(cmd, list) and cmd and all(type(x) == str for x in cmd), "bad sensor"
    )
    env = {
        k: os.environ[k] for k in ("PATH", "HOME", "SSH_AUTH_SOCK") if k in os.environ
    }
    obs = json.loads(subprocess.check_output(cmd, timeout=10, env=env))
    check(-2 <= time.time() - num(obs["at"]) <= 15, "stale sensor")
    check(
        obs["device"] == policy["device"] and obs["unified"] is policy["unified"],
        "wrong device",
    )
    check(
        type(obs["unified"]) is bool
        and (not obs["unified"] or obs["free_mib"] <= obs["ram_mib"]),
        "inconsistent capacity",
    )
    check(
        num(obs["util"]) <= num(policy["max_util"]) <= 100
        and num(obs["ram_mib"]) >= num(policy["min_ram_mib"]),
        "GPU or RAM pressure",
    )
    num(obs["free_mib"])
    return obs


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["plan", "run", "score"])
    p.add_argument("policy", type=Path)
    p.add_argument("manifest", type=Path)
    p.add_argument("dest", nargs="?")
    p.add_argument(
        "--flow", default=os.getenv("FLOW", "target/release/flashpoint-flow")
    )
    a = p.parse_args()
    policy_bytes = a.policy.read_bytes()
    policy = json.loads(policy_bytes)
    if a.mode == "score":
        print(
            json.dumps(
                score(
                    json.loads(subprocess.check_output([a.flow, "verify", a.manifest])),
                    policy,
                    a.dest,
                )
            )
        )
        return
    device = policy["device"]
    check(re.fullmatch("[A-Za-z0-9_-]{1,100}", device), "device id")
    locks = Path.home() / ".flashpoint-flow-locks"
    locks.mkdir(mode=0o700, exist_ok=True)
    with (locks / device).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = json.loads(a.manifest.read_text())
        obs = observe(policy)
        result = choose(plan, policy, obs)
        result["observation"] = obs
        result["policy_sha256"] = hashlib.sha256(policy_bytes).hexdigest()
        print(json.dumps(result), flush=True)
        if a.mode == "plan":
            return
        check(a.dest and not Path(a.dest).exists(), "fresh directory required")
        env = {}
        for s in plan["stages"]:
            if s["kind"] != "inference":
                continue
            name = result["selected"][s["id"]]
            check(re.fullmatch("[a-zA-Z0-9_-]{1,64}", name), "profile id")
            s["profile"] = name
            cfg = policy["pool"][name]["config"]
            env["FP_FLOW_INFER_" + name] = json.dumps(cfg)
            if cfg.get("bearer"):
                env["FP_FLOW_KEY_" + name] = os.environ["FP_FLOW_KEY_" + name]
        with tempfile.NamedTemporaryFile(dir=a.manifest.parent, mode="w") as f:
            json.dump(plan, f, sort_keys=True)
            f.flush()
            subprocess.run(
                [str(Path(a.flow).resolve()), "run", f.name, a.dest],
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
        result["report_sha256"] = hashlib.sha256(
            (Path(a.dest) / "report.json").read_bytes()
        ).hexdigest()
        with (Path(a.dest) / "admission.json").open("x") as f:
            json.dump(result, f)


if __name__ == "__main__":
    main()
