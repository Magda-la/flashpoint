# Evidence and consensus

## `validate(answer, evidence)`

Pass only evidence authorised for this answer, keyed by exact ID. For example, with `a` mapped to `Gate closed`, this answer returns `["a"]`:

```json
{"decision":"closed","citations":[{"id":"a","quote":"closed"}]}
```

`decision` must be a non-blank string. Only `"abstain"` permits an omitted or empty citations array. If present, the array is always checked. Each citation needs non-blank string fields `id` and `quote`. The quote must occur as a contiguous substring in that ID's text, with no trimming, case folding or Unicode normalisation. One invalid citation rejects the entire answer. IDs retain array order and repetitions. Extra fields are ignored.

This checks provenance, not whether the quote supports the decision. Callers supply the evidence allow-list and enforce any domain-specific decision vocabulary.

## `consensus(policy, votes, quorum)`

Each vote is `(reviewer ID, decision, u32 weight)`. Supply trusted identities and weights. IDs and decisions are case-sensitive and must not be blank. Duplicate IDs are errors, even for abstentions. Reserve `abstain` for explicit abstention and `disagree` for the no-winner result.

Exclude abstentions before tallying. An empty input returns `disagree`; a non-empty input consisting entirely of abstentions returns `abstain`. A tie for first or failure to reach the threshold returns `disagree`.

| Policy | Winning condition |
| --- | --- |
| `unanimous` | Every non-abstaining reviewer chose the same decision. |
| `majority` | More than half the non-abstaining reviewers chose it. |
| `weighted` | More than half the non-abstaining weight supports it. Zero total weight gives `disagree`. |
| `quorum` | A unique leader has at least `quorum` supporting reviewers. A majority is not required. |

Only `weighted` uses weights. Only `quorum` uses the quorum argument, which must then be positive. Unknown policies are errors. For example, with votes A, A, B, C, `majority` returns `disagree` while `quorum` with threshold 2 returns A.
