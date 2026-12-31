"""Select a policy on labelled calibration cases only. No model calls."""

from schedule import check, num


def evaluate(truth, decisions, penalties):
    check(set(truth) == set(decisions) and truth, "unmatched ids")
    check(set(penalties) == {"fp", "fn", "review"}, "expected fp,fn,review")
    for v in penalties.values():
        num(v)
    out = {"tp": 0, "tn": 0, "fp": 0, "fn": 0, "review": 0}
    for k, actual in truth.items():
        pred = decisions[k]
        check(
            type(actual) is bool and (type(pred) is bool or pred is None),
            "expected boolean or null",
        )
        out[
            "review"
            if pred is None
            else ("t" if pred == actual else "f") + ("p" if pred else "n")
        ] += 1
    n = len(truth)
    return dict(
        out,
        n=n,
        correct=out["tp"] + out["tn"],
        loss=sum(out[k] * p for k, p in penalties.items()),
        coverage=1 - out["review"] / n,
    )


def optimise(truth, policies, penalties):
    scores = {name: evaluate(truth, pred, penalties) for name, pred in policies.items()}
    check(scores, "empty policy set")
    winner = min(scores, key=lambda k: (scores[k]["loss"], scores[k]["review"], k))
    return winner, scores


def decide(left, right, mode):
    if mode == "strict":
        return left if left == right else None
    if mode == "first":
        return left
    if mode == "second":
        return right
    check(mode in ("prefer_positive", "prefer_negative"), "unknown rule")
    if left is None or right is None:
        return None
    return left or right if mode == "prefer_positive" else left and right


if __name__ == "__main__":
    import json
    import sys

    with open(sys.argv[1]) as f:
        v = json.load(f)
    name, metrics = optimise(**v)
    print(json.dumps({"selected": name, "metrics": metrics}))
