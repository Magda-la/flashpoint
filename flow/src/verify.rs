use anyhow::{Context, Result, ensure};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

fn nonblank(value: &Value) -> Option<&str> {
    value.as_str().filter(|s| !s.trim().is_empty())
}

/// Check every citation against caller-authorised text, returning IDs in input order.
pub fn validate(answer: &Value, evidence: &BTreeMap<String, String>) -> Result<Vec<String>> {
    let decision = nonblank(&answer["decision"]).context("expected a non-blank decision string")?;
    let citations = match answer.get("citations") {
        None if decision == "abstain" => return Ok(Vec::new()),
        Some(Value::Array(items)) => items,
        _ => anyhow::bail!("expected a citations array"),
    };
    ensure!(
        decision == "abstain" || !citations.is_empty(),
        "decision requires citations"
    );
    let mut ids = Vec::with_capacity(citations.len());
    for (index, item) in citations.iter().enumerate() {
        let id = nonblank(&item["id"]).with_context(|| format!("citation {index}: invalid id"))?;
        let quote =
            nonblank(&item["quote"]).with_context(|| format!("citation {index}: invalid quote"))?;
        let source = evidence
            .get(id)
            .with_context(|| format!("citation {index}: unauthorised id"))?;
        ensure!(
            source.contains(quote),
            "citation {index}: quote not found in cited evidence"
        );
        ids.push(id.to_owned());
    }
    Ok(ids)
}

/// Aggregate (reviewer ID, decision, weight) votes. See VERIFY.md for policy rules.
pub fn consensus(policy: &str, votes: &[(String, String, u32)], quorum: usize) -> Result<String> {
    ensure!(
        matches!(policy, "unanimous" | "majority" | "weighted" | "quorum"),
        "unknown consensus policy"
    );
    ensure!(policy != "quorum" || quorum > 0, "quorum must be positive");
    let mut reviewers = BTreeSet::new();
    let mut scores = BTreeMap::<&str, u128>::new();
    let mut total = 0;
    for (id, decision, weight) in votes {
        ensure!(!id.trim().is_empty(), "blank reviewer ID");
        ensure!(reviewers.insert(id), "duplicate reviewer ID");
        ensure!(!decision.trim().is_empty(), "blank decision");
        if decision == "abstain" {
            continue;
        }
        let score = if policy == "weighted" {
            u128::from(*weight)
        } else {
            1
        };
        *scores.entry(decision).or_default() += score;
        total += score;
    }
    if scores.is_empty() && !votes.is_empty() {
        return Ok("abstain".into());
    }
    let threshold = match policy {
        "unanimous" => total,
        "quorum" => quorum as u128,
        _ => total / 2 + 1,
    };
    let Some((&leader, &best)) = scores.iter().max_by_key(|(_, score)| **score) else {
        return Ok("disagree".into());
    };
    if best < threshold || scores.values().filter(|&&score| score == best).count() > 1 {
        return Ok("disagree".into());
    }
    Ok(leader.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn evidence() -> BTreeMap<String, String> {
        BTreeMap::from([
            ("a".into(), "Gate closed".into()),
            ("b".into(), "Café open".into()),
        ])
    }

    #[test]
    fn exact_substrings_preserve_citation_order_and_repeats() {
        let answer = json!({"decision":"open", "citations":[
            {"id":"b","quote":"Café"}, {"id":"a","quote":"closed"}, {"id":"b","quote":"open"}
        ]});
        assert_eq!(validate(&answer, &evidence()).unwrap(), ["b", "a", "b"]);
    }

    #[test]
    fn rejects_missing_or_invalid_fields() {
        for bad in [
            json!({}),
            json!({"decision":"open"}),
            json!({"decision":"open","citations":[]}),
            json!({"decision":"open","citations":{}}),
        ] {
            assert!(validate(&bad, &evidence()).is_err());
        }
        for bad in [json!(false), json!(" "), json!(null)] {
            assert!(
                validate(
                    &json!({"decision":bad,"citations":[{"id":"a","quote":"Gate"}]}),
                    &evidence()
                )
                .is_err()
            );
        }
    }

    #[test]
    fn one_bad_citation_invalidates_the_answer() {
        for bad in [
            json!({"id":"x","quote":"Gate"}),
            json!({"id":"b","quote":"Gate"}),
            json!({"id":"a","quote":"gate"}),
            json!({"id":"a","quote":""}),
            json!({"id":"a","quote":" "}),
            json!({"id":"a"}),
            json!(null),
        ] {
            let answer = json!({"decision":"open","citations":[{"id":"a","quote":"Gate"},bad]});
            assert!(validate(&answer, &evidence()).is_err());
        }
    }

    #[test]
    fn abstention_needs_no_citations_but_cannot_forge_them() {
        for answer in [
            json!({"decision":"abstain"}),
            json!({"decision":"abstain","citations":[]}),
        ] {
            assert!(validate(&answer, &evidence()).unwrap().is_empty());
        }
        assert!(
            validate(
                &json!({"decision":"abstain","citations":[{"id":"a","quote":"open"}]}),
                &evidence()
            )
            .is_err()
        );
    }

    fn vote(id: &str, decision: &str, weight: u32) -> (String, String, u32) {
        (id.into(), decision.into(), weight)
    }

    #[test]
    fn policies_distinguish_headcount_from_weight() {
        let votes = [vote("a", "yes", 1), vote("b", "yes", 1), vote("c", "no", 4)];
        assert_eq!(consensus("unanimous", &votes, 0).unwrap(), "disagree");
        assert_eq!(consensus("unanimous", &votes[..2], 0).unwrap(), "yes");
        assert_eq!(consensus("majority", &votes, 0).unwrap(), "yes");
        assert_eq!(consensus("weighted", &votes, 0).unwrap(), "no");
        assert_eq!(consensus("quorum", &votes, 2).unwrap(), "yes");
        assert_eq!(consensus("quorum", &votes, 3).unwrap(), "disagree");
    }

    #[test]
    fn plurality_is_not_a_majority_and_ties_never_win() {
        let votes = [
            vote("a", "x", 1),
            vote("b", "y", 1),
            vote("c", "x", 1),
            vote("d", "z", 1),
        ];
        for policy in ["majority", "weighted"] {
            assert_eq!(consensus(policy, &votes, 1).unwrap(), "disagree");
        }
        assert_eq!(consensus("quorum", &votes, 2).unwrap(), "x");
        assert_eq!(consensus("quorum", &votes[..2], 1).unwrap(), "disagree");
    }

    #[test]
    fn abstention_is_not_a_vote_or_a_missing_response() {
        let votes = [vote("a", "abstain", 10), vote("b", "yes", 1)];
        for policy in ["majority", "weighted", "unanimous", "quorum"] {
            assert_eq!(consensus(policy, &[], 1).unwrap(), "disagree");
            assert_eq!(consensus(policy, &votes[..1], 1).unwrap(), "abstain");
            assert_eq!(consensus(policy, &votes, 1).unwrap(), "yes");
        }
        assert_eq!(consensus("quorum", &votes, 2).unwrap(), "disagree");
    }

    #[test]
    fn weights_do_not_wrap_or_manufacture_support() {
        let votes = [
            vote("a", "x", u32::MAX),
            vote("b", "y", u32::MAX),
            vote("c", "x", 1),
        ];
        assert_eq!(consensus("weighted", &votes, 0).unwrap(), "x");
        assert_eq!(consensus("weighted", &votes[..2], 0).unwrap(), "disagree");
        assert_eq!(
            consensus("weighted", &[vote("a", "x", 0)], 0).unwrap(),
            "disagree"
        );
    }

    #[test]
    fn rejects_invalid_policies_and_ballots() {
        assert!(consensus("unknown", &[], 1).is_err());
        assert!(consensus("quorum", &[], 0).is_err());
        for bad in [vote("a", "abstain", 0), vote(" ", "x", 1), vote("b", "", 1)] {
            assert!(consensus("majority", &[vote("a", "x", 1), bad], 1).is_err());
        }
    }
}
