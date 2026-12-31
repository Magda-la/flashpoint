# Inference profiles

Inference is off until the operator supplies a profile. A workflow chooses a name and supplies a prompt, never a URL, credential, model or limit. Expose only profiles authorised for **all** workflows in this process. Treat the endpoint as trusted to receive the entire prompt. Keep secrets out of manifests, prompts, model names and URLs.

Set `FP_FLOW_INFER_<name>` to one JSON object. Names are case-sensitive on Unix, 1–64 ASCII letters, digits, `_` or `-`. Examples (configuration only):

```sh
export FP_FLOW_INFER_local='{"provider":"ollama","endpoint":"http://127.0.0.1:11434/api/chat","model":"llama3.2","max_calls":10,"token_budget":20000}'
export FP_FLOW_INFER_gateway='{"provider":"openai","endpoint":"https://gateway.example.invalid/v1/chat/completions","model":"approved-model","bearer":true,"max_calls":4,"token_budget":10000,"concurrency":1,"rpm":4,"timeout_ms":15000}'
```

Replace the example gateway with an approved full POST URL. When `bearer` is true, inject `FP_FLOW_KEY_<name>` separately from a secret manager. Otherwise no authorisation header is sent. No provider environment fallback, proxies, redirects or retries. Ollama requires literal loopback (`127.0.0.1` or `[::1]`); OpenAI-compatible routes require HTTPS except on those same loopback addresses. URL credentials, query strings and fragments are rejected. Require a compatible non-streaming chat endpoint supporting JSON Schema (`format` or strict `response_format.json_schema`) and `num_predict` or `max_tokens` respectively.

## Limits

`provider`, `endpoint`, `model`, `max_calls` (1–1,000,000) and `token_budget` (positive integer covering at least one reservation) are required. Unknown keys fail closed.

| Optional setting | Default | Range |
|---|---:|---:|
| `bearer` | false | boolean |
| `max_input_tokens` | 4096 | 1–131072 |
| `max_output_tokens` | 512 | 1–16384 |
| `timeout_ms` | 30000 | 100–300000 |
| `concurrency` | 2 | 1–128 |
| `rpm` | 30 | 1–60000 |

Admission is atomic per profile per process. Excess concurrent calls and starts in a rolling minute fail immediately rather than queue. Each admitted attempt consumes a call and reserves both token maxima. A valid result releases only the unused tokens; failures retain the reservation. Input UTF-8 bytes may not exceed `max_input_tokens`; this preflight guard is **not** a tokenizer. Chat templates and schema overhead can increase billed usage. Reported overages fail validation but cannot undo charges. Restarting resets counters; separate workers have separate budgets. Use provider-side spending limits for durable or shared enforcement. The connect timeout is at most five seconds, the request timeout includes the body, and responses are capped at 256 KiB. A timeout does not guarantee upstream cancellation.

## Contract

`infer(profile, prompt)` blocks. Run it on a blocking worker, not an async executor thread. The model must return only `{"decision":"yes","citations":[{"id":"a","quote":"blue"}]}` (illustrative values). Empty citation arrays are allowed. The adapter checks shape and non-blank fields, not factual accuracy or provenance. Validate identifiers, quotes and permitted decisions against your own inputs before acting. It adds the provider-reported `model` and integer `tokens` (prompt plus completion); missing usage, inconsistent totals, refusals and truncated outputs fail. No monetary price is inferred.

`identity(profile)` hashes the normalised non-secret settings, schema and adapter revision with SHA-256, without contacting the provider or reading credentials. Key rotation alone does not invalidate results. Pin model revisions where replay matters.

Run `cargo test infer::tests` in `flow/` to test the adapter. Tests use synthetic responses over ephemeral loopback sockets, not a model or paid service.
## Flow integration

Plan `max_calls` and each profile must cover worst-case items × stages × variants, including skips. The preflight reserves capacity even if conditional routing avoids actual spend. Per-stage inference concurrency defaults to one. A rate-limit refusal is not queued. Provider-reported model must exactly match the configured string. Pin revisions rather than relying on aliases. Optional integer `input_usd_per_million` and `output_usd_per_million` together enable a usage estimate, otherwise cost is null. No actual bill is inferred. A malformed envelope fails the wave; a structurally valid answer outside `choices` or with missing or fabricated evidence becomes invalid. The marker blocks automatic resubmission after uncertain errors.
