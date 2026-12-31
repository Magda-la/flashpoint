# From a report to a verified fix

**One issue, one observable outcome.** [Search open and closed reports](https://github.com/Magda-la/flashpoint/issues?q=is%3Aissue) first. If the same problem is open, add the smallest new piece of evidence there. Link related but independently testable changes rather than building a catch-all issue.

**Security reports are private.** If the report suggests a vulnerability, an isolation failure or unintended access, [report it privately](https://github.com/Magda-la/flashpoint/security/advisories/new). Do not file a public reproduction. Follow the [security guidance](../SECURITY.md). For public reports use synthetic inputs. Leave out credentials, personal data, private hostnames, logs, runs, ledgers and provider configurations.

## Choose a form

| I want to… | Start here | What makes it actionable |
|---|---|---|
| Fix unexpected behaviour | [Bug](https://github.com/Magda-la/flashpoint/issues/new?template=01-bug.yml) | Version, environment, smallest safe reproduction, expected result and actual impact. |
| Compare speed, cost or capacity | [Benchmark](https://github.com/Magda-la/flashpoint/issues/new?template=02-benchmark.yml) | Baseline, resources, timing boundary, units, verified results, failures and cleanup. |
| Understand a decision or replay | [Flow](https://github.com/Magda-la/flashpoint/issues/new?template=03-flow.yml) | Synthetic source, authority, cut-off, rule, record ID and first unexpected status. |
| Change the product | [Proposal](https://github.com/Magda-la/flashpoint/issues/new?template=04-proposal.yml) | Workload, constraints, smallest change, acceptance check and a case that must fail safely. |
| Correct instructions or research | [Documentation](https://github.com/Magda-la/flashpoint/issues/new?template=05-docs.yml) | Public page, section, disputed step or claim, and a way to check the correction. |

A failed launch is a bug. A slower but otherwise correct launch is a benchmark. Use Flow for decisions, citations and replay even when the cause is not yet clear. For setup, try [Core installation](install-core.md) or the [offline Flow example](flow.md) first. The forms guide the browser; reports from other clients follow the same rules.

## Triage and ownership

The maintainer checks the [triage queue](https://github.com/Magda-la/flashpoint/issues?q=is%3Aissue%20is%3Aopen%20label%3Aneeds-triage) and [all open issues](https://github.com/Magda-la/flashpoint/issues?q=is%3Aissue%20is%3Aopen), including unlabelled reports. Keep a subject label (`bug`, `benchmark`, `flow`, `enhancement` or `documentation`) and **one current status**. Replace the previous status when work moves. Use additional subject labels if necessary. GitHub applies the initial form labels; maintainers manage subsequent transitions. There is no automatic assignment or stale closure.

| Status | Owner and next action | Move on when… |
|---|---|---|
| `needs-triage` | Maintainer checks privacy, duplicates, impact and scope. | A concrete check is agreed (`ready`), a detail is missing (`needs-info`), or the disposition can be explained. |
| `needs-info` | Maintainer asks one precise question. Reporter supplies a safe example or clarifies the expected outcome. | The answer returns to `needs-triage`. Silence is not proof of a fix. |
| `ready` | Maintainer records the acceptance check, including an important failure case. | A contributor agrees to own the work and is assigned. |
| `in-progress` | Assignee links the change, records the failing case and tests the fix. | A candidate revision, test result and reproduction steps are available for `needs-verification`. |
| `blocked` | Assignee or maintainer records the dependency, who can resolve it and what must happen. | The dependency clears. Return to the previous status and record why. |
| `needs-verification` | Maintainer or named verifier repeats the original check in the relevant environment. | Pass: record evidence and close when the change lands. Fail: return to `in-progress` with the result. No suitable host: mark `blocked`. |

Prioritise possible data loss, duplicate effects or incorrect receipts before blocked workloads, then regressions with workarounds and improvements. Record the impact and reason, not just a priority. Anyone can flag a blocker. An issue, assignment or label is not permission to use live data, spend money, deploy or change access.

## What counts as verification?

- **Core:** show what was persisted and what a fresh lookup returned. On an uncertain submission, reconcile the original runner and mission ID before any retry. Never submit the same work under a fresh ID just to clear an error. Check that owned resources were retired. See [recovery](production.md).
- **Performance:** distinguish cold launch, full pool readiness, warm dispatch, first verified result, batch completion and cleanup. Count unique jobs, verified container IDs and model calls separately. Keep failures in the denominator. A faster dispatch is not a faster result. See [measurements](research.md).
- **Flow:** separate the integrity of a saved record from the correctness of a decision. Check the evidence and rule independently. Report false alarms, missed cases and held cases separately. A valid citation alone is not proof of support. See [verification](../flow/VERIFY.md).
- **Documentation or proposal:** run the affected example from the stated revision or confirm the cited result. For a feature, check the agreed outcome and the negative case, not just that the option exists.

### Worked example: a memo contradicts the register

In the [synthetic demo](../flow/examples/demo.json) the memo says **passed**, while the register says **pending**. The [walkthrough](flow.md#run-reopen-and-explain) gives the exact commands. `baseline/review/a` should report `disagree`; excluding summaries should give `pending` at `primary/review/a`. The difference is intentional. If the second result instead follows the excluded memo, report that specific record, the variant and the expected rule. Verify the fix by checking both records, not by forcing them to agree. Keep the original run unchanged.

## Link, close or reopen

Use the [pull request checklist](../.github/pull_request_template.md). Use `Refs #123` when deployment, a hardware check or any other acceptance step will remain after merge. Reserve `Closes #123` for work fully verified before merging to the default branch. Do not use a closing keyword for a partial fix.

For a completed issue, remove the status label and record the revision, how it was checked, expected versus observed result and any limits. Link the PR and distinguish **merged** from **released** or **deployed**. A green Core run is not a Flow test. A verification note can be as short as:

> Revision and environment: …
>
> Reproduction and negative check: …
>
> Expected / observed, cleanup and limits: …

For a duplicate, link the canonical issue and mark `duplicate`. For an out-of-scope proposal, explain the decision and mark `wontfix`. Close both as **not planned**, not fixed. If the same acceptance check fails again, reopen with new evidence or link a regression report to the original. For a different failure, open a separate linked issue.
