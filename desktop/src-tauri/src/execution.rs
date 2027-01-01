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
type Pending = Arc<Mutex<std::collections::HashMap<u64, mpsc::Sender<Value>>>>;
struct Worker {
    process: Child,
    serial: u64,
    pending: Pending,
    helper: std::path::PathBuf,
    forward: io::PipeWriter,
    decision: io::PipeReader,
}
pub struct Execution(Mutex<Worker>, Mutex<()>);
#[derive(Default)]
pub struct Router(Mutex<Option<Arc<Execution>>>);
impl Router {
    pub fn get(&self) -> Result<Arc<Execution>, String> {
        self.0
            .lock()
            .map_err(|_| "交易通道异常")?
            .clone()
            .ok_or("交易服务启动中".into())
    }
    pub fn summary(&self, section: &str) -> Result<Value, String> {
        self.get()?.summary(section)
    }
    pub fn watch(
        self: Arc<Self>,
        resources: std::path::PathBuf,
        data: std::path::PathBuf,
        state: Arc<crate::DesktopState>,
    ) {
        thread::spawn(move || {
            let mut starts = std::collections::VecDeque::new();
            let mut last = Value::Null;
            let mut due = std::time::Instant::now();
            let inflight = Arc::new(std::sync::atomic::AtomicBool::new(false));
            while !state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
                if let Ok(worker) = self.get() {
                    let ticket = crate::license::current();
                    if worker.alive() {
                        if ticket != last {
                            if worker.ticket(&ticket).is_ok() {
                                last = ticket;
                            }
                        }
                        if due.elapsed() >= Duration::from_secs(2)
                            && !inflight.swap(true, std::sync::atomic::Ordering::AcqRel)
                        {
                            let scope = state.clone();
                            let flag = inflight.clone();
                            thread::spawn(move || {
                                let _ = worker.program_step(&scope);
                                flag.store(false, std::sync::atomic::Ordering::Release);
                            });
                            due = std::time::Instant::now();
                        }
                        thread::sleep(Duration::from_millis(500));
                        continue;
                    }
                    self.0.lock().unwrap().take();
                }
                starts.retain(|t: &std::time::Instant| t.elapsed().as_secs() < 60);
                if starts.len() >= 3 {
                    thread::sleep(Duration::from_secs(2));
                    continue;
                }
                starts.push_back(std::time::Instant::now());
                if let Ok(worker) = Execution::checked(&resources, &data) {
                    last = crate::license::current();
                    let _ = worker.ticket(&last);
                    *self.0.lock().unwrap() = Some(worker);
                } else {
                    thread::sleep(Duration::from_secs(1))
                }
            }
            self.0.lock().unwrap().take();
        });
    }
}
const DEMO_PLATFORMS: &[&str] = &["binance", "okx", "hyperliquid"];
fn valid_summary(v: &Value, ready: &[&str]) -> bool {
    let Some(rows) = v.as_array() else {
        return false;
    };
    rows.len() == 5
        && ["binance", "okx", "futu", "fund", "hyperliquid"]
            .iter()
            .all(|&name| {
                rows.iter().any(|r| {
                    let bound = ready.contains(&name);
                    r["platform"] == name
                        && r["environments"] == if bound { json!(["demo"]) } else { json!([]) }
                        && (r["ready"] == json!([])
                            || DEMO_PLATFORMS.contains(&name)
                                && !bound
                                && r["ready"] == json!(["demo"]))
                })
            })
}
impl Execution {
    pub fn checked(resources: &Path, data: &Path) -> Result<Arc<Self>, String> {
        let (worker, rx) = Self::launch(resources, data).map_err(|_| "交易服务未启动")?;
        let first = rx
            .recv_timeout(Duration::from_secs(20))
            .map_err(|_| "交易服务启动失败")?;
        if first != json!({"event":"ready","protocol":1}) {
            return Err("交易服务启动协议异常".into());
        }
        let mut ready = Vec::new();
        for &platform in DEMO_PLATFORMS {
            let phase = worker.desktop(platform, "binding", Value::Null)?;
            if phase != "none" {
                if !matches!(phase.as_str(), Some("ready" | "verified" | "deleting")) {
                    return Err("本机绑定记录异常".into());
                }
                worker.helper(platform, "load")?;
                if phase == "ready" {
                    ready.push(platform)
                }
            }
        }
        if !valid_summary(&worker.summary("trade_status")?, &ready) {
            return Err("交易服务启动状态异常".into());
        }
        Ok(worker)
    }
    fn launch(resources: &Path, data: &Path) -> io::Result<(Arc<Self>, mpsc::Receiver<Value>)> {
        let root = resources.join("runtime/trading/pinned");
        let dir = data.join("trading");
        crate::private_directory(&dir).map_err(io::Error::other)?;
        let (to_broker, forward) = io::pipe()?;
        let (decision, to_helper) = io::pipe()?;
        let mut cmd = Command::new(resources.join("runtime/node/bin/node"));
        crate::market::wire(&mut cmd, 14, to_broker, to_helper)?;
        let mut process = cmd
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
        drop(cmd);
        let mut input = BufReader::new(process.stdout.take().ok_or(io::ErrorKind::BrokenPipe)?);
        let pending: Pending = Default::default();
        let replies = pending.clone();
        let (tx, rx) = mpsc::channel();
        let (alerts, stream) = mpsc::channel::<(String, String)>();
        thread::spawn(move || {
            for text in stream {
                let _ = crate::notifications::notice(&text.0, &text.1);
            }
        });
        thread::spawn(move || {
            let mut init = true;
            loop {
                let mut line = String::new();
                if !matches!(
                    input.by_ref().take(65537).read_line(&mut line),
                    Ok(1..=65536)
                ) || !line.ends_with('\n')
                {
                    break;
                }
                let Ok(f) = serde_json::from_str::<Value>(&line) else {
                    break;
                };
                if init {
                    init = false;
                    let _ = tx.send(f);
                    continue;
                }
                if let Some(id) = f["seq"].as_u64() {
                    if let Some(ch) = replies.lock().unwrap().remove(&id) {
                        let _ = ch.send(f);
                    }
                } else if f["event"] == "notice" && f["ref"] != "trial" {
                    if let Some(t) = f["message"].as_str() {
                        let _ = alerts.send((
                            format!("order-{}", f["ref"].as_str().unwrap_or("")),
                            t.chars().take(150).collect(),
                        ));
                    }
                }
            }
            replies.lock().unwrap().clear();
        });
        Ok((
            Arc::new(Self(
                Mutex::new(Worker {
                    process,
                    pending,
                    forward,
                    decision,
                    serial: 0,
                    helper: root.join("trade-helper"),
                }),
                Mutex::new(()),
            )),
            rx,
        ))
    }
    fn alive(&self) -> bool {
        self.0.lock().is_ok_and(|mut w| {
            w.process.stdin.is_some() && matches!(w.process.try_wait(), Ok(None))
        })
    }
    fn ask(&self, op: &str, val: Value) -> Result<Value, String> {
        let (tx, rx) = mpsc::channel();
        let (id, waiting) = {
            let mut w = self.0.lock().map_err(|_| "交易服务异常")?;
            w.serial += 1;
            let id = w.serial;
            let pending = w.pending.clone();
            if pending.lock().unwrap().len() >= 64 {
                return Err("交易服务繁忙".into());
            }
            let input = w.process.stdin.as_mut().ok_or("交易服务已停止")?;
            pending.lock().unwrap().insert(id, tx);
            if writeln!(input, "{}", json!({"seq":id,"op":op,"value":val})).is_err() {
                pending.lock().unwrap().remove(&id);
                return Err("交易服务已停止".into());
            }
            (id, pending)
        };
        let seconds = if op == "desktop" { 145 } else { 4 };
        let v = rx.recv_timeout(Duration::from_secs(seconds)).map_err(|_| {
            waiting.lock().unwrap().remove(&id);
            "交易状态未确认，请勿重复提交".to_string()
        })?;
        v.get("data")
            .cloned()
            .ok_or_else(|| v["error"].as_str().unwrap_or("未完成操作").to_owned())
    }
    // No renderer route. Only this native supervisor can request a scheduled decision.
    fn program_step(&self, state: &crate::DesktopState) -> Result<(), String> {
        let offered = self.ask("programNext", Value::Null)?;
        if offered.is_null() || state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
            return Ok(());
        }
        let input = json!({"op":"programTick","tick":offered["tick"]});
        let (seq, rx) = state.public_market.lock().unwrap().as_mut()
            .ok_or("策略服务启动中")?.decision(&input)?;
        let reply = rx.recv_timeout(Duration::from_secs(3)).map_err(|_| {
            if let Some(m) = state.public_market.lock().unwrap().as_ref() {
                m.forget(seq)
            }
            "策略决策已过期".to_owned()
        })?;
        if let Some(intent) = reply.get("result") {
            if !state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
                self.ask("programSend", json!({"ref":offered["ref"],"move":intent}))?;
            }
        }
        Ok(())
    }
    fn ticket(&self, t: &Value) -> Result<Value, String> {
        self.ask("ticket", t.clone())
    }
    fn desktop(&self, platform: &str, op: &str, body: Value) -> Result<Value, String> {
        self.ask("desktop", json!({"op":op,"body":body,"platform":platform}))
    }
    // The native host owns only the write end of the secret pipe. Its read end is in Node.
    fn helper(self: &Arc<Self>, platform: &'static str, op: &str) -> Result<Value, String> {
        let _guard = self.1.try_lock().map_err(|_| "凭证窗口已打开")?;
        let mut command = {
            let w = self.0.lock().map_err(|_| "交易服务不可用")?;
            let mut c = Command::new(&w.helper);
            crate::market::wire(
                &mut c,
                3,
                w.forward.try_clone().map_err(|_| "凭证管道异常")?,
                w.decision.try_clone().map_err(|_| "确认管道异常")?,
            )
            .map_err(|_| "凭证通道不可用")?;
            c
        };
        let action = match op {
            "authorize" => "create",
            "disable" => "forget",
            "load" => "load",
            _ => return Err("不支持此操作".into()),
        };
        let mut child = command
            .args([action, platform, "demo"])
            .env_clear()
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "安全窗口启动失败")?;
        drop(command);
        let w = self.clone();
        let method = op.to_owned();
        let job = thread::spawn(move || w.desktop(platform, &method, Value::Null));
        let start = std::time::Instant::now();
        let ok = loop {
            if let Ok(Some(s)) = child.try_wait() {
                break s.success();
            }
            if start.elapsed().as_secs() > 145 {
                let _ = child.kill();
                let _ = child.wait();
                break false;
            }
            thread::sleep(Duration::from_millis(60));
        };
        if !ok {
            // Abandon this generation. A stale decision must never reach another helper.
            if op == "authorize"
                && job.is_finished()
                && self
                    .desktop(platform, "binding", Value::Null)
                    .is_ok_and(|x| x == "verified")
            {
                let _ = self.desktop(platform, "unsaved", Value::Null);
            }
            self.0.lock().unwrap().process.stdin.take();
            let finish = std::time::Instant::now();
            while !job.is_finished() && finish.elapsed() < Duration::from_millis(400) {
                thread::sleep(Duration::from_millis(10));
            }
            if job.is_finished() {
                if let Ok(Err(reason)) = job.join() {
                    if reason.starts_with('T') { return Err(reason); }
                }
            }
            return Err("安全窗口已关闭或平台检查未通过，请核对凭证".into());
        }
        let result = job.join().map_err(|_| "请核对交易状态")??;
        if op == "disable" {
            self.desktop(platform, "forgotten", Value::Null)?;
        }
        Ok(result)
    }
    pub fn summary(&self, section: &str) -> Result<Value, String> {
        let (op, value) = projection(section).ok_or("仅允许查询交易状态")?;
        self.ask(op, value)
    }
    pub fn ui(
        self: &Arc<Self>,
        state: &crate::DesktopState,
        input: &Value,
    ) -> Result<Value, String> {
        let body = &input["params"];
        let op = input["op"].as_str().ok_or("缺少操作")?;
        let platform = match body.get("platform") {
            None if matches!(op, "manage" | "history" | "halt" | "resume" | "diagnostics" | "readCaps" | "setCaps") => "binance",
            Some(p) => *DEMO_PLATFORMS
                .iter()
                .find(|&&id| p == id)
                .ok_or("平台尚未开放")?,
            _ => return Err("请选择交易平台".into()),
        };
        if body.get("environment").is_some_and(|v| v != "demo") {
            return Err("完成代码复查后开放".into());
        }
        let t = crate::license::current();
        if op=="manage" && t["state"]!="ACTIVE" && !matches!(body["op"].as_str(),Some("cancel"|"stop"|"close"|"changeStop"|"pause"|"adopt")){
            return Err("授权未生效，只能处理已有风险".into());
        }
        if !matches!(op, "disable" | "history" | "manage" | "halt") {
            if t["state"] != "ACTIVE" {
                return Err("软件授权未生效".into());
            }
            self.ticket(&t)?;
        }
        let strategy = |value: Value| -> Result<Value, String> {
            let (seq, rx) = state
                .public_market
                .lock()
                .unwrap()
                .as_mut()
                .ok_or("策略服务启动中")?
                .decision(&value)?;
            let v = rx.recv_timeout(Duration::from_secs(12)).map_err(|_| {
                if let Some(m) = state.public_market.lock().unwrap().as_ref() {
                    m.forget(seq)
                }
                "策略状态未确认".to_string()
            })?;
            v.get("result")
                .cloned()
                .ok_or_else(|| match v["error"].as_str() {
                    Some("合约下单前请确认止损价或止损比例") => "合约下单前请确认止损价或止损比例",
                    Some("请重新确认合约止损") => "止损比例已变更，请先更新草稿",
                    Some("请核对市场和方向") => "请核对草稿市场、开仓方向及版本",
                    Some("请明确本金和保护价") => "请明确本金和保护价",
                    _ => "草稿不可用，请重新核对市场、版本和止损",
                }.to_owned())
        };
        let id = &body["draft"];
        let rev = &body["rev"];
        match op {
            "authorize" | "disable" => self.helper(platform, op),
            "limits" | "test" | "check" => self.desktop(platform, op, body["body"].clone()),
            "confirm" | "manage" | "history" | "halt" | "resume" | "diagnostics" | "readCaps" | "setCaps" => {
                self.desktop(platform, op, body.clone())
            }
            "preview" | "submit" => {
                if !id.as_str().is_some_and(|s| s.len() <= 64) || !rev.is_u64() {
                    return Err("无效草稿".into());
                }
                let pct = &body["stopPct"];
                if !pct.is_null() && !pct.as_f64().is_some_and(|n| n > 0. && n < 100.) {
                    return Err("请输入有效的止损百分比".into());
                }
                let draft = strategy(json!({"op":"tradeDraft","id":id,"rev":rev,"stopPct":pct}))?;
                if op == "preview" {
                    return self.desktop(platform, "preview", draft);
                }
                let hash = &body["hash"];
                let proposal = self.desktop(
                    platform,
                    "approve",
                    json!({"hash":hash,"draft":id,"rev":rev}),
                )?;
                let intent =
                    strategy(json!({"op":"issueTrade","id":id,"rev":rev,"proposal":proposal,"stopPct":pct}))?;
                self.desktop(platform, "execute", json!({"hash":hash,"intent":intent}))
            }
            _ => Err("不支持此操作".into()),
        }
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
        assert!(valid_summary(&v, &[]));
        v[4]["ready"] = json!(["live"]);
        assert!(!valid_summary(&v, &[]));
        v[4] = v[0].clone();
        assert!(!valid_summary(&v, &[]));
        assert!(!valid_summary(&json!([]), &[]));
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
        assert!(rows.iter().all(|r| r["environments"] == json!([])));
        assert!(valid_summary(&status, &[]));
        assert!(rows
            .iter()
            .any(|r| r["platform"] == "binance" && r["ready"] == json!(["demo"])));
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
