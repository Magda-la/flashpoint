import unittest, sys, tempfile, os, json, time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from risk import optimise, evaluate
from fleet import distribute, lease, sha
from escalate import escalate


class Decisions(unittest.TestCase):
    def test_risk(self):
        truth = {"a": True, "b": False}
        choices = {"a": {"a": True, "b": True}, "b": {"a": False, "b": False}}
        for fp, fn, w in [(1, 9, "a"), (9, 1, "b")]:
            self.assertEqual(
                optimise(truth, choices, {"fp": fp, "fn": fn, "review": 2})[0], w
            )
        self.assertRaises(ValueError, evaluate, truth, {}, dict(fp=1, fn=1, review=1))

    def test_lease(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"HOME": tmp}),
        ):
            obs = dict(
                device="demo",
                unified=True,
                util=4,
                ram_mib=5000,
                free_mib=5000,
                at=int(time.time()),
            )
            h = dict(
                device="demo",
                port=11600,
                max_util=90,
                min_ram_mib=2000,
                load_mib=4000,
                reserve_mib=1000,
                unified=True,
                sensor=[sys.executable, "-c", f"print({json.dumps(obs)!r})"],
            )
            with lease(h):
                with self.assertRaises(BlockingIOError), lease(h):
                    pass
            with lease(h):
                pass
            with self.assertRaises(ValueError), lease(dict(h, load_mib=4001)):
                pass

    def test_shards(self):
        x = distribute(range(60), {"left": 1, "right": 2})
        self.assertEqual(len(x["left"]), 20)
        self.assertEqual(sorted(x["left"] + x["right"]), list(range(60)))
        self.assertRaises(ValueError, distribute, [1, 1], {"x": 2})

    def test_escalate(self):
        def row(i, m, d):
            return dict(
                item=i,
                model=m,
                hash="h",
                objects={"r": sha(b"x")} if i != "none" else {},
                decision=d,
                status="ok" if d else "abstain",
            )

        a = {
            i: row(i, "a", v)
            for i, v in zip(["same", "diff", "none"], ["yes", "no", ""])
        }
        b = {i: row(i, "b", v) for i, v in zip(a, ["yes", "yes", ""])}
        p = dict(
            items=[dict(id=k, evidence=list(v["objects"])) for k, v in a.items()],
            objects={"r": {"text": "x"}},
        )
        with (
            tempfile.TemporaryDirectory() as t,
            patch(
                "escalate.dispatch", return_value={"diff": row("diff", "c", "no")}
            ) as send,
        ):
            base = Path(t)
            h = {"h": {"config": {"model": "c"}}}
            final, _ = escalate(p, a, b, h, base / "ok", 1)
            self.assertEqual(final, {"diff": "no", "same": "yes", "none": None})
            self.assertEqual(
                [x["id"] for x in send.call_args.args[0]["items"]], ["diff"]
            )
            escalate(p, a, b, h, base / "zero", 0)
            send.assert_called_once()
            p["objects"]["r"]["text"] = "drift"
            self.assertRaises(ValueError, escalate, p, a, b, h, base / "changed", 2)


if __name__ == "__main__":
    unittest.main()
