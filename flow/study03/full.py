"""Run full blind study via explicit local operator policies; no model downloads."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from study import FLOW, ROOT, cohort, digest, plan


def prepare(dest):
    cases, _ = cohort()
    p = plan(cases, "single", False)
    p["stages"][0]["concurrency"] = 2
    dest.write_text(json.dumps(p, sort_keys=True))
    return p


def readback(dest, manifest):
    p = json.loads(manifest.read_text())
    raw = subprocess.check_output([FLOW, "verify", dest])
    header = json.loads((dest / "header.json").read_text())
    if header["inputs"]["manifest"] != digest(manifest.read_bytes()) or header[
        "inputs"
    ]["binary"] != digest(FLOW.read_bytes()):
        raise ValueError("run drift")
    rows = json.loads(raw)["records"]
    if [x["item"] for x in rows] != [x["id"] for x in p["items"]]:
        raise ValueError("item mismatch")
    return rows


if __name__ == "__main__":
    os.umask(0o077)
    d = Path(sys.argv[1])
    d.mkdir(exist_ok=False)
    file = d / "plan.json"
    p = prepare(file)
    for i, policy in enumerate(sys.argv[2:]):
        target = d / str(i)
        t = time.monotonic()
        subprocess.run(
            [
                sys.executable,
                ROOT.parent / "schedule.py",
                "run",
                policy,
                file,
                target,
                "--flow",
                FLOW,
            ],
            check=True,
        )
        rows = readback(target, file)
        print(
            i,
            len(rows),
            sum(x["tokens"] for x in rows),
            round(time.monotonic() - t, 3),
            flush=True,
        )
