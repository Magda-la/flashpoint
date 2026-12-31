# Flashpoint research notes

**Choose what you want to measure before choosing the runtime.** A pool can dispatch a command in milliseconds and still take minutes to prepare. A workflow can return more correct answers and still cost more under the rule that matters to the operator.

[Run the offline example](flow.md) · [Magdala Labs research and supporting data](https://github.com/Magda-la/research) · [Core measurement logs](../engine/lab/LIVE.md)

## What starts in seconds?

These measurements came from different stages of the [12-vCPU preview test](../engine/lab/LIVE.md). None measures a language model reaching its first useful answer.

| What was measured | Observation | What it means |
|---|---:|---|
| Empty pools to 2,000 resident Docker containers | 541.615 s | Stable container IDs were checked twice. The image was cached. |
| Command dispatched to an already prepared container | 5.21 ms median, 20.07 ms p95 | Time to Docker's HTTP upgrade response, not job completion. |
| Echo wave using the prepared stock | 242.43 s | The wave included actual work. Each prepared container was consumed once. |
| 10,000 WASM squares | 5.99 s median | Three streamed waves. No per-job container or model launch. |

The [opt-in pipeline trial](../engine/lab/IGNITION.md) improved readiness at 64 containers (69.34 to 46.32 seconds) but was slower at 2,000 (541.615 to 777.979 seconds). Background load differed. Treat those comparisons as observations, not the isolated effect of a switch. Time to first result and time to replenish all stock both matter for repeated bursts.

## When does a second runner help?

In [ML-001](https://github.com/Magda-la/research/blob/78d28f53f3d45f17aa48f8fffdce8ca0b9c3adb7/experiments/ml-001/README.md), the same 4,096 inputs went through three paths on one Mac. Every path persisted results to SQLite. The timer included preparation, dispatch, reading each saved receipt and checking its answer. The two Flashpoint configurations shared a total of two application slots; the operating system did not enforce equivalent CPU quotas.

| Path | Warm median | Warm p95 |
|---|---:|---:|
| Python loop, no sandbox | 96 ms | 227 ms |
| One Flashpoint process with two slots | 678 ms | 1,418 ms |
| Two Flashpoint processes with one slot each | 535 ms | 812 ms |

Two runners beat one in 16 of the 20 paired rounds at this size. At one and 16 jobs, the second runner was usually slower. Neither configuration beat the loop on median at any of the four sizes. **For a trusted integer operation, the extra machinery is not worth it.** Use an execution boundary because you need it, then measure how to feed it efficiently. The older [two-host relay experiment](../engine/lab/LIVE.md) asks a different question: can idle capacity finish unsubmitted work sooner?

### How to optimise a real workload

1. **Separate the work.** Use local code for simple trusted transformations, reviewed WASM for small functions, and single-use prepared containers where a filesystem or toolchain is necessary. Keep the required isolation boundary even if a cheaper option wins a benchmark.
2. **Hide only the work you can afford to prepare.** Size warm stock for a measured burst, not the total queue. Track ready stock, first result, tail latency, memory pressure, replenishment and verified cleanup. Do not turn a warm-dispatch number into a cold-start promise.
3. **Give work a stable identity.** Persist the job ID, attempt and runner. Move only unsubmitted work. On an ambiguous response, read the original ledger before considering a retry.
4. **Budget inference separately.** GPU memory, provider limits and token cost can constrain useful concurrency long before you run out of sandboxes. Compare the cost of an accepted, checked decision, including review, not just calls per second.

## What does a wrong answer cost?

[Flow study 03](../flow/study03/README.md) asks which of 1,000 synthetic forms still require follow-up. A false alarm means chasing a signature already obtained. A miss means leaving an outstanding commitment unattended. A held case is neither a correct answer nor a silent negative.

| Rule | Correct | False alarms | Misses | Unresolved |
|---|---:|---:|---:|---:|
| Prioritise an outstanding signal | 650 | 200 | 50 | 100 |
| Prioritise a signed signal | 650 | 50 | 200 | 100 |
| Require agreement using the register alone | 500 | 0 | 0 | 500 |

These are **deterministic policy results**, reproduced from 18,000 stage records across three evidence views. They are not 18,000 independent cases. The last rule made no errors on the half it decided, but still left half for review. [Scored output](../flow/study03/results.json) · [Independent reference check](../flow/study03/test_results.py)

### Did another model help?

In a **separate recorded local inference run**, Qwen alone returned 767 correct answers. A policy that also consulted Gemma and sent 551 disagreements to Llama returned 775. The combined policy used 501,197 tokens instead of 193,800. It reduced misses from 117 to 108, added one false alarm and left the same 100 unresolved. These are recorded model metrics, not new calls made by the offline reproduction.

On the 800-case holdout the combined policy had lower loss with equal penalties (182 versus 190). Charging ten units per false alarm, one per miss and two per review reversed the comparison (398 versus 397). The repeated templates and calibration ties limit generalisation. The recorded study excluded an interrupted remote attempt. Neither a majority vote nor a verified citation grants authority to act.

[ML-002: reproduce the comparison](https://github.com/Magda-la/research/blob/78d28f53f3d45f17aa48f8fffdce8ca0b9c3adb7/experiments/ml-002/README.md) shows the trade on the held-out cases: escalation avoided nine misses but added one false alarm, with the same number of cases left for review. If a false alarm costs as much as nine misses, the two policies tie before compute costs.

[Method and model versions](../flow/study03/FULL.md) · [Recorded metrics](../flow/study03/live-metrics.json) · [How to repeat the offline study](flow.md#run-the-policy-experiment)

## Three useful pilots

| Pilot | Parallel unit | What would justify using it? |
|---|---|---|
| Contract follow-up | One obligation and its dated source records | Fewer missed deadlines at a fixed review budget, with no automatic outbound messages. |
| Software changes across repositories | One clean checkout, patch and test shard | More independently passing changes per hour, with human review before merge. |
| Forecast backtests | One parameter set and historical cut-off | Faster reproducible scoring without using information from the future. |

Start each pilot with synthetic inputs and a simple baseline. Record wrong answers, unresolved work, interrupted attempts and cleanup alongside speed. These uses are proposals, not deployment claims.
