"""Reconcile full-study escalations without submitting inference."""

import json
import sys
from pathlib import Path

from full import cohort, readback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from escalate import agreement
from fleet import check, verify
from risk import evaluate


def get(path):
    return json.loads(path.read_bytes())


def audit(base, root, hostfile):
    hosts = get(hostfile)
    plan = get(base / "plan.json")
    a, b = [
        {x["item"]: x for x in readback(base / str(i), base / "plan.json")}
        for i in range(2)
    ]
    strict = agreement(a, b)
    check(
        {k: [a[k]["hash"], b[k]["hash"]] for k in a} == get(root / "lineage.json"),
        "parent mismatch",
    )
    expected = {
        i["id"] for i in plan["items"] if i["evidence"] and strict[i["id"]] is None
    }
    d = root / "workers"
    alloc = get(d / "allocation.json")["allocation"]
    completed = get(d / "complete.json")["receipts"]
    votes = {}
    for k, ids in alloc.items():
        size = hosts[k].get("batch_size", 32)
        for n in range(0, len(ids), size):
            name = f"{k}-{n:08d}"
            sub = get(d / (name + ".json"))
            rows = verify(d / ("run-" + name), sub, hosts[k]["config"]["model"])
            check([x["item"] for x in rows] == ids[n : n + size], "host mismatch")
            for x in rows:
                i = x["item"]
                check(
                    i not in votes
                    and x["objects"] == a[i]["objects"]
                    and x["model"] not in {a[i]["model"], b[i]["model"]},
                    "invalid reviewer or inputs",
                )
                votes[i] = x
    check(
        set(votes) == expected
        and {k: x["hash"] for k, x in votes.items()} == completed,
        "incomplete or duplicate allocation",
    )
    final = strict.copy()
    for k, v in votes.items():
        if v["status"] == "ok" and v["decision"] in [
            x[k]["decision"] for x in (a, b) if x[k]["status"] == "ok"
        ]:
            final[k] = v["decision"]
    check(final == get(root / "decisions.json"), "decision drift")
    labels = cohort()[1]
    m = evaluate(
        labels,
        {k: None if v is None else v == "open" for k, v in final.items()},
        {"fp": 1, "fn": 1, "review": 1},
    )
    results = get(root / "metrics.json")["summary"]["escalate"]
    check(all(results[k] == v for k, v in m.items()), "score drift")
    print("verified", len(final), "cases,", len(votes), "escalations", m)


if __name__ == "__main__":
    audit(*map(Path, sys.argv[1:]))
