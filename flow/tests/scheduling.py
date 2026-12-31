import json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schedule import choose, observe, score


def rejects(f):
    try:
        f()
    except ValueError:
        return
    raise AssertionError("unexpected admission")


plan = {"items": [{}], "stages": [dict(id="a", kind="inference", profile="review")]}
obs = dict(
    device="lab",
    unified=True,
    ram_mib=8000,
    free_mib=8000,
    util=15,
    at=int(time.time()),
)


def leg(model, quality, rate):
    return dict(
        config=dict(
            model=model,
            max_calls=4,
            token_budget=50000,
            input_usd_per_million=rate,
            output_usd_per_million=rate,
        ),
        quality=dict(model=model, tested=100, correct=quality),
        load_mib=2400,
        capabilities=["read"],
    )


p = dict(
    routes=dict(
        review=dict(
            allow=["a", "b"],
            capabilities=["read"],
            min_tests=80,
            min_bps=8500,
            max_micro_usd=15000,
        )
    ),
    pool=dict(a=leg("blue", 86, 1), b=leg("green", 99, 2)),
    reserve_mib=1500,
    max_total_micro_usd=30000,
    min_ram_mib=3000,
    max_util=80,
    unified=True,
    device="lab",
)


def probe(**kw):
    p["sensor"] = [
        sys.executable,
        "-c",
        "print(" + repr(json.dumps(dict(obs, **kw))) + ")",
    ]
    return observe(p)


assert choose(plan, p, probe())["selected"] == {"a": "a"}
for change in [dict(util=91), dict(device="other"), dict(at=0), dict(ram_mib=1000)]:
    rejects(lambda: probe(**change))
rejects(lambda: choose(plan, p, probe(free_mib=3000)))
p["pool"]["a"]["quality"]["correct"] = 84
assert choose(plan, p, probe())["selected"] == {"a": "b"}
p["pool"]["b"]["capabilities"] = []
rejects(lambda: choose(plan, p, obs))
p["pool"]["b"]["capabilities"] = ["read"]
p["pool"]["a"]["quality"]["correct"] = 86
plan["stages"].append(dict(plan["stages"][0], id="b"))
r = choose(plan, p, obs)
assert r["load_mib"] == 4800 and r["ceiling_micro_usd"] == 13824
rejects(lambda: choose(plan, p, probe(free_mib=6200)))
p["max_total_micro_usd"] = 13823
rejects(lambda: choose(plan, p, obs))
x = dict(
    model="blue", variant="baseline", item="k", stage="s", decision="yes", status="ok"
)
assert score({"records": [x]}, {"k": "yes"}, "s")["correct"] == 1
rejects(lambda: score({"records": [x, x]}, {"k": "yes"}, "s"))
print(
    "PASS freshness, device, utilisation, RAM, combined memory, calibration, cost, capability and duplicate controls"
)
