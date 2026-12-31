# Flashpoint Flow 0.3.0-alpha.3

Optional Rust CLI for conditional batches, evidence experiments and verified read-back. Core stays standalone. Unix, Rust 2024. Run from `flow/` on a trusted machine with an operator-reviewed manifest. No credentials or models required for this example.

```sh
cargo build --release --locked
export FLOW=target/release/flashpoint-flow
D=$(mktemp -d)
"$FLOW" run examples/demo.json "$D/run" > "$D/results.json"
"$FLOW" verify "$D/run" > "$D/verified.json"
"$FLOW" sensitivity "$D/run"
"$FLOW" explain "$D/run" primary/review/a
```

Open [Mission Control](control/index.html) locally and load the verified JSON. The viewer is offline and does not itself verify files. See [controls](control/README.md). Inspect, verify and replay all validate and emit the recorded result, never re-executing a model. `compare DIR DIR` identifies record-level output, citation ID or input drift, not clock noise. `sensitivity DIR` compares decision, status and citation IDs with baseline across all records, including aggregate stages. A changed record is not a demonstrated error.

## Fleet execution and risk-aware review

[Operator guide](FLEET.md) · [Full live study](study03/FULL.md). `fleet.py` shards independent reviews across GPU hosts with process-held leases. `escalate.py` sends only unresolved, evidenced items to a different model. `risk.py` selects a decision rule from labelled examples using separate false-alarm, miss and review penalties. These optional Python tools coordinate the Rust executor; direct CLI calls do not participate in fleet leases.

## Alpha 2 tools

[Transfer content-addressed objects over S3](fabric/README.md) · [Live Mission Control](control/README.md) · [Reproduce Case Study 03](study03/README.md)

## Capacity-aware runs

Use the [operator scheduler](SCHEDULING.md) for measured GPU admission and model selection. The bare Rust CLI does **not** enforce host capacity. Choose strict extractive quotes or indexed document selection per profile.

## Author a plan

Start with [demo](examples/demo.json). Version 1 uses JSON, stages in dependency order, unique ASCII IDs and immutable item values. Dependencies name earlier per-item stages. Stages and variants execute serially, items within a stage in bounded parallel chunks. `when` gates on a single parent decision. `reduce` is a terminal histogram. Skips propagate, invalid results hold descendants unless gated out. `fail_fast` stops after the batch, not mid-flight. `deadline_ms` gates new batches per invocation, not active requests.

* `wasm` loads a reviewed sibling module with `run(i64) -> i64` under Core limits. A sole WASM parent supplies its output; otherwise the original item value is used. `coalesce` reuses only identical root inputs in a stage and variant. Never coalesce independent reviews.
* `objects` holds `{ "class":"primary", "text":"..." }` or `{ "class":"primary", "sha256":"<lowercase digest>" }` referencing a regular UTF-8 file `objects/<digest>` beside the plan. Use protected storage and opaque IDs. Objects can be shared across items via evidence IDs. Each variant lists excluded classes. `baseline` is automatic. No remote fetching or cross-runner cache.
* `match` checks a literal needle. `inference` uses [operator profiles](INFERENCE.md), sends only selected evidence, item value and instructions, not prior answers. See [review example](examples/review.json): configure first and second with distinct model names. Explicit choices required. Empty evidence abstains. Use `when` for selective escalation, not implicit fallback. Independent inference stages require different configured model strings; aliases and actual independence cannot be established by this check.
* `consensus` supports [four policies](VERIFY.md). Unanimity excludes abstentions; require quorum for minimum agreement. Receipts include authorised IDs, first matching UTF-8 byte offset, length and quote digest for validated citations. Existence is not relevance or truth.

## Recovery and scope

`resume PLAN DIR` requires matching manifest bytes, binary, objects, modules and profile settings. It reuses sealed batches, not partial results within a failed wave. An inference submission marker without a checkpoint blocks retry. Reconcile with the provider; never erase markers to force replay. On resume elapsed time describes that invocation. Private run directories contain decisions, identifiers, hashes and model metadata; restrict access and retention. SHA-256 checks detect corruption, not malicious rewriting. No encryption, signing or exactly-once external side effects. Use small bounded plans: reports, objects and graph are memory resident. Scope: local coordinator only, no hosted scheduler or implied production assurance.

## Checks

`cargo test --locked`, `cargo clippy --locked --all-targets -- -D warnings`, then `for t in tests/*.py; do python3 "$t" || exit 1; done` using exported FLOW above. Browser test: `python3 control/test.py` with Playwright. Transport fixtures are synthetic; validate actual model and provider behaviour independently before use.
