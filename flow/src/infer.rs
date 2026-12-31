//! Blocking inference for explicitly authorised operator profiles. See INFERENCE.md.
use anyhow::{Context, Result, anyhow, ensure};
use reqwest::{Url, blocking::Client};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::{HashMap, VecDeque},
    env,
    io::Read,
    sync::{Arc, LazyLock, Mutex},
    time::{Duration, Instant},
};

#[derive(Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Provider {
    Ollama,
    Openai,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    #[serde(default)]
    indexed: bool,
    provider: Provider,
    endpoint: String,
    model: String,
    max_calls: u64,
    token_budget: u64,
    input_usd_per_million: Option<u32>,
    output_usd_per_million: Option<u32>,
    #[serde(default)]
    bearer: bool,
    #[serde(default = "input")]
    max_input_tokens: u64,
    #[serde(default = "output")]
    max_output_tokens: u64,
    #[serde(default = "timeout")]
    timeout_ms: u64,
    #[serde(default = "parallel")]
    concurrency: usize,
    #[serde(default = "rate")]
    rpm: usize,
}
fn input() -> u64 {
    4096
}
fn output() -> u64 {
    512
}
fn timeout() -> u64 {
    30000
}
fn parallel() -> usize {
    2
}
fn rate() -> usize {
    30
}

impl Config {
    fn load(profile: &str) -> Result<Self> {
        ensure!(
            (1..=64).contains(&profile.len())
                && profile
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-')),
            "invalid inference profile"
        );
        let raw = env::var(format!("FP_FLOW_INFER_{profile}"))
            .map_err(|_| anyhow!("unconfigured inference profile"))?;
        Self::parse(&raw)
    }
    fn parse(raw: &str) -> Result<Self> {
        ensure!(raw.trim_start().starts_with('{'), "expected profile object");
        let mut c: Self =
            serde_json::from_str(raw).map_err(|_| anyhow!("invalid inference profile JSON"))?;
        let url = Url::parse(&c.endpoint).map_err(|_| anyhow!("invalid inference URL"))?;
        let local = matches!(url.host_str(), Some("127.0.0.1" | "[::1]"));
        ensure!(
            url.host_str().is_some()
                && url.username().is_empty()
                && url.password().is_none()
                && url.query().is_none()
                && url.fragment().is_none()
                && (url.scheme() == "https" || (local && url.scheme() == "http"))
                && (local || c.provider == Provider::Openai),
            "disallowed inference URL"
        );
        c.endpoint = url.to_string();
        ensure!(
            (1..=256).contains(&c.model.len()) && c.model.bytes().all(|b| b.is_ascii_graphic()),
            "invalid model"
        );
        ensure!(
            (1..=1_000_000).contains(&c.max_calls)
                && (1..=131072).contains(&c.max_input_tokens)
                && (1..=16384).contains(&c.max_output_tokens)
                && (100..=300000).contains(&c.timeout_ms)
                && (1..=128).contains(&c.concurrency)
                && (1..=60000).contains(&c.rpm)
                && c.token_budget >= c.reserve(),
            "invalid inference limits"
        );
        Ok(c)
    }
    fn reserve(&self) -> u64 {
        self.max_input_tokens + self.max_output_tokens
    }
    fn fingerprint(&self) -> Result<String> {
        Ok(format!(
            "{:x}",
            Sha256::digest(serde_json::to_vec(&("flow-infer-v1", self, schema()))?)
        ))
    }
}

pub fn model(profile: &str) -> Result<String> {
    Ok(Config::load(profile)?.model)
}
pub fn capacity(profile: &str, n: usize) -> Result<()> {
    let c = Config::load(profile)?;
    ensure!(
        n as u64 <= c.max_calls && n as u64 <= c.token_budget / c.reserve(),
        "profile budget below worst case"
    );
    Ok(())
}
pub fn identity(profile: &str) -> Result<String> {
    Config::load(profile)?.fingerprint()
}

#[derive(Default)]
struct State {
    calls: u64,
    used: u64,
    active: usize,
    starts: VecDeque<Instant>,
}
static STATES: LazyLock<Mutex<HashMap<String, Arc<Mutex<State>>>>> =
    LazyLock::new(Default::default);

// Keep the full reservation on any uncertain outcome, including a timeout.
struct Permit<'a> {
    state: &'a Mutex<State>,
    reserved: u64,
}
impl<'a> Permit<'a> {
    fn new(state: &'a Mutex<State>, c: &Config) -> Result<Self> {
        let mut s = state
            .lock()
            .map_err(|_| anyhow!("inference state unavailable"))?;
        let now = Instant::now();
        while s
            .starts
            .front()
            .is_some_and(|t| now.duration_since(*t) >= Duration::from_secs(60))
        {
            s.starts.pop_front();
        }
        ensure!(s.calls < c.max_calls, "inference call budget exhausted");
        ensure!(s.active < c.concurrency, "inference concurrency limit");
        ensure!(s.starts.len() < c.rpm, "inference rate limit");
        let reserved = c.reserve();
        ensure!(
            s.used <= c.token_budget - reserved,
            "inference token budget exhausted"
        );
        s.starts.push_back(now);
        s.calls += 1;
        s.active += 1;
        s.used += reserved;
        Ok(Self { state, reserved })
    }
    fn settle(self, actual: u64) {
        if let Ok(mut s) = self.state.lock() {
            s.used -= self.reserved - actual;
        }
    }
}
impl Drop for Permit<'_> {
    fn drop(&mut self) {
        if let Ok(mut s) = self.state.lock() {
            s.active -= 1;
        }
    }
}

pub fn indexed(profile: &str) -> Result<bool> {
    Ok(Config::load(profile)?.indexed)
}
fn wire(c: &Config) -> Value {
    if !c.indexed {
        return schema();
    }
    json!({"type":"object","additionalProperties":false,"required":["decision","source"],"properties":{"decision":{"type":"string"},"source":{"type":"integer"}}})
}
pub fn infer(profile: &str, prompt: &str) -> Result<Value> {
    let c = Config::load(profile)?;
    let key = if c.bearer {
        Some(
            env::var(format!("FP_FLOW_KEY_{profile}"))
                .map_err(|_| anyhow!("missing inference credential"))?,
        )
    } else {
        None
    };
    let state = STATES
        .lock()
        .map_err(|_| anyhow!("inference state unavailable"))?
        .entry(profile.to_owned())
        .or_default()
        .clone();
    run(&c, prompt, key.as_deref(), &state)
}

fn schema() -> Value {
    json!({"type":"object","additionalProperties":false,"required":["decision","citations"],"properties":{
        "decision":{"type":"string"},"citations":{"type":"array","items":{"type":"object","additionalProperties":false,"required":["id","quote"],"properties":{"id":{"type":"string"},"quote":{"type":"string"}}}}
    }})
}
fn run(c: &Config, prompt: &str, key: Option<&str>, state: &Mutex<State>) -> Result<Value> {
    ensure!(
        prompt.len() as u64 <= c.max_input_tokens && !prompt.trim().is_empty(),
        "inference prompt budget"
    );
    if let Some(k) = key {
        ensure!(
            (1..=8192).contains(&k.len()) && k.bytes().all(|b| b.is_ascii_graphic()),
            "invalid inference credential"
        );
    }
    let mut body =
        json!({"model":c.model,"stream":false,"messages":[{"role":"user","content":prompt}]});
    match c.provider {
        Provider::Ollama => {
            body["format"] = wire(c);
            body["think"] = json!(false);
            body["options"] =
                json!({"num_predict":c.max_output_tokens,"num_ctx":c.reserve(),"temperature":0});
        }
        Provider::Openai => {
            body["max_tokens"] = json!(c.max_output_tokens);
            body["response_format"] = json!({"type":"json_schema","json_schema":{"name":"decision","strict":true,"schema":wire(c)}});
        }
    }
    let permit = Permit::new(state, c)?;
    let timeout = Duration::from_millis(c.timeout_ms);
    let client = Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .retry(reqwest::retry::never())
        .connect_timeout(timeout.min(Duration::from_secs(5)))
        .timeout(timeout)
        .build()
        .map_err(|_| anyhow!("inference transport unavailable"))?;
    let mut req = client.post(&c.endpoint).json(&body);
    if let Some(k) = key {
        req = req.bearer_auth(k);
    }
    let response = req.send().map_err(|e| {
        if e.is_timeout() {
            anyhow!("inference timeout")
        } else {
            anyhow!("inference transport failure")
        }
    })?;
    ensure!(
        response.status().is_success(),
        "inference HTTP {}",
        response.status().as_u16()
    );
    let mut bytes = Vec::new();
    response
        .take(262145)
        .read_to_end(&mut bytes)
        .map_err(|_| anyhow!("inference response failure or timeout"))?;
    ensure!(bytes.len() <= 262144, "inference response too large");
    let obj = serde_json::from_slice(&bytes).map_err(|_| anyhow!("invalid inference envelope"))?;
    let (result, tokens) = decode(c, &obj)?;
    ensure!(
        result["model"] == c.model,
        "returned model differs from profile"
    );
    if let Some(k) = key {
        ensure!(
            !result.to_string().contains(k),
            "credential in inference response"
        );
    }
    permit.settle(tokens);
    Ok(result)
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Answer {
    decision: String,
    citations: Vec<Citation>,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Citation {
    id: String,
    quote: String,
}

fn decode(c: &Config, v: &Value) -> Result<(Value, u64)> {
    ensure!(v["error"].is_null(), "inference provider error");
    let (message, input, output) = match c.provider {
        Provider::Ollama => {
            ensure!(
                v["done"] == true && (v["done_reason"].is_null() || v["done_reason"] == "stop"),
                "incomplete Ollama response"
            );
            (&v["message"], &v["prompt_eval_count"], &v["eval_count"])
        }
        Provider::Openai => {
            let choices = v["choices"].as_array().context("missing choices")?;
            ensure!(
                choices.len() == 1 && choices[0]["finish_reason"] == "stop",
                "incomplete chat response"
            );
            (
                &choices[0]["message"],
                &v["usage"]["prompt_tokens"],
                &v["usage"]["completion_tokens"],
            )
        }
    };
    let input = input.as_u64().context("missing input usage")?;
    let output = output.as_u64().context("missing output usage")?;
    ensure!(
        (1..=c.max_input_tokens).contains(&input) && (1..=c.max_output_tokens).contains(&output),
        "invalid inference usage"
    );
    let tokens = input + output;
    let cost = c
        .input_usd_per_million
        .zip(c.output_usd_per_million)
        .map(|(x, y)| (input * x as u64 + output * y as u64) as f64 / 1e6);
    if c.provider == Provider::Openai {
        ensure!(
            v["usage"]["total_tokens"].as_u64() == Some(tokens),
            "inconsistent inference usage"
        );
    }
    let model = v["model"].as_str().context("missing model")?;
    ensure!(
        (1..=256).contains(&model.len()) && model.bytes().all(|b| b.is_ascii_graphic()),
        "invalid returned model"
    );
    ensure!(
        message["refusal"].is_null() && message["tool_calls"].is_null(),
        "unexpected inference action"
    );
    let text = message["content"]
        .as_str()
        .context("missing structured content")?;
    let text = text.trim();
    let text = text
        .strip_prefix("```json")
        .and_then(|s| s.strip_suffix("```"))
        .map_or(text, str::trim);
    if c.indexed {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Indexed {
            decision: String,
            source: u32,
        }
        let Some(a) = serde_json::from_str::<Indexed>(text)
            .ok()
            .filter(|_| text.starts_with('{'))
        else {
            return Ok((
                json!({"decision":"","citations":[],"model":model,"tokens":tokens,"cost_usd":cost}),
                tokens,
            ));
        };
        return Ok((
            json!({"decision":a.decision,"index":a.source,"model":model,"tokens":tokens,"cost_usd":cost}),
            tokens,
        ));
    }
    let a: Answer =
        serde_json::from_str(text).map_err(|_| anyhow!("invalid structured content"))?;
    // Serde also accepts positional arrays for structs. Require the object form
    // at both levels, retaining duplicate-field rejection from typed parsing.
    ensure!(
        serde_json::from_str::<Value>(text).ok().as_ref() == Some(&json!(a)),
        "expected structured objects"
    );
    ensure!(
        !a.decision.trim().is_empty()
            && a.citations
                .iter()
                .all(|x| !x.id.trim().is_empty() && !x.quote.trim().is_empty()),
        "blank inference field"
    );
    Ok((
        json!({"decision":a.decision,"citations":a.citations,"model":model,"tokens":tokens,"cost_usd":cost}),
        tokens,
    ))
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        io::{BufRead, BufReader, Write},
        net::TcpListener,
        thread,
    };

    fn config(url: &str) -> Config {
        Config::parse(&json!({"provider":"ollama","endpoint":url,"model":"demo","max_calls":3,"token_budget":5000}).to_string()).unwrap()
    }
    fn answer() -> Value {
        json!({"decision":"yes","citations":[{"id":"a","quote":"blue"}]})
    }
    fn ollama() -> Value {
        json!({"model":"demo","done":true,"done_reason":"stop","message":{"content":answer().to_string()},"prompt_eval_count":9,"eval_count":11})
    }

    fn fixture(
        status: u16,
        body: String,
        delay: u64,
    ) -> (Config, thread::JoinHandle<(String, Value)>) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let cfg = config(&format!(
            "http://{}/api/chat",
            listener.local_addr().unwrap()
        ));
        let server = thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut reader = BufReader::new(&stream);
            let mut headers = String::new();
            while !headers.ends_with("\r\n\r\n") {
                assert!(reader.read_line(&mut headers).unwrap() > 0);
            }
            let len = headers
                .to_lowercase()
                .lines()
                .find_map(|s| s.strip_prefix("content-length: ")?.parse().ok())
                .unwrap();
            let mut data = vec![0; len];
            reader.read_exact(&mut data).unwrap();
            thread::sleep(Duration::from_millis(delay));
            let _ = write!(
                stream,
                "HTTP/1.1 {status} Fixture\r\nLocation: /again\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            listener.set_nonblocking(true).unwrap();
            assert!(listener.accept().is_err());
            (headers, serde_json::from_slice(&data).unwrap())
        });
        (cfg, server)
    }
    #[test]
    fn local_chat() {
        let (cfg, t) = fixture(200, ollama().to_string(), 0);
        let got = run(&cfg, "blue", None, &Mutex::default()).unwrap();
        assert_eq!(
            got,
            json!({"decision":"yes","citations":answer()["citations"],"model":"demo","tokens":20,"cost_usd":null})
        );
        let (headers, body) = t.join().unwrap();
        assert!(
            headers.starts_with("POST /api/chat ")
                && !headers.to_lowercase().contains("authorization:")
        );
        assert_eq!(body["format"], schema());
        assert_eq!(body["options"]["num_predict"], 512);
    }
    #[test]
    fn compatible_chat() {
        let envelope = json!({"model":"demo-1","choices":[{"finish_reason":"stop","message":{"content":answer().to_string()}}],"usage":{"prompt_tokens":8,"completion_tokens":10,"total_tokens":18}});
        let (mut cfg, t) = fixture(200, envelope.to_string(), 0);
        cfg.provider = Provider::Openai;
        cfg.bearer = true;
        cfg.model = "demo-1".into();
        let got = run(&cfg, "blue", Some("fixture-secret"), &Mutex::default()).unwrap();
        assert_eq!(got["tokens"], 18);
        assert_eq!(got["model"], "demo-1");
        let (headers, body) = t.join().unwrap();
        assert!(headers.lines().any(|line| {
            line.split_once(": ").is_some_and(|(name, value)| {
                name.eq_ignore_ascii_case("authorization")
                    && value == format!("Bearer {}", "fixture-secret")
            })
        }));
        assert_eq!(body["response_format"]["json_schema"]["schema"], schema());
        assert_eq!(body["max_tokens"], 512);
    }
    #[test]
    fn reject_bad_outputs() {
        let cfg = config("http://127.0.0.1/api/chat");
        assert!(decode(&cfg, &ollama()).is_ok());
        for (ptr, bad) in [
            ("/done", json!(false)),
            ("/done_reason", json!("length")),
            ("/eval_count", json!(null)),
            ("/eval_count", json!(513)),
            ("/message/content", json!("{}")),
            ("/message/content", json!(r#"["yes",[]]"#)),
            (
                "/message/content",
                json!(r#"{"decision":"yes","citations":[["a","b"]]}"#),
            ),
            (
                "/message/content",
                json!(r#"{"decision":"x","citations":[],"tokens":1}"#),
            ),
            (
                "/message/content",
                json!(r#"{"decision":"x","citations":[{"id":"a","quote":""}]}"#),
            ),
        ] {
            let mut obj = ollama();
            *obj.pointer_mut(ptr).unwrap() = bad;
            assert!(decode(&cfg, &obj).is_err(), "{ptr}");
        }
    }
    #[test]
    fn no_redirect_retry_or_body_leak() {
        for code in [307, 429, 503] {
            let (cfg, t) = fixture(code, "private".into(), 0);
            let state = Mutex::default();
            let err = run(&cfg, "blue", None, &state).unwrap_err().to_string();
            assert!(err.contains(&code.to_string()) && !err.contains("private"));
            t.join().unwrap();
            let s = state.lock().unwrap();
            assert_eq!(s.calls, 1);
            assert_eq!(s.active, 0);
            assert_eq!(s.used, cfg.reserve());
        }
    }
    #[test]
    fn slow_and_oversized() {
        let (mut cfg, t) = fixture(200, ollama().to_string(), 300);
        cfg.timeout_ms = 100;
        assert!(
            run(&cfg, "blue", None, &Mutex::default())
                .unwrap_err()
                .to_string()
                .contains("timeout")
        );
        t.join().unwrap();
        let (cfg, t) = fixture(200, "x".repeat(262145), 0);
        assert!(
            run(&cfg, "blue", None, &Mutex::default())
                .unwrap_err()
                .to_string()
                .contains("too large")
        );
        t.join().unwrap();
    }
    #[test]
    fn admission() {
        let mut cfg = config("http://127.0.0.1/api/chat");
        let state = Mutex::default();
        cfg.concurrency = 1;
        cfg.rpm = 1;
        let p = Permit::new(&state, &cfg).unwrap();
        assert!(
            Permit::new(&state, &cfg)
                .err()
                .unwrap()
                .to_string()
                .contains("concurrency")
        );
        p.settle(20);
        assert_eq!(state.lock().unwrap().used, 20);
        assert!(
            Permit::new(&state, &cfg)
                .err()
                .unwrap()
                .to_string()
                .contains("rate")
        );
        cfg.rpm = 3;
        cfg.token_budget = cfg.reserve() + 19;
        assert!(
            Permit::new(&state, &cfg)
                .err()
                .unwrap()
                .to_string()
                .contains("token")
        );
        cfg.max_calls = 1;
        assert!(
            Permit::new(&state, &cfg)
                .err()
                .unwrap()
                .to_string()
                .contains("call")
        );
    }
    #[test]
    fn indexed_wire() {
        let mut cfg = config("http://127.0.0.1/api/chat");
        cfg.indexed = true;
        let mut v = ollama();
        v["message"]["content"] = json!("```json\n{\"decision\":\"yes\",\"source\":1}\n```");
        assert_eq!(decode(&cfg, &v).unwrap().0["index"], 1);
        for bad in [
            r#"{"decision":"yes","source":-1}"#,
            r#"{"decision":"yes","source":1,"source":2}"#,
            r#"{"decision":"yes","source":1,"extra":true}"#,
        ] {
            v["message"]["content"] = json!(bad);
            assert_eq!(decode(&cfg, &v).unwrap().0["decision"], "");
        }
    }
    #[test]
    fn operator_controls() {
        assert!(identity("../x").is_err());
        let mut c = config("http://127.0.0.1/api/chat");
        let id = c.fingerprint().unwrap();
        c.model.push('2');
        assert_ne!(c.fingerprint().unwrap(), id);
        for url in [
            "http://example.org/api/chat",
            "https://example.org/api/chat",
            "http://user@127.0.0.1/api/chat",
            "http://127.0.0.1/api/chat?key=x",
            "file:///api/chat",
        ] {
            c.endpoint = url.into();
            assert!(Config::parse(&serde_json::to_string(&c).unwrap()).is_err());
        }
    }
}
