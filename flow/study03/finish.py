import json
import os
import sys
import time
from pathlib import Path

from full import cohort, readback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from escalate import agreement, dump, escalate
from risk import decide, evaluate, optimise


def label(x):
    return {"open": True, "closed": False, None: None}[x]


def main():
    os.umask(0o077)
    folder, hostfile, output = map(Path, sys.argv[1:4])
    plan = folder / "plan.json"
    p = json.loads(plan.read_text())
    hosts = json.loads(hostfile.read_text())
    rows = [readback(folder / str(i), plan) for i in range(2)]
    left, right = [{x["item"]: x for x in batch} for batch in rows]
    agreement(left, right)
    t = time.monotonic()
    final, votes = escalate(p, left, right, hosts, output, 1000)
    elapsed = time.monotonic() - t
    _, truth = cohort()
    ids = list(truth)
    train = ids[:200]
    test = ids[200:]
    policies = {}
    for rule in ["strict", "first", "second", "prefer_positive", "prefer_negative"]:
        policies[rule] = {
            k: decide(
                *(
                    label(x[k]["decision"]) if x[k]["status"] == "ok" else None
                    for x in (left, right)
                ),
                rule,
            )
            for k in ids
        }
    policies["escalate"] = {k: label(v) for k, v in final.items()}

    def pick(d, keys):
        return {k: d[k] for k in keys}

    runs = {}
    for name, pen in [
        ("safety", {"fp": 1, "fn": 10, "review": 2}),
        ("balanced", {"fp": 1, "fn": 1, "review": 1}),
        ("precision", {"fp": 10, "fn": 1, "review": 2}),
    ]:
        best, cal = optimise(
            pick(truth, train), {k: pick(v, train) for k, v in policies.items()}, pen
        )
        hold = {
            k: evaluate(pick(truth, test), pick(v, test), pen)
            for k, v in policies.items()
        }
        runs[name] = {
            "penalties": pen,
            "selected": best,
            "calibration": cal,
            "holdout": hold,
        }
        print(name, best, hold[best])
    calls = [r for w in rows for r in w if r["model"]]
    extra = list(votes.values())
    summary = {}
    for name, pred in policies.items():
        work = (
            [r for r in rows[0 if name == "first" else 1] if r["model"]]
            if name in ["first", "second"]
            else calls + (extra if name == "escalate" else [])
        )
        m = evaluate(truth, pred, {"fp": 1, "fn": 1, "review": 1})
        price = (
            sum(r["cost_usd"] for r in work)
            if all(r["cost_usd"] is not None for r in work)
            else None
        )
        summary[name] = dict(
            m,
            calls=len(work),
            tokens=sum(x["tokens"] for x in work),
            api_usd=price,
            api_usd_per_correct=price / m["correct"]
            if price is not None and m["correct"]
            else None,
        )
        print(name, summary[name])
    dump(
        output / "metrics.json",
        {
            "summary": summary,
            "risk": runs,
            "escalation_seconds": elapsed,
            "models": sorted({x["model"] for x in calls + extra}),
            "invalid": sum(r["status"] == "invalid" for r in calls + extra),
            "baseline_elapsed_ms": [
                json.loads((folder / str(i) / "report.json").read_text())["elapsed_ms"]
                for i in range(2)
            ],
        },
    )


if __name__ == "__main__":
    main()
