# Case Study 03 — Which signature commitments need follow-up?

**Same accuracy, different operational risk.** With all evidence, prioritising an outstanding signal missed 50 open commitments but raised 200 false alarms. Prioritising a signature missed 200 and raised 50 false alarms. Both got 650 of 1,000 right. Register-only agreement made no wrong decisions but left half the queue unresolved. These are deterministic policy results, not estimates of model performance.

## Reproduce offline

From `flow/study03`, with Python 3.9+ and `../target/release/flashpoint-flow` already built (`cargo build --release --locked` in `flow` if needed):

```sh
python3 -B -m unittest -v
python3 study.py
# Substitute the directory printed by study.py:
D=runs/offline-REPLACE
../target/release/flashpoint-flow verify "$D/ledger" >/dev/null
cmp results.json "$D/results.json"  # same binary; otherwise compare policies only
```

Every invocation creates a fresh private directory under `runs/` (ignored). The script runs Flow, compares its output byte-for-byte with a separate `verify`, checks manifest and binary digests, item membership, evidence scope and dependencies, then scores receipts. `results.json` here is the saved full offline summary. The reference test separately derives expected counts from raw texts. Run IDs and timings are intentionally excluded. The generator and label digest cover the full cohort even for subsets; the manifest digest identifies the selected inputs.

## Design

1,000 synthetic forms, each due by end of 31 March 2030. **Positive = follow up** (no signature by cutoff); negative = signed by cutoff. The generator assigns latent signature events before rendering evidence and shuffles deterministically by SHA-256. Each of ten equal groups has 50 positives and 50 negatives: two consistent register/memo groups, two with reversed memos, register alone, register containing both current and historical or negated language, paraphrased register, accurate memo alone, reversed memo alone, neither. The latter two memo-only groups are indistinguishable from the texts alone. No real records, label fields, scenario indices or derived risk scores enter the plan. Item values are constant. Evidence is deliberately imperfect; this is a controlled stress test, not a population sample.

Flow processes identical IDs with all available evidence (`baseline`), no memo (`primary`) and no register (`memo`). No backfill. Two literal Flow matchers look for `awaiting` (first, open) and `signed` (second, closed); a miss abstains. They do not understand negation or source hierarchy. `agreement` requires unanimity among non-abstainers, so a single vote can win. `both` requires two matching votes and is a negative control: these one-sided detectors cannot agree on a substantive decision. `prefer_first` and `prefer_second` use 2:1 weights favouring the named detector. No model or external API is used offline.

## Verified offline results

18,000 per-item receipts (six stages × three evidence views × 1,000). Accuracy = correct / all; decided accuracy = correct / (TP + TN + FP + FN). FP means unnecessary follow-up, FN means missed follow-up among decisions. Abstentions and disagreements are unresolved, not FP/FN; neither earns accuracy credit. Invalid answers and held descendants are separate unresolved counts (both zero offline). No price applies offline.

| View/policy | Correct | Accuracy | Decided accuracy | FP | FN | Abstain | Disagree |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline/agreement | 500 | 50% | 83.3% | 50 | 50 | 100 | 300 |
| baseline/both | 0 | 0% | — | 0 | 0 | 100 | 900 |
| baseline/prefer_first | 650 | 65% | 72.2% | 200 | 50 | 100 | 0 |
| baseline/prefer_second | 650 | 65% | 72.2% | 50 | 200 | 100 | 0 |
| memo/agreement | 500 | 50% | 62.5% | 150 | 150 | 200 | 0 |
| memo/both | 0 | 0% | — | 0 | 0 | 200 | 800 |
| memo/prefer_first | 500 | 50% | 62.5% | 150 | 150 | 200 | 0 |
| memo/prefer_second | 500 | 50% | 62.5% | 150 | 150 | 200 | 0 |
| primary/agreement | 500 | 50% | 100.0% | 0 | 0 | 400 | 100 |
| primary/both | 0 | 0% | — | 0 | 0 | 400 | 600 |
| primary/prefer_first | 550 | 55% | 91.7% | 50 | 0 | 400 | 0 |
| primary/prefer_second | 550 | 55% | 91.7% | 0 | 50 | 400 | 0 |

## Optional inference — operator only

Use [Flow profiles](../INFERENCE.md) as in [review.json](../examples/review.json). Configure `FP_FLOW_INFER_first` for single or additionally `FP_FLOW_INFER_second` with a distinct pinned model for dual. Supply credentials separately. These commands use the same deterministic prefix; small subsets test the plumbing, not prevalence.

```sh
python3 study.py --live dual --limit 4 --plan-only  # inspect plan.json; zero calls
# Only after authorisation and provider-side spend limits:
python3 study.py --live single --limit 2            # at most 2 calls
python3 study.py --live dual --limit 4              # at most 8 calls
```

Live defaults to four items and baseline only. `--variants` triples the ceiling; reserve limit × views calls per profile and the corresponding worst-case token budget. Empty packets abstain without inference. Both reviewers see the same packet, not each other's answers. Each can return either decision, so live quorum can succeed. The report scores individual reviewers and, for dual, all four consensus policies. A quote match does not prove correctness. A failed wave produces no new score; preserve its ledger and reconcile uncertain submissions before retrying.

With both integer USD-per-million rates configured for every called profile, `usd_per_correct` divides total estimated usage cost for the policy's reviewers (including invalid or abstaining calls) by correct decisions. Unknown price, no calls or no correct decisions give null. Shared reviewer costs recur across alternative policies; do not sum those rows. This is not a bill or a measure of labour cost. No live results are included.
