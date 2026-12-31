"""Only unresolved, evidenced records may enter the next inference wave."""

from fleet import check, dispatch, dump, num, sha


def agreement(left, right):
    check(set(left) == set(right), "reviewer membership drift")
    out = {}
    for k, l in left.items():
        r = right[k]
        check(
            l["item"] == r["item"] == k and l["objects"] == r["objects"],
            "evidence drift",
        )
        if l["model"] and l["model"] == r["model"]:
            raise ValueError("not independent")
        out[k] = (
            l["decision"]
            if l["status"] == r["status"] == "ok" and l["decision"] == r["decision"]
            else None
        )
    return out


def escalate(plan, left, right, hosts, root, cap):
    base = agreement(left, right)
    ids = [i["id"] for i in plan["items"]]
    check(len(base) == len(ids) and set(ids) == set(base), "wrong cohort")
    seen = {r["model"] for wave in (left, right) for r in wave.values()}
    check(
        all(h["config"]["model"] not in seen for h in hosts.values()), "reviewer reuse"
    )
    for item in plan["items"]:
        check(
            left[item["id"]]["objects"]
            == {k: sha(plan["objects"][k]["text"].encode()) for k in item["evidence"]},
            "object changed",
        )
    items = [i for i in plan["items"] if base[i["id"]] is None and i["evidence"]][
        : num(cap)
    ]
    sub = dict(
        plan,
        items=items,
        objects={k: plan["objects"][k] for i in items for k in i["evidence"]},
        max_calls=len(items),
    )
    root.mkdir(mode=0o700)
    dump(root / "lineage.json", {k: [left[k]["hash"], right[k]["hash"]] for k in ids})
    dump(root / "plan.json", sub)
    votes = dispatch(sub, hosts, root / "workers") if items else {}
    final = base.copy()
    for k, v in votes.items():
        check(
            base[k] is None and v["objects"] == left[k]["objects"], "invalid escalation"
        )
        if v["status"] == "ok" and any(
            r["status"] == "ok" and r["decision"] == v["decision"]
            for r in (left[k], right[k])
        ):
            final[k] = v["decision"]
    dump(root / "decisions.json", final)
    return final, votes


if __name__ == "__main__":
    import argparse
    import json
    import os
    from pathlib import Path

    from fleet import verify

    os.umask(0o077)
    cli = argparse.ArgumentParser(
        description="Escalate two verified single-stage runs from the same manifest"
    )
    for key in ("plan", "left", "right", "hosts", "new"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--cap", required=True, type=int)
    args = cli.parse_args()
    p = json.loads(args.plan.read_text())
    check(
        len(p["stages"]) == 1
        and p["stages"][0]["kind"] == "inference"
        and not p.get("variants"),
        "single-stage only",
    )

    def reviewer(d):
        models = {
            x["model"]
            for x in json.loads((d / "report.json").read_text())["records"]
            if x["model"]
        }
        check(len(models) == 1, "expected one reviewer")
        return {r["item"]: r for r in verify(d, p, models.pop())}

    final, votes = escalate(
        p,
        reviewer(args.left),
        reviewer(args.right),
        json.loads(args.hosts.read_text()),
        args.new,
        args.cap,
    )
    print(
        json.dumps(
            {
                "escalated": len(votes),
                "unresolved": sum(v is None for v in final.values()),
            }
        )
    )
