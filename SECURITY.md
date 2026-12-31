# Security boundaries

Core 0.2.0 targets reviewed workloads in a single trust domain. [Deployment and recovery](docs/production.md). Never expose the dashboard or legacy API publicly. Use dedicated runners, private networks, unique credentials and [mutual TLS](engine/TLS.md). Docker and containerd sockets are privileged. [Report a vulnerability privately](https://github.com/Magda-la/flashpoint/security/advisories/new) or contact the [maintainer](https://github.com/GitDakky) privately if that route is unavailable. Never post secrets or sensitive details in issues.

## Optional Flow preview

Use only trusted plans, modules and operator profiles. Start with the [offline demo](docs/flow.md). Keep run directories private. The browser viewer does not verify receipts. Hash checks do not authenticate the producer or establish that a cited source supports a decision. The bare CLI does not enforce GPU capacity or exactly-once remote execution. Preserve interrupted submissions and reconcile them with the provider before retrying. Do not attach live records, endpoint maps, secrets or private ledgers to public reports.
