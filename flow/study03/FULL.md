# Full live study: 1,000 synthetic signature decisions

[Scored metrics](live-metrics.json). Gemma 3 1B called all 900 evidenced cases open; Qwen 3 0.6B got 767 correct. Llama 3.2 3B reviewed 551 disagreements. The final policy returned 775 correct, 17 false alarms, 108 misses and 100 unresolved without evidence. It used 501,197 tokens versus Qwen's 193,800. The 800-case holdout favoured escalation on balanced loss (182 vs 190), but not precision loss (398 vs 397). This is not evidence of a general advantage. A separate interrupted remote attempt was excluded; all three scored models ran locally.

Run from `flow/` with the same Rust release binary throughout. Use only isolated authorised Ollama endpoints and trusted host maps. No access to any business system. No labels in the inference inputs. The previous 20-case development sample overlaps calibration, not the 800-case evaluation split. The templates repeat; this is a synthetic stress test, not independent field validation.

```sh
cargo build --release --locked
python3 study03/full.py baseline gemma.json qwen.json
python3 study03/finish.py baseline third.json resolution
python3 study03/audit_full.py baseline resolution third.json
```

The first two policies follow [SCHEDULING.md](../SCHEDULING.md). Each must route `first` to a pool entry named `first` to preserve the manifest digest. Use different local model names and indexed responses, concurrency two, 2,048 input and 96 output tokens, at least 1,000 calls and 2,144,000 tokens per policy. The third file is a [fleet host map](../FLEET.md) with a different, approved model. Use an unused private directory for each output. Do not replay a failed wave automatically. The audit reads existing receipts only.

A positive is an outstanding signature. First and second review the same items blind. Where both agree their decision stands. Only unresolved cases with evidence go to the third model, without the prior decisions. No-evidence cases stay unresolved. The first 200 IDs in the deterministic shuffle select the least costly rule for each penalty table; the remaining 800 score that choice. Compare the selected rule against both single-model baselines. Loss units are examples, not money. API prices exclude hardware, energy and review time. Calls and tokens describe the scored runs only, excluding probes and any interrupted attempts.
