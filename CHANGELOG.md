# Flashpoint changelog

## Unreleased

- [Issue forms and triage rules](docs/issue-flow.md) separate bugs, performance, Flow decisions, proposals and documentation, with a verification checklist for pull requests.
- Try [Flow 0.3.0-alpha.3](docs/flow.md) from source on `main`. Compare decisions under different evidence policies and verify saved records without calling a model again. Flow is optional and is not included in the Core v0.2.0 packages.
- [Research notes](docs/research.md) distinguish cold preparation, warm dispatch and verified output, and compare the costs of conflicting decisions. No change to Core runtime defaults.

## Flashpoint Core 0.2.0

[Operator guide](docs/production.md) · [API and runtime guides](engine/README.md) · [Measurements](engine/lab/IGNITION.md)

- Portable Linux x86_64 and aarch64 binaries, SHA-256 manifests, dependency inventory, licence notices, CLI help and a disposable receipt test. No model credentials needed.
- Gate Docker readiness on an initial subset and refill in the background. Split create/start and adaptive concurrency remain **off** by default. The combined opt-in profile was slower at 2,000 containers. Keep the default path unless measured locally.
- Preview distributed capacity plans with `ignite`. Provision only with explicit `--apply`. Prepared WASM stores are single-use. Firecracker prefetch and native containerd views require explicit configuration.
- Benchmark results now publish atomically after guest success. A partial result is not a successful run.

**Upgrade:** preserve runner IDs and private ledgers, drain and back up before switching versions. No automatic replay or migration from the legacy Python service. Keep specialist runtimes isolated and test each separately. The supported package profile uses reviewed WASM modules on dedicated hosts, not arbitrary tenant code.
