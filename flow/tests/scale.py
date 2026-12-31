import subprocess, os, tempfile, json, time, collections

exe = os.getenv("FLOW", "target/debug/flashpoint-flow")
with tempfile.TemporaryDirectory(dir="examples") as d:
    from pathlib import Path

    p = Path(d)
    (p / "gate.wat").write_bytes(Path("examples/gate.wat").read_bytes())
    plan = json.loads(Path("examples/demo.json").read_bytes())
    n = 1000
    plan["items"] = [
        {"id": str(i), "value": i % 20, "evidence": ["source", "memo"]}
        for i in range(n)
    ]
    m = p / "scale.json"
    m.write_text(json.dumps(plan))
    t = time.perf_counter()
    r = json.loads(subprocess.check_output([exe, "run", m, p / "store"]))
    elapsed = time.perf_counter() - t
    assert json.loads(subprocess.check_output([exe, "verify", p / "store"])) == r
    data = {x["id"]: x for x in r["records"]}
    assert len(data) == len(r["records"]) == 2 * (4 * n + 1)
    for i in range(n):
        for v in ["primary", "baseline"]:
            assert data[f"{v}/screen/{i}"]["decision"] == str(int(i % 20 >= 10))
            assert data[f"{v}/first/{i}"]["status"] == (
                "skipped" if i % 20 < 10 else "abstain" if v == "primary" else "ok"
            )
    print(
        len(data),
        round(elapsed, 3),
        collections.Counter(x["status"] for x in data.values()),
    )
