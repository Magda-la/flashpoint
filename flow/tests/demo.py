import tempfile, subprocess, json, os, pathlib

exe = os.getenv("FLOW", "target/debug/flashpoint-flow")
with tempfile.TemporaryDirectory() as d:
    r = json.loads(
        subprocess.check_output([exe, "run", "examples/demo.json", d + "/run"])
    )
    assert len(r["records"]) == 26
    by = {x["id"]: x for x in r["records"]}
    assert by["baseline/screen/a"]["decision"] == "1"
    assert by["baseline/screen/b"]["status"] == "cached"
    assert by["baseline/first/c"]["status"] == "skipped"
    assert by["primary/first/a"]["status"] == "abstain"
    print("PASS demo")
