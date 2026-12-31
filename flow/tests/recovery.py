import json, tempfile, subprocess, os, shutil
from pathlib import Path

exe = os.getenv("FLOW", "target/debug/flashpoint-flow")


def cli(*args, fail=False):
    p = subprocess.run([exe, *args], capture_output=True)
    assert bool(p.returncode) == fail, (args, p.stderr[:300])
    if not fail:
        return json.loads(p.stdout)


with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    m = p / "manifest.json"
    a = p / "A"
    b = p / "B"
    shutil.copy("examples/gate.wat", p)
    original = Path("examples/demo.json").read_bytes()
    m.write_bytes(original)
    r = cli("run", m, a)
    cli("run", m, a, fail=True)
    assert cli("replay", a) == r == cli("verify", a)
    assert cli("explain", a, "baseline/screen/a") == r["records"][0]
    cli("run", m, b)
    assert cli("compare", a, b) == {}
    (a / "report.json").unlink()
    (a / "9.json").unlink()
    m.write_bytes(original + b" ")
    cli("resume", m, a, fail=True)
    m.write_bytes(original)
    (a / "9.submitted").touch()
    cli("resume", m, a, fail=True)
    (a / "9.submitted").unlink()
    resumed = cli("resume", m, a)
    assert resumed["run"] == r["run"] and resumed["records"][:-1] == r["records"][:-1]
    assert cli("compare", a, b) == {}
    f = a / "0.json"
    data = json.loads(f.read_text())
    data["records"][0]["decision"] = "bad"
    f.write_text(json.dumps(data))
    for cmd in ["verify", "replay"]:
        cli(cmd, a, fail=True)
    for idx, change in enumerate(
        [
            {"depends": ["bad"]},
            {"independent": True},
            {"kind": "shell"},
            {"module": "../gate.wat"},
        ]
    ):
        plan = json.loads(original)
        plan["stages"][0].update(change)
        m.write_text(json.dumps(plan))
        cli("run", m, p / str(idx), fail=True)
    print("PASS sealed replay, recovery, drift, tamper, no overwrite, policy")
