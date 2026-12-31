# Fleet and decision tools

Build the release binary first. Use trusted plans, operator policies and private fresh output directories. Python 3.9+, Unix, OpenSSH for remote inference. Keep all hosts on the same approved data boundary. Each admitted host can receive any item; use separate fleets where authorisations differ. No public listener, remote file installation or provider API credentials required. All tools here operate on read-only inference tasks.

```sh
python3 fleet.py hosts.json single-review.json new-run
python3 escalate.py single-review.json left-run right-run third-hosts.json fresh-review --cap 100
python3 risk.py labelled.json
```

Supply a single inference stage with inline evidence, no variants or dependencies. For escalation use two independent Rust run directories made from the **same** plan in canonical Python `json.dumps(plan, sort_keys=True)` bytes (for example `study03/full.py`). Keep the same executable and change only the profile configuration. The dispatcher assigns a dedicated worker profile, only referenced objects, and fresh receipt directories per batch. It never forwards prior answers. Set `FLOW` to the absolute executable path if necessary. Keep `max_calls`, token and per-minute budgets sufficient for a host to accept all potentially assigned items; the batch coordinator conservatively treats the entire assignment as a single rate window. No transparent retry of uncertain calls. Check `complete.json` and every verified batch before consuming results. If interrupted, preserve completed batches, isolate submitted but unsealed work and manually reconcile it with the original provider.

## Operator host map

```json
{"gpuA":{"ssh":"worker.example.org","device":"GPU-REPLACE","gpu":0,"unified":false,"port":43181,"remote_port":11434,"min_ram_mib":6000,"reserve_mib":4096,"load_mib":8000,"max_util":80,"weight":1,"concurrency":1,"batch_size":32,"config":{"provider":"ollama","model":"example:revision","indexed":true,"max_calls":1000,"token_budget":5000000,"rpm":1000}}}
```

Set `device` to the measured NVIDIA UUID and configure the operator's remote Ollama process for that GPU. Preinstall the authorised model. Use `unified:true` only with shared memory. Each SSH host uses a unique forwarded loopback port and trusted existing host key. For a local Apple device omit ssh and remote_port; set `sensor` to `["python3","apple_sensor.py"]`, `device` to `apple-local`, `unified` true and `port` to the local endpoint. The sensor argv is executable configuration. Budgets include context, weights, concurrency and headroom. Weight represents relative throughput. Use an approved higher-capability model for escalation; a distinct name does not establish skill or independent training.

The scheduler takes a nonblocking whole-device file lock under the serving account on each admitted host before sampling capacity. All participating coordinators must use the same account and device ID. This is mutual exclusion among participating jobs, **not** hardware memory partitioning. Other software may still consume memory. GPU health is checked at admission; already submitted items never move mid-wave. Each host's weight is scaled by idle capacity; a weighted least-load allocation is frozen before execution. A disconnected SSH lease stops that worker. The upstream service may continue the last request. No cross-host automatic replay. Unavailable hosts are skipped before assignment; if none qualify the run fails.

## Policy loss

```json
{"truth":{"a":true,"b":false},"policies":{"review":{"a":null,"b":null},"chase":{"a":true,"b":true}},"penalties":{"fp":1,"fn":10,"review":2}}
```

Use booleans for decisions (`true` = action required), null for unresolved. Minimise the sum of counts multiplied by integer penalties on calibration data only. Equal losses prefer fewer unresolved cases, then the lexical policy name. Choose costs with the operator, do not fit them to the test set. Review costs are not proof of a human decision. Escalation preserves agreements, skips missing evidence and uses manifest order within the cap. Only a third vote matching a prior valid decision resolves a case; others stay null. The supplied scripts make no business-system changes.
