mod infer;
mod plan;
mod runner;
mod store;
mod verify;
#[path = "../../engine/src/wasm.rs"]
#[allow(dead_code)]
mod wasm;
use anyhow::{Result, bail};
fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let result = match args.as_slice() {
        [cmd, path, dir] if matches!(cmd.as_str(), "run" | "resume") => {
            runner::execute(path, dir, cmd == "resume")?
        }
        [cmd, path] if matches!(cmd.as_str(), "inspect" | "verify" | "replay") => {
            store::read(path)?
        }
        [cmd, path] if cmd == "sensitivity" => store::sensitivity(path)?,
        [cmd, path, id] if cmd == "explain" => store::explain(path, id)?,
        [cmd, left, right] if cmd == "compare" => store::compare(left, right)?,
        [cmd] if cmd == "--version" => {
            println!("flashpoint-flow {}", env!("CARGO_PKG_VERSION"));
            return Ok(());
        }
        _ => bail!(
            "flashpoint-flow run|resume MANIFEST NEW_OR_EXISTING_DIR; inspect|verify|replay|sensitivity DIR; explain DIR ID; compare DIR DIR"
        ),
    };
    println!("{}", serde_json::to_string(&result)?);
    Ok(())
}
