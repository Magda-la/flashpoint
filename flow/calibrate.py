"""Bounded synthetic two-family calibration on an explicitly configured local Ollama."""

import json, os, tempfile, sys, subprocess, collections
from pathlib import Path
from schedule import score

os.umask(0o077)
exe = os.environ.get("FLOW", "target/release/flashpoint-flow")
where = Path(sys.argv[1])
where.mkdir(mode=0o700)
models = {"q": "qwen3:0.6b", "g": "gemma3:1b"}
sensor = sys.argv[2:]
device = json.loads(subprocess.check_output(sensor))
root = Path(__file__).resolve().parent
policy = dict(
    sensor=sensor,
    device=device["device"],
    unified=device["unified"],
    max_util=85,
    min_ram_mib=6200,
    reserve_mib=2500,
    max_total_micro_usd=0,
    routes={},
    pool={},
)
for k, m in models.items():
    cfg = dict(
        endpoint=os.environ["FLOW_ENDPOINT"],
        provider="ollama",
        model=m,
        indexed=True,
        max_input_tokens=2048,
        max_output_tokens=96,
        token_budget=100000,
        max_calls=40,
        rpm=60,
        timeout_ms=60000,
        input_usd_per_million=0,
        output_usd_per_million=0,
    )
    policy["pool"][k] = dict(
        config=cfg,
        load_mib=1600 if k == "q" else 2000,
        quality=dict(tested=1, correct=0, model=m),
        capabilities=["status"],
    )


def make(stage, words):
    objects = {}
    items = []
    truth = {}
    for i, word in enumerate(words):
        name = "item" + str(i)
        objects[name] = dict(text="Status: " + word, **{"class": "primary"})
        items.append(dict(id=name, value=0, evidence=[name]))
        truth[name] = word
    return dict(
        version=1, objects=objects, items=items, stages=stage, max_calls=40
    ), truth


def reviewer(k):
    return dict(
        id=k,
        profile=k,
        independent=True,
        kind="inference",
        choices=["pending", "passed"],
        prompt="Extract the exact lowercase status. Cite source 1.",
    )


def launch(name, stages, words):
    plan, truth = make(stages, words)
    file = where / (name + ".json")
    file.write_text(json.dumps(plan))
    op = where / (name + ".policy")
    op.write_text(json.dumps(policy))
    dest = where / name
    subprocess.run(
        [
            sys.executable,
            str(root / "schedule.py"),
            "run",
            op,
            file,
            dest,
            "--flow",
            exe,
        ],
        check=True,
    )
    report = json.loads(subprocess.check_output([exe, "verify", dest]))
    print(
        [(r["stage"], r["decision"], r["status"]) for r in report["records"]],
        flush=True,
    )
    return report, truth


for k in models:
    policy["routes"][k] = dict(
        allow=[k], min_bps=0, min_tests=1, capabilities=["status"], max_micro_usd=0
    )
    r, t = launch("cal-" + k, [reviewer(k)], ["passed", "pending", "pending", "passed"])
    policy["pool"][k]["quality"] = score(r, t, k)
    print(policy["pool"][k]["quality"])
for k in ["first", "second"]:
    policy["routes"][k] = dict(
        allow=list(models),
        min_tests=4,
        min_bps=5000,
        capabilities=["status"],
        max_micro_usd=0,
    )
r, t = launch(
    "dual",
    [
        reviewer("first"),
        reviewer("second"),
        dict(
            id="review",
            kind="consensus",
            depends=["first", "second"],
            policy="unanimous",
            quorum=2,
        ),
    ],
    ["pending", "passed"],
)
print(
    "correct consensus",
    sum(x["decision"] == t[x["item"]] for x in r["records"] if x["stage"] == "review"),
    "of",
    len(t),
)
print("tokens", sum(x["tokens"] for x in r["records"]))
