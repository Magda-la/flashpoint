"""Print a single GPU observation on the inference host. Linux only."""

import argparse, json, time, subprocess
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--gpu", type=int, default=0)
p.add_argument("--unified", action="store_true")
args = p.parse_args()
info = {
    k: int(v.split()[0]) // 1024
    for k, v in (
        s.split(":", 1) for s in Path("/proc/meminfo").read_text().splitlines()
    )
}
raw = subprocess.check_output(
    [
        "nvidia-smi",
        "-i",
        str(args.gpu),
        "--query-gpu=uuid,memory.free,utilization.gpu",
        "--format=csv,noheader,nounits",
    ],
    timeout=4,
    text=True,
)
uuid, free, util = map(str.strip, raw.strip().split(","))
ram = info["MemAvailable"]
print(
    json.dumps(
        dict(
            device=uuid,
            at=int(time.time()),
            free_mib=ram if args.unified else int(free),
            ram_mib=ram,
            util=int(util),
            unified=args.unified,
        )
    )
)
