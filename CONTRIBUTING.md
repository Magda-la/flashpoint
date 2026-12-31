# Contributing

[Choose an issue form](https://github.com/Magda-la/flashpoint/issues/new/choose) or read the [triage and verification rules](docs/issue-flow.md). For a change in behaviour, agree the acceptance check before starting. Link the report in the [pull request template](.github/pull_request_template.md). Keep the issue open if verification needs a different machine or a later deployment.

## Core

Try the [example](README.md#run-locally). Welcome: portable modules, test cases and reproducible benchmarks. Use synthetic data. From `engine/` run `cargo fmt --check`, `cargo clippy --locked --all-features --all-targets -- -D warnings` and `cargo test --locked`. Include tests, platform, ignored cases and separate measurements for startup, work and cleanup in your pull request. Use isolated labs only.

## Optional Flow preview

Keep Core independent. From `flow/`, follow the [build and verification example](docs/flow.md) and the [Flow checks](flow/README.md#checks). The Core workflow is not evidence of a Flow pass. For evidence experiments include the input and label digests, exclusions, split, false alarms, misses, unresolved cases and cost assumptions. Distinguish deterministic fixtures from model calls. Never contribute private runs or provider configurations.
