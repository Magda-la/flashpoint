# Case Study 03 | Local inference smoke test

Separate from the 1,000-case [offline policy comparison](README.md). Synthetic inputs only. A preliminary ten-item run produced one correct decision, six disagreements and three abstentions. The original prompt asked for exact quotations even with indexed responses. After aligning the instructions with the configured wire format, we expanded the same prefix to 20 items. This is a development check, not a holdout or evidence of improvement.

The Apple Silicon operator scheduler selected Gemma 3 1B and Qwen 3 0.6B, each running locally via Ollama. Four simple calibration items per model produced 4/4 and 2/4 respectively, too few to infer general quality. `study.py --live dual --limit 20 --plan-only` generated the unlabelled manifest. The `dual.policy` produced by `calibrate.py` was used with `schedule.py run` and the verified receipts scored with `study.analyse` against the separate labels. Inputs with no evidence abstained without calling a model.

- 30 inference calls, 6,278 tokens, 120 verified records, 7.765 seconds in Flow.
- Strict two-vote agreement: five correct follow-ups, ten disagreements and five abstentions. No decisions to clear an item. 25% coverage. Unresolved cases require review.
- No paid API charges; local hardware, staff and power are not priced. Do not interpret this as zero economic cost per correct decision.
- Source indexes prove scope, not semantic correctness. This run does not establish production accuracy or throughput for larger models.
