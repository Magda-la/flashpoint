import json, os, subprocess, tempfile, hashlib, shutil
from pathlib import Path

exe = os.getenv("FLOW", "target/debug/flashpoint-flow")
with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    m = p / "plan"
    shutil.copy("examples/gate.wat", p)
    original = json.loads(Path("examples/demo.json").read_text())
    data = b"Inspection pending"
    h = hashlib.sha256(data).hexdigest()
    (p / "objects").mkdir()
    obj = p / "objects" / h
    obj.write_bytes(data)
    original["objects"]["source"] = {"class": "primary", "sha256": h}
    original["stages"][3]["policy"] = "quorum"

    def run(plan, path, fail=False):
        m.write_text(json.dumps(plan))
        r = subprocess.run([exe, "run", m, p / path], capture_output=True)
        assert bool(r.returncode) == fail, r.stderr
        if not fail:
            return json.loads(r.stdout)

    r = run(original, "a")
    assert data.decode() not in json.dumps(r)
    assert json.loads(subprocess.check_output([exe, "compare", p / "a", p / "a"])) == {}
    assert (
        json.loads(subprocess.check_output([exe, "sensitivity", p / "a"]))["primary"][
            "changed"
        ]
        >= 2
    )
    obj.write_bytes(b"drift")
    run(original, "b", True)
    obj.write_bytes(data)
    original["variants"]["primary"] = ["typo"]
    run(original, "c", True)
    print("PASS external object, sensitivity, drift, invalid exclusion")
