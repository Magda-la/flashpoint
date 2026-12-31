use crate::{store::digest, wasm::Sandbox};
use anyhow::{Result, bail, ensure};
use serde::Deserialize;
use std::{
    collections::{BTreeMap as Map, BTreeSet as Set},
    fs,
    path::{Component, Path},
};
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    version: u8,
    #[serde(default)]
    pub objects: Map<String, Object>,
    pub items: Vec<Item>,
    pub stages: Vec<Stage>,
    #[serde(default)]
    pub variants: Map<String, Vec<String>>,
    #[serde(default)]
    pub deadline_ms: u64,
    #[serde(default)]
    pub max_calls: usize,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Object {
    pub class: String,
    #[serde(default)]
    pub text: String,
    pub sha256: Option<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub id: String,
    #[serde(default)]
    pub value: i64,
    #[serde(default)]
    pub evidence: Vec<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Stage {
    pub id: String,
    pub kind: String,
    #[serde(default)]
    pub depends: Vec<String>,
    pub when: Option<String>,
    pub module: Option<String>,
    pub needle: Option<String>,
    pub prompt: Option<String>,
    #[serde(default)]
    pub choices: Vec<String>,
    pub profile: Option<String>,
    pub policy: Option<String>,
    pub quorum: Option<usize>,
    #[serde(default)]
    pub weights: Map<String, u32>,
    #[serde(default)]
    pub coalesce: bool,
    #[serde(default)]
    pub independent: bool,
    pub concurrency: Option<usize>,
    pub fail_fast: Option<bool>,
}
fn key(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 80
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
}
pub struct Frozen {
    pub plan: Plan,
    pub modules: Map<String, Sandbox>,
    pub fingerprint: String,
    pub inputs: Map<String, String>,
}
impl Frozen {
    pub fn load(path: &str) -> Result<Self> {
        let raw = fs::read(path)?;
        ensure!(raw.len() <= 64 << 20);
        let mut p: Plan = serde_json::from_slice(&raw)?;
        ensure!(p.version == 1 && !p.stages.is_empty() && !p.items.is_empty());
        ensure!(p.variants.insert("baseline".into(), vec![]).is_none());
        ensure!(
            p.variants.keys().all(|v| key(v))
                && p.items
                    .len()
                    .saturating_mul(p.variants.len())
                    .saturating_mul(p.stages.len())
                    <= 1_000_000
        );
        let mut names = Set::new();
        let mut inputs = Map::new();
        let classes: Set<_> = p.objects.values().map(|o| o.class.clone()).collect();
        for excluded in p.variants.values() {
            ensure!(
                excluded.iter().all(|c| classes.contains(c)),
                "unknown exclusion"
            );
        }
        let mut total = 0usize;
        for (id, o) in &mut p.objects {
            if let Some(h) = &o.sha256 {
                ensure!(
                    o.text.is_empty() && h.len() == 64 && h.bytes().all(|b| b.is_ascii_hexdigit())
                );
                let dir = Path::new(path).parent().unwrap().join("objects");
                let file = dir.join(h);
                ensure!(
                    !dir.is_symlink()
                        && !file.is_symlink()
                        && file.is_file()
                        && file.metadata()?.len() <= 1 << 20
                );
                o.text = fs::read_to_string(file)?;
                ensure!(digest(o.text.as_bytes()) == *h, "object drift");
            }
            total += o.text.len();
            ensure!(total <= 64 << 20 && !o.text.trim().is_empty());
            ensure!(key(id) && key(&o.class));
            inputs.insert(format!("object/{id}"), digest(o.text.as_bytes()));
        }
        for i in &p.items {
            ensure!(
                key(&i.id) && names.insert(i.id.clone()),
                "invalid or duplicate item"
            );
            let mut seen = Set::new();
            let mut bytes = 0;
            for id in &i.evidence {
                ensure!(
                    seen.insert(id) && p.objects.contains_key(id),
                    "unknown or duplicate evidence"
                );
                bytes += p.objects[id].text.len();
            }
            ensure!(bytes <= 1 << 20);
        }
        let mut modules = Map::new();
        let mut stages = Map::new();
        let mut used = Set::new();
        let mut profiles = Map::new();
        for s in &p.stages {
            if let Some(profile) = &s.profile {
                ensure!(s.kind == "inference");
                *profiles.entry(profile).or_insert(0usize) += p.items.len() * p.variants.len();
            }
        }
        ensure!(
            profiles.values().sum::<usize>() <= p.max_calls,
            "worst case call ceiling"
        );
        for (name, n) in profiles {
            crate::infer::capacity(name, n)?;
        }
        for s in &p.stages {
            ensure!(
                key(&s.id)
                    && !stages.contains_key(&s.id)
                    && (1..=64).contains(&s.concurrency.unwrap_or(4)),
                "bad stage"
            );
            ensure!(
                s.depends.iter().collect::<Set<_>>().len() == s.depends.len()
                    && s.depends
                        .iter()
                        .all(|k| stages.get(k).is_some_and(|x| *x != "reduce")),
                "duplicate, forward or invalid edge"
            );
            ensure!(
                !s.coalesce || (!s.independent && s.kind == "wasm" && s.depends.is_empty()),
                "coalescing forbidden"
            );
            ensure!(s.when.is_none() || s.depends.len() == 1);
            match s.kind.as_str() {
                "wasm" => {
                    let file = Path::new(s.module.as_deref().unwrap_or(""));
                    ensure!(
                        file.components().count() == 1
                            && matches!(file.components().next(), Some(Component::Normal(_)))
                    );
                    let src = Path::new(path).parent().unwrap().join(file);
                    ensure!(src.is_file() && !src.is_symlink());
                    let bytes = fs::read(src)?;
                    ensure!(bytes.len() <= 16 << 20);
                    inputs.insert(format!("module/{}", s.id), digest(&bytes));
                    let temp = tempfile::NamedTempFile::new()?;
                    fs::write(temp.path(), bytes)?;
                    let sandbox = Sandbox::load(temp.path().to_string_lossy().into())?;
                    ensure!(sandbox.supports("wasm"));
                    modules.insert(s.id.clone(), sandbox);
                }
                "match" => ensure!(s.needle.as_ref().is_some_and(|x| !x.trim().is_empty())),
                "inference" => {
                    ensure!(
                        !s.choices.is_empty()
                            && s.choices
                                .iter()
                                .all(|x| key(x) && !matches!(x.as_str(), "abstain" | "disagree")),
                        "inference requires an explicit decision vocabulary"
                    );
                    let profile = s.profile.as_deref().unwrap_or("");
                    ensure!(
                        key(profile)
                            && p.max_calls > 0
                            && s.prompt.as_ref().is_some_and(|x| !x.trim().is_empty())
                    );
                    let identity = crate::infer::identity(profile)?;
                    if s.independent {
                        ensure!(
                            used.insert(crate::infer::model(profile)?),
                            "repeated independent profile"
                        );
                    }
                    inputs.insert(format!("profile/{}", s.id), digest(identity.as_bytes()));
                }
                "consensus" => {
                    ensure!(
                        s.depends.len() >= 2
                            && (1..=s.depends.len()).contains(&s.quorum.unwrap_or(s.depends.len()))
                            && matches!(
                                s.policy.as_deref(),
                                Some("unanimous" | "weighted" | "majority" | "quorum")
                            )
                            && s.weights
                                .iter()
                                .all(|(k, v)| s.depends.contains(k) && *v > 0)
                    );
                }
                "reduce" => ensure!(!s.depends.is_empty() && s.when.is_none()),
                _ => bail!("unknown execution class"),
            };
            stages.insert(s.id.clone(), s.kind.as_str());
        }
        inputs.insert("manifest".into(), digest(&raw));
        inputs.insert(
            "binary".into(),
            digest(&fs::read(std::env::current_exe()?)?),
        );
        let fingerprint = digest(&serde_json::to_vec(&inputs)?);
        Ok(Self {
            plan: p,
            modules,
            fingerprint,
            inputs,
        })
    }
}
