//! Trading belongs to a separate, local-only pipe. A summary has no write vocabulary.
use serde_json::{json, Value};
use std::{
    io::{self, BufRead, BufReader, Read, Write},
    os::unix::process::CommandExt,
    path::Path,
    process::{Child, Command, Stdio},
    sync::{mpsc, Arc, Mutex},
    thread,
    time::Duration,
};
struct Worker {
    process: Child,
    receiver: mpsc::Receiver<Value>,
    serial: u64,
}
pub struct Execution(Mutex<Worker>);
fn projection(input: &str) -> Option<(&'static str, Value)> {
    if input == "trade_status" {
        return Some(("status", Value::Null));
    }
    let id = input.strip_prefix("trade_orders/")?;
    if id.is_empty()
        || id.len() > 64
        || !id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    {
        return None;
    }
    Some(("orders", json!(id)))
}
fn closed_platforms(value: &Value) -> bool {
    let Some(rows) = value.as_array() else {
        return false;
    };
    let names = ["hyperliquid", "binance", "okx", "futu", "fund"];
    rows.len() == names.len()
        && names.iter().all(|&name| {
            rows.iter().any(|r| {
                r["platform"] == name && r["ready"] == json!([]) && r["environments"] == json!([])
            })
        })
}
impl Execution {
    pub fn checked(resources: &Path, data: &Path) -> Result<Arc<Self>, String> {
        let worker = Self::launch(resources, data).map_err(|_| "无法启动交易服务")?;
        // Initialization is separate from RPC. Never re-send an operation to
        // work around a cold runtime start. All queries still get four seconds.
        {
            let state = worker.0.lock().map_err(|_| "交易服务异常")?;
            let first = state
                .receiver
                .recv_timeout(Duration::from_secs(20))
                .map_err(|_| "交易服务启动失败")?;
            if first != json!({"event":"ready","protocol":1}) {
                return Err("交易服务启动协议异常".into());
            }
        }
        let summary = worker.summary("trade_status")?;
        if !closed_platforms(&summary) {
            return Err("交易服务启动状态异常".into());
        }
        Ok(worker)
    }
    fn launch(resources: &Path, data: &Path) -> io::Result<Arc<Self>> {
        let root = resources.join("runtime/trading/pinned");
        let dir = data.join("trading");
        crate::private_directory(&dir).map_err(io::Error::other)?;
        let mut process = Command::new(resources.join("runtime/node/bin/node"))
            .arg(root.join("trade-broker.mjs"))
            .arg(dir.join("execution"))
            .env_clear()
            .env("LANG", "zh_CN.UTF-8")
            .env("TMPDIR", data.join("tmp"))
            .current_dir(&dir)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .process_group(0)
            .spawn()?;
        let mut input = BufReader::new(process.stdout.take().ok_or(io::ErrorKind::BrokenPipe)?);
        let (tx, receiver) = mpsc::sync_channel(4);
        thread::spawn(move || loop {
            let mut line = String::new();
            if !matches!(
                input.by_ref().take(65537).read_line(&mut line),
                Ok(1..=65536)
            ) || !line.ends_with('\n')
            {
                break;
            }
            let Ok(frame) = serde_json::from_str::<Value>(&line) else {
                break;
            };
            if frame["event"] == "notice" {
                if let Some(text) = frame["message"].as_str() {
                    let _ = crate::notifications::send(text);
                }
            } else if tx.send(frame).is_err() {
                break;
            }
        });
        Ok(Arc::new(Self(Mutex::new(Worker {
            process,
            receiver,
            serial: 0,
        }))))
    }
    fn ask(&self, op: &str, val: Value) -> Result<Value, String> {
        let mut worker = self.0.lock().map_err(|_| "交易服务异常")?;
        worker.serial += 1;
        let id = worker.serial;
        let input = worker.process.stdin.as_mut().ok_or("交易服务已停止")?;
        writeln!(input, "{}", json!({"seq":id,"op":op,"value":val}))
            .map_err(|_| "交易服务未连接")?;
        let until = std::time::Instant::now() + Duration::from_secs(4);
        loop {
            let v = worker
                .receiver
                .recv_timeout(until.saturating_duration_since(std::time::Instant::now()))
                .map_err(|_| "交易服务暂不可用")?;
            if v["seq"] != id {
                continue;
            }
            return v.get("data").cloned().ok_or("交易请求已拒绝".into());
        }
    }
    pub fn summary(&self, section: &str) -> Result<Value, String> {
        let (op, value) = projection(section).ok_or("仅允许查询交易状态")?;
        self.ask(op, value)
    }
}
impl Drop for Execution {
    fn drop(&mut self) {
        if let Ok(w) = self.0.get_mut() {
            drop(w.process.stdin.take());
            for _ in 0..40 {
                if matches!(w.process.try_wait(), Ok(Some(_))) {
                    return;
                }
                thread::sleep(Duration::from_millis(50));
            }
            let _ = w.process.kill();
            let _ = w.process.wait();
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn readiness_denies_duplicate_incomplete_and_open_rows() {
        let mut v = json!(["hyperliquid", "binance", "okx", "futu", "fund"]
            .map(|platform| json!({"platform":platform,"environments":[],"ready":[]})));
        assert!(closed_platforms(&v));
        v[4]["ready"] = json!(["live"]);
        assert!(!closed_platforms(&v));
        v[4] = v[0].clone();
        assert!(!closed_platforms(&v));
        assert!(!closed_platforms(&json!([])));
    }
    #[test]
    fn limited_projection() {
        for s in [
            "confirm",
            "intent",
            "limits",
            "disable",
            "attach",
            "trade_orders/",
            "trade_orders/../../a",
            "trade_status\n",
        ] {
            assert!(projection(s).is_none())
        }
        assert_eq!(projection("trade_orders/s1").unwrap().0, "orders");
        assert_eq!(projection("trade_status").unwrap().0, "status");
    }

    // Only runs against this build's resources. No installed application,
    // credential helper, persisted account or model is started here.
    #[test]
    #[ignore = "requires the staged personal resources and macOS sandbox-exec"]
    fn isolated_trade_boundary() {
        use std::fs;
        use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
        let desktop = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        let resources=desktop.join("target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources").canonicalize().unwrap();
        let runtime = resources.join("runtime");
        let node = runtime.join("node/bin/node");
        let broker = runtime.join("trading/pinned/trade-broker.mjs");
        assert!(node.is_file() && broker.is_file());
        let dir = std::env::temp_dir().canonicalize().unwrap().join(format!(
            "moneyagent-guard-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        for part in ["workspace", "tmp", "trading"] {
            fs::create_dir(dir.join(part)).unwrap();
        }
        let host = Execution::checked(&resources, &dir).unwrap();
        let status = host.summary("trade_status").unwrap();
        let rows = status.as_array().unwrap();
        assert_eq!(rows.len(), 5);
        assert!(rows
            .iter()
            .all(|r| r["ready"] == json!([]) && r["environments"] == json!([])));
        assert_eq!(host.summary("trade_orders/probe").unwrap(), json!([]));
        for op in [
            "intent",
            "confirm",
            "ticket",
            "disable",
            "limits",
            "trade_orders/../x",
        ] {
            assert!(host.summary(op).is_err());
        }
        let db = dir.join("trading/execution/trade.db");
        assert_eq!(
            fs::metadata(&db).unwrap().permissions().mode() & 0o777,
            0o600
        );
        let visible = dir.join("workspace/example");
        let hidden = dir.join("trading/fake-credential");
        fs::write(&visible, b"synthetic").unwrap();
        fs::write(&hidden, b"synthetic").unwrap();
        let policy = crate::trading::profile(
            &dir,
            &dir.join("mock-home"),
            &node,
            &runtime.join("harness"),
        );
        let check = r#"
            const fs=require('node:fs');
            const [visible,...blocked]=process.argv.slice(1);
            if(fs.readFileSync(visible,'utf8')!=='synthetic') process.exit(30);
            for(const path of blocked){
                try{fs.readFileSync(path); process.exit(31)}
                catch(e){if(!['EPERM','EACCES'].includes(e.code))process.exit(32)}
            }
            const cp=require('node:child_process').spawnSync(process.execPath,[blocked[2]],{timeout:1500,encoding:'utf8'});
            if(cp.status===0||!cp.status||!cp.stderr.match(/(EPERM|EACCES)/))process.exit(33);
        "#;
        let outcome = Command::new("/usr/bin/sandbox-exec")
            .env_clear()
            .current_dir(&dir)
            .args(["-p", &policy])
            .arg(&node)
            .args(["-e", check])
            .args([&visible, &hidden, &db, &broker])
            .output()
            .unwrap();
        assert!(
            outcome.status.success(),
            "unexpected probe status {:?}",
            outcome.status.code()
        );
        let pid = host.0.lock().unwrap().process.id();
        drop(host);
        assert_eq!(unsafe { libc::kill(pid as i32, 0) }, -1);
        assert_eq!(io::Error::last_os_error().raw_os_error(), Some(libc::ESRCH));
        fs::remove_dir_all(dir).unwrap();
    }
}
