# Flashpoint Flow · Mission Control 2.0

Open `index.html` directly in a modern browser. No build, web server, external assets or network access required. **Open report** reads one local Flow JSON file into memory. Reload to forget it. Opening another current run clears the comparison. Invalid files leave the previous selection intact.

- **Overview** shows whole-run wall time (not summed task time), tokens, known USD subtotal and the number of unpriced records. A null cost is unknown, not free. Status buttons toggle ledger filters.
- **Graph** shows current records and parent → child edges regardless of ledger filters. Scroll or tab through the nodes. Missing links and cycles are flagged; cyclic and blocked nodes share a final column. Select a node or ledger ID to inspect the full JSON and navigate parents, children and citations. Escape closes the drawer.
- **Compare baseline** joins by exact record ID, not stage or position. Added and removed are relative to the baseline. Changed means any field differs, including timing, extra fields, array order or nested object serialisation. Inspect the record for changed keys and both versions. Removed rows show baseline values. Search, filters and sort use the current version where present.
- **Export current matches** downloads all matching current records in ledger order, including undisplayed pages, with original run metadata and extra fields. It excludes removed records and does not recalculate wall time or include filtered-out ancestors. This is a subset, not a redacted report: check sensitive fields before sharing.

Input: JSON object with string `run`, `manifest`, non-negative `elapsed_ms` and `records` array. Each record requires string `id` (unique, non-empty), `stage`, `variant`, `item`, `kind`, `status` (non-empty), `decision`, `model`, `hash`, `input_hash`; string arrays `parents`, `citations`; non-negative numeric `tokens`, `elapsed_ms`, and `cost_usd` (also accepts null). The graph is rendered in memory; large runs may take time.

## Offline browser test

With Python Playwright and a local Chromium browser already available, run `python3 -B flow/control/test.py` from the repository root. Defaults to installed macOS Edge or Playwright Chromium; set `FLOW_BROWSER=chrome` or `FLOW_BROWSER=msedge` to select a channel. Uses synthetic in-memory files and an offline browser context, checks the downloaded JSON, and retains no fixtures.

## Live, read-only observer

From the repository root, after Flow creates its private run directory:

```sh
python3 -B flow/control/live.py /path/to/run
# Optional: include process statistics for a known local Flow runner
python3 -B flow/control/live.py /path/to/run --pid 12345
```

Python 3.9+ standard library; macOS or Linux. Open the printed `http://127.0.0.1:<port>/` directly, with username `flow` and the random password printed at launch. The port is ephemeral unless `--port` is supplied. Keep the terminal private. HTTP Basic is not encryption: do not proxy, tunnel or expose the service. Both the page and `/events` require authentication. No directory listing, arbitrary file endpoint, uploads, execution controls or remote bind. Ctrl-C stops only the viewer. Restarting generates new credentials; browsers may cache Basic credentials, so use a private window and close it afterwards.

- The server opens one existing owner-only directory, reads without taking the runner lock, and never writes to the run. Use a trusted local run; records can contain sensitive fields. The browser receives records, not the header input map. Opening `index.html` directly still uses the offline CSP and makes no network requests.
- Server-sent events carry host statistics roughly once per second and a full execution snapshot on change or reconnection. Progress counts contiguous sealed `0.json`, `1.json`, … batches against `header.json` count. Only published work is visible, not in-flight individual items. A matching next `N.submitted` means submission was marked, **not** proof of ongoing work or permission to retry. An interrupted run can remain waiting indefinitely. Connection status describes the viewer, not runner health.
- **Complete** requires a sealed `report.json` matching the header, ordered batches and records. It does not imply successful decisions. Checks include SHA-256 receipts (compact sorted Flow JSON with the object's hash set to null), header links, indices, unique IDs and prior parents. Seals check consistency, not authenticity. Use original runner files, not rewritten JSON. Missing final wall time displays Pending; partial exports have `elapsed_ms: null` and are not final reports. Invalid checkpoints hide the ledger. Rechecking the whole published prefix and rendering the graph can slow updates on large runs.
- Host CPU is busy time across logical processors between samples (Linux iowait counted idle). Host memory is an estimate in GiB: Linux total minus available; macOS anonymous, wired and compressor pages. A dash means warming up or unavailable. These are machine-wide, not attributed to Flow. Optional PID data uses `/bin/ps` CPU percentage, resident MiB and native process state (`R` running, `S` sleeping, etc.), excluding children. CPU averaging is OS-specific. Choose the correct PID yourself: no run-to-process association is inferred. Observation stops on disappearance, sampling failure or a changed start time; process exit alone never implies a completed run.

### Live acceptance

```sh
cd flow/control
python3 -B -m unittest -v test_live
python3 -B test.py
```

The live suite uses the same Playwright browser selection as the offline suite. It publishes synthetic receipts atomically in a disposable directory, exercises authentication and invalid receipts, observes a disposable process exit and checks live updates, real telemetry, preserved filtering, graph and completion without a reload. No real missions, provider calls or deployment required.
