use anyhow::{Context, Result, ensure};
use serde_json::{Value as V, json};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap as Map, fs, io::Write, path::Path};
pub fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
pub fn seal(mut v: V) -> V {
    v["hash"] = V::Null;
    v["hash"] = digest(&serde_json::to_vec(&v).unwrap()).into();
    v
}
pub fn check(v: &V) -> Result<()> {
    ensure!(v.is_object(), "bad receipt");
    ensure!(seal(v.clone()) == *v, "receipt mismatch");
    Ok(())
}
pub fn save(dir: &Path, name: &str, v: &V) -> Result<()> {
    let mut file = tempfile::NamedTempFile::new_in(dir)?;
    serde_json::to_writer(&mut file, v)?;
    file.flush()?;
    file.as_file().sync_all()?;
    file.persist_noclobber(dir.join(name))?;
    fs::File::open(dir)?.sync_all()?;
    Ok(())
}
pub fn load(path: &Path) -> Result<V> {
    ensure!(!path.is_symlink());
    let v: V = serde_json::from_reader(fs::File::open(path)?)?;
    ensure!(v.is_object());
    check(&v)?;
    Ok(v)
}
pub fn read(path: &str) -> Result<V> {
    let dir = Path::new(path);
    let v = load(&dir.join("report.json"))?;
    let head = load(&dir.join("header.json"))?;
    ensure!(
        v["header"] == head["hash"] && head["manifest"] == v["manifest"] && head["run"] == v["run"]
    );
    let mut seen = Map::new();
    let mut it = v["records"].as_array().context("missing records")?.iter();
    for n in 0..head["count"].as_u64().context("bad count")? {
        let batch = load(&dir.join(format!("{n}.json")))?;
        ensure!(batch["index"] == n && batch["header"] == head["hash"]);
        for x in batch["records"].as_array().context("bad checkpoint")? {
            check(x)?;
            ensure!(it.next() == Some(x));
            for id in x["parents"].as_array().context("parents")? {
                ensure!(seen.contains_key(id.as_str().context("id")?));
            }
            ensure!(
                seen.insert(x["id"].as_str().context("id")?.to_owned(), ())
                    .is_none()
            );
        }
    }
    ensure!(it.next().is_none());
    Ok(v)
}
pub fn explain(path: &str, id: &str) -> Result<V> {
    let v = read(path)?;
    let rec = v["records"]
        .as_array()
        .unwrap()
        .iter()
        .find(|x| x["id"] == id)
        .context("unknown mission")?;
    Ok(rec.clone())
}
pub fn compare(a: &str, b: &str) -> Result<V> {
    let mut data = Map::<String, [V; 2]>::new();
    for (i, path) in [a, b].iter().enumerate() {
        for r in read(path)?["records"].as_array().unwrap() {
            data.entry(r["id"].as_str().unwrap().to_owned())
                .or_default()[i] =
                json!([r["decision"], r["status"], r["input_hash"], r["citations"]]);
        }
    }
    data.retain(|_, v| v[0] != v[1]);
    Ok(json!(data))
}
pub fn sensitivity(path: &str) -> Result<V> {
    let report = read(path)?;
    let rows = report["records"].as_array().context("records")?;
    let mut by = Map::new();
    let mut out = Map::<String, V>::new();
    for x in rows {
        let key = (
            &x["stage"].as_str().context("stage")?,
            &x["item"].as_str().context("item")?,
        );
        if x["variant"] == "baseline" {
            by.insert((*key.0, *key.1), x);
        }
    }
    for x in rows {
        let var = x["variant"].as_str().context("variant")?;
        if var == "baseline" {
            continue;
        }
        let b = by
            .get(&(
                x["stage"].as_str().context("stage")?,
                x["item"].as_str().context("item")?,
            ))
            .context("missing baseline")?;
        let r = out
            .entry(var.to_owned())
            .or_insert(json!({"changed":0,"total":0,"ids":[]}));
        r["total"] = json!(r["total"].as_u64().unwrap() + 1);
        if ["status", "decision", "citations"]
            .iter()
            .any(|k| x[*k] != b[*k])
        {
            r["ids"].as_array_mut().unwrap().push(x["id"].clone());
            r["changed"] = json!(r["ids"].as_array().unwrap().len());
        }
    }
    Ok(json!(out))
}
