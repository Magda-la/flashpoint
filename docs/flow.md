# Try Flashpoint Flow without a model

**Flow 0.3.0-alpha.3 is an optional source preview.** It runs a reviewed sequence of steps over a batch, records the evidence available at each step and compares alternative decisions. It is a separate command, not an upgrade to the [Core 0.2.0 service](production.md), an AI model or a hosted scheduler. Core needs none of Flow's dependencies.

## The question

In the [demo](../flow/examples/demo.json), the inspection register says **pending**. A summary memo says **passed**. Instead of averaging those claims, run the same review twice: once with both documents, once excluding summaries. Keep both records so a reviewer can see which decision depended on the memo.

## Build from a reviewed checkout

Use a trusted Unix workstation with Git, a C toolchain and current stable Rust supporting edition 2024. This example needs no API key, GPU, Docker, database server or model. Cargo may fetch packages on the first build. The `v0.2.0` tag contains Core only. Clone the whole tree since Flow shares Core's WebAssembly module.

```sh
set -eu
umask 077
git clone --branch main --depth 1 https://github.com/Magda-la/flashpoint.git flashpoint-preview
cd flashpoint-preview/flow
git rev-parse HEAD
cargo build --locked --release --target-dir target
export FLOW="$PWD/target/release/flashpoint-flow"
"$FLOW" --version
```

Record the printed revision and pin it before repeating a study. For a repeatable installation, keep the binary, locked source and example modules together in a versioned directory. There is no need to install a background service.

## Run, reopen and explain

Continue in `flow/` in the same shell. Use a fresh private directory for each run.

```sh
state=$(mktemp -d)
"$FLOW" run examples/demo.json "$state/run" > "$state/result.json"
"$FLOW" verify "$state/run" > "$state/verified.json"
cmp "$state/result.json" "$state/verified.json"
"$FLOW" sensitivity "$state/run"
"$FLOW" explain "$state/run" baseline/review/a
"$FLOW" explain "$state/run" primary/review/a
```

| Check | Expected result | Interpretation |
|---|---|---|
| `cmp` | Exit 0 with no output | A new process verified the recorded output, without doing the work again. |
| `sensitivity` | `changed: 5`, `total: 13` for `primary` | Five counterpart records changed, including a final aggregate. This does not mean five people or five errors. |
| `baseline/review/a` | `disagree` | Both sources were present. |
| `primary/review/a` | `pending` | Removing the summary changed the vote. An abstention is not a vote against the register. |

The [26-record demo test](../flow/tests/demo.py) also covers a cache hit and skipped work. For a visual inspection open [Mission Control](../flow/control/README.md) locally and load `verified.json`. The viewer displays the file; it does not certify it. Keep the original directory, not just the export, for later verification.

## Run the policy experiment

From `flow/`, using Python 3.12 and the binary built above:

```sh
python3.12 -B tests/demo.py
(cd study03 && python3.12 -B -m unittest -v && python3.12 -B study.py)
```

This creates a fresh folder under `study03/runs/`. The script generates synthetic documents, keeps labels out of the inputs, verifies the ledger and scores 12 policies. Compare the [published counts](../flow/study03/results.json) and [interpretation](research.md#what-does-a-wrong-answer-cost). The study runs offline by default. A different build may have a different executable digest; do not edit digest fields to force a match.

## Operating limits

- **Trust the plan before running it.** Use small, reviewed manifests and authorised inputs. The graph, objects and reports are memory-resident. Stages run in order; parallel work happens in bounded batches inside a stage. Deadlines stop new batches, not work already in flight.
- **Separate verification from judgement.** `verify` and `replay` check saved results. Hashes can detect accidental changes; they are not a signature, independent proof of truth or permission to act. Check citations against the authoritative record at the cut-off. Hold unresolved conflicts for a person.
- **Protect the directory.** It may contain identifiers, decisions, object hashes, outputs and model settings. Limit access and retention. Never commit private runs or credentials. Do not expose the viewer or a runner on the public Internet.
- **On interruption**, preserve the directory. Use `resume` only with the original binary and matching inputs. An inference submission without a completed checkpoint needs provider reconciliation. Do not delete the marker or blindly resubmit. `verify` is not a retry.
- **On upgrade**, run the demo from a separate versioned checkout. Retain the previous binary and private runs until read-back succeeds. To roll back, select the old executable and its matching state. Removing the preview does not require changing Core, its database or its service.

[Plan format and recovery](../flow/README.md) · [Evidence rules](../flow/VERIFY.md) · [Optional inference](../flow/INFERENCE.md) · [Admission limits](../flow/SCHEDULING.md) · [Fleet operation](../flow/FLEET.md) · [Object transfer](../flow/fabric/README.md)
