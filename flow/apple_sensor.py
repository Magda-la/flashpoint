"""Apple Silicon only: estimate reclaimable capacity, not physical free memory."""

import time, json, re, subprocess, plistlib

rows = plistlib.loads(
    subprocess.check_output(["ioreg", "-r", "-d", "1", "-c", "AGXAccelerator", "-a"])
)
if len(rows) != 1:
    raise ValueError("expected one integrated GPU")
vm = subprocess.check_output(["vm_stat"], text=True)
ps = int(re.search(r"page size of (\d+)", vm)[1])
counts = {k: int(n) for k, n in re.findall(r"^([^:]+):\s+(\d+)\.", vm, re.M)}
mb = (
    (counts["Pages free"] + min(counts["Pages inactive"], counts["File-backed pages"]))
    * ps
    // 1048576
)
print(
    json.dumps(
        dict(
            device="apple-local",
            unified=True,
            ram_mib=mb,
            free_mib=mb,
            at=int(time.time()),
            util=rows[0]["PerformanceStatistics"]["Device Utilization %"],
        )
    )
)
