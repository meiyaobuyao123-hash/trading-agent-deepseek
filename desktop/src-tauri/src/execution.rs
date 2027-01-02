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
    if input == "trade_draft_status" {return Some(("draftMarkets",json!(null)));}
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
    unavailable_pipe: bool,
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
            let mut power=Power::default();
            let mut before=Value::Null;
            let mut sampled=std::time::SystemTime::now();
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
                            let gap=sampled.elapsed().unwrap_or_default().as_secs();
                            sampled=std::time::SystemTime::now();
                            let waking=gap>15;
                            if waking {let _=worker.ask("wake",Value::Null);}
                            if let Ok(now)=worker.ask("sleepStatus",Value::Null){
                                power.set(now["hold"]==true && sleep_preference(&data,&Value::Null).unwrap_or(json!(true))==true);
                                if waking && before["exposed"]==true {
                                    let previous=before["fills"].as_array();
                                    let events=now["fills"].as_array().into_iter().flatten().filter(|e|!previous.is_some_and(|p|p.contains(e)))
                                        .map(|e|format!("{} 累计 {}",e["symbol"].as_str().unwrap_or("?"),e["qty"])).take(6).collect::<Vec<_>>();
                                    let detail=if events.is_empty(){"暂未发现新增成交，请核对平台记录".into()}else{events.join("，")};
                                    let _=crate::notifications::send(&format!("紧急：实盘，使用真实资金。运行间隔 {gap} 秒，已请求重新核对。{detail}"));
                                }
                                before=now;
                            }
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
#[cfg(test)]
fn valid_summary(v:&Value,ready:&[&str])->bool {
    checked_summary(v,&ready.iter().map(|&name|(name,"demo")).collect::<Vec<_>>(),false)
}
fn checked_summary(v:&Value, ready:&[(&str,&str)], live:bool)->bool{
    let Some(rows)=v.as_array() else{return false};
    rows.len()==5 && ["binance","okx","futu","fund","hyperliquid"].iter().all(|&name|{
        let Some(row)=rows.iter().find(|x| x["platform"]==name) else{return false};
        let Some(obj)=row.as_object() else{return false};
        if obj.keys().any(|k|!matches!(k.as_str(),"platform"|"ready"|"environments"|"phase"|"livePhase")) {return false}
        let Some(active)=row["environments"].as_array() else{return false};
        let Some(next)=row["ready"].as_array() else{return false};
        if active.len()!=ready.iter().filter(|(p,_)|*p==name).count(){return false}
        if active.iter().chain(next).any(|e|!(e=="demo"||live&&e=="live")||!DEMO_PLATFORMS.contains(&name)){return false}
        [("demo","phase"),("live","livePhase")].iter().all(|&(e,k)|{
            let bound=ready.contains(&(name,e));
            active.iter().filter(|v| **v==e).count()==usize::from(bound)
                && next.iter().filter(|v| **v==e).count()<=usize::from(!bound)
                && obj.get(k).is_none_or(|p|!bound&&DEMO_PLATFORMS.contains(&name)&&(e=="demo"||live)&&matches!(p.as_str(),Some("verified"|"deleting")))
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
        let first_status=worker.summary("trade_status")?;
        let live=first_status.as_array().is_some_and(|rows| rows.iter().any(|r|r["ready"].as_array().is_some_and(|a|a.iter().any(|e|e=="live"))));
        if !checked_summary(&first_status,&[],live){return Err("环境清单异常".into());}
        let mut ready = Vec::new();
        for &platform in DEMO_PLATFORMS {
          for env in ["demo","live"] {
            if env=="live"&&!live{continue}
            let phase = worker.desktop(platform, env, "binding", Value::Null)?;
            if phase != "none" {
                if !matches!(phase.as_str(), Some("ready" | "verified" | "deleting")) {
                    return Err("本机绑定记录异常".into());
                }
                worker.helper(platform, env, "load")?;
                if phase == "ready" {
                    ready.push((platform,env))
                }
            }
        }
        }
        if !checked_summary(&worker.summary("trade_status")?, &ready,live) {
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
                } else if f["event"] == "notice" && (f["ref"] != "trial" || f["message"].as_str().is_some_and(|m|m.starts_with("紧急"))) {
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
                    unavailable_pipe: false,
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
        let mut visited=Vec::<String>::new();
        loop {
        let offered = self.ask("programNext", json!({"visited":visited}))?;
        if offered.is_null() || state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
            return Ok(());
        }
        let id=offered["tick"]["id"].as_str().ok_or("策略标识缺失")?.to_owned();
        if visited.contains(&id)||visited.len()>=64{return Err("策略调度重复".into())}
        visited.push(id);
        let input = json!({"op":"programTick","tick":offered["tick"]});
        let decision = (|| -> Result<Value,String> {
            let (seq,rx) = state.public_market.lock().unwrap().as_mut()
                .ok_or("策略服务启动中")?.decision(&input)?;
            let reply = rx.recv_timeout(Duration::from_secs(3)).map_err(|_| {
                if let Some(m)=state.public_market.lock().unwrap().as_ref(){ m.forget(seq) }
                "策略决策超时".to_owned()
            })?;
            reply.get("result").filter(|v|v.is_object()).cloned().ok_or_else(||
                reply["error"].as_str().unwrap_or("决策服务未返回有效结果").to_owned())
        })();
        if !state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
            let packet = match decision {
                Ok(intent) => json!({"ref":offered["ref"],"move":intent}),
                Err(reason) => json!({"ref":offered["ref"],"error":reason}),
            };
            self.ask("programSend",packet)?;
        }
        }
    }
    pub fn update_barrier(&self, hold:bool)->Result<(),String>{
        if self.ask(if hold{"updateFreeze"}else{"updateResume"},Value::Null)? == true {Ok(())}
        else{Err("交易服务未确认暂停".into())}
    }
    fn ticket(&self, t: &Value) -> Result<Value, String> {
        self.ask("ticket", t.clone())
    }
    fn desktop(&self, platform: &str, env: &str, op: &str, body: Value) -> Result<Value, String> {
        self.ask("desktop", json!({"op":op,"body":body,"platform":platform,"environment":env}))
    }
    // The native host owns only the write end of the secret pipe. Its read end is in Node.
    fn helper(self: &Arc<Self>, platform: &'static str, env: &'static str, op: &str) -> Result<Value, String> {
        let _guard = self.1.try_lock().map_err(|_| "凭证窗口已打开")?;
        if self.0.lock().unwrap().unavailable_pipe {
            return Err("请重启客户端后再更换凭证，现有交易服务仍在运行".into());
        }
        let current = self.desktop(platform,env,"rotation",Value::Null)?.as_u64().filter(|v|*v<3).ok_or("无法确定凭证版本")?;
        let slot = if op=="renew" {if current==1 {2} else {1}} else {current};
        let mut command = {
            let w = self.0.lock().map_err(|_| "交易服务不可用")?;
            let mut c=Command::new(if slot==0 {w.helper.clone()} else {w.helper.with_file_name("renew-helper")});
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
            "authorize" | "renew" => "create",
            "disable" => "forget",
            "load" => "load",
            _ => return Err("不支持此操作".into()),
        };
        command.args([action,platform,env]);
        if slot>0 {command.arg(slot.to_string());}
        let mut child = command
            .env_clear()
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "安全窗口启动失败")?;
        drop(command);
        let w = self.clone();
        let method = op.to_owned();
        let job = thread::spawn(move || w.desktop(platform, env, &method, Value::Null));
        let start = std::time::Instant::now();
        let mut exchange_status = None;
        let ok = loop {
            if let Ok(Some(s)) = child.try_wait() {
                exchange_status=s.code();
                break s.success();
            }
            if start.elapsed().as_secs() > 145 {
                let _ = child.kill();
                let _ = child.wait();
                break false;
            }
            thread::sleep(Duration::from_millis(60));
        };
        if !ok && op=="renew" {
            // Never tear down the live channel on a failed renewal. 81 = no bytes
            // sent. 82 = helper consumed the response, including a rejection.
            let preflight=exchange_status==Some(81);
            let expected=if preflight {
                self.0.lock().unwrap().forward.write_all(b"{\"cancelRenewal\":true}\n").is_ok()
            } else { exchange_status==Some(82) };
            let until=std::time::Instant::now()+Duration::from_secs(3);
            while expected && !job.is_finished() && std::time::Instant::now()<until {
                thread::sleep(Duration::from_millis(10));
            }
            let settled=if expected && job.is_finished() {
                match job.join() {
                    Ok(Ok(v)) if preflight => v["cancelled"]==true,
                    Ok(_) if !preflight => self.desktop(platform,env,"cancelRenewal",Value::Null).is_ok(),
                    _=>false,
                }
            } else {false};
            if !settled {
                self.0.lock().unwrap().unavailable_pipe=true;
                return Err("更换未完成，原凭证继续生效。请重启后再更换".into())
            }
            return Err("未更换凭证。请核对账户、权限和安全窗口，原凭证仍有效".into())
        }
        if !ok {
            // Abandon this generation. A stale decision must never reach another helper.
            if op == "authorize"
                && job.is_finished()
                && self
                    .desktop(platform, env, "binding", Value::Null)
                    .is_ok_and(|x| x == "verified")
            {
                let _ = self.desktop(platform, env, "unsaved", Value::Null);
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
        if op=="renew" {
            return self.desktop(platform,env,"commitRenewal",Value::Null)
        }
        if op == "disable" {
            self.desktop(platform, env, "forgotten", Value::Null)?;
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
        if op == "fund" {
            if !matches!(body["step"].as_str(),Some("state"|"disable"|"enable"|"preview"|"confirm")) {
                return Err("无效操作".into())
            }
            if !matches!(body["step"].as_str(),Some("state"|"disable")) {
                let active=crate::license::current();
                if active["state"]!="ACTIVE" {return Err("软件授权未生效".into())}
                self.ticket(&active)?;
            }
            return self.ask("fund",body.clone())
        }
        if op == "stock" {
            let active=crate::license::current();
            if !matches!(body["step"].as_str(), Some("state" | "disable")) {
                if active["state"]!="ACTIVE" {return Err("软件授权未生效".into())}
                self.ticket(&active)?;
            }
            if !matches!(body["step"].as_str(),Some("state"|"list"|"select"|"trial"|"preview"|"buy"|"disable")) {return Err("无效操作".into())}
            return self.ask("stock",body.clone())
        }
        let platform = match body.get("platform") {
            None if matches!(op, "manage" | "history" | "halt" | "resume" | "diagnostics" | "readCaps" | "setCaps") => "binance",
            Some(p) => *DEMO_PLATFORMS
                .iter()
                .find(|&&id| p == id)
                .ok_or("平台尚未开放")?,
            _ => return Err("请选择交易平台".into()),
        };
        let env=match body.get("environment"){
            None=>"demo",
            Some(v) if v=="demo"=>"demo",
            Some(v) if v=="live"=>"live",
            _=>return Err("未知交易环境".into())
        };
        if env=="live"&&op=="authorize"{
            let rows=self.summary("trade_status")?;
            if !rows.as_array().is_some_and(|a|a.iter().any(|r|r["platform"]==platform&&r["ready"].as_array().is_some_and(|e|e.iter().any(|v|v=="live")))){
                return Err("该平台尚未开放实盘".into())
            }
        }
        let t = crate::license::current();
        if op=="manage" && t["state"]!="ACTIVE" && !matches!(body["op"].as_str(),Some("cancel"|"stop"|"close"|"reduce"|"changeStop"|"pause"|"adopt")){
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
            "authorize" | "renew" | "disable" => self.helper(platform, env, op),
            "limits" | "test" | "check" => self.desktop(platform, env, op, body["body"].clone()),
            "confirm" | "manage" | "history" | "halt" | "resume" | "diagnostics" | "readCaps" | "setCaps" => {
                self.desktop(platform, env, op, body.clone())
            }
            "preview" | "submit" => {
                if !id.as_str().is_some_and(|s| s.len() <= 64) || !rev.is_u64() {
                    return Err("无效草稿".into());
                }
                let pct = &body["stopPct"];
                if !pct.is_null() && !pct.as_f64().is_some_and(|n| n > 0. && n < 100.) {
                    return Err("请输入有效的止损百分比".into());
                }
                let mut draft = strategy(json!({"op":"tradeDraft","id":id,"rev":rev,"stopPct":pct}))?;
                if op == "preview" {
                    if let Some(selection)=body["selection"].as_str() {
                        if draft["pct"].is_null() || selection.len()>64 {return Err("无效目标策略".into())}
                        draft["selection"]=json!(selection)
                    }
                    return self.desktop(platform, env, "preview", draft);
                }
                let hash = &body["hash"];
                let proposal = self.desktop(
                    platform, env,
                    "approve",
                    json!({"hash":hash,"draft":id,"rev":rev}),
                )?;
                let intent =
                    strategy(json!({"op":"issueTrade","id":id,"rev":rev,"proposal":proposal,"stopPct":pct}))?;
                self.desktop(platform, env, "execute", json!({"hash":hash,"intent":intent}))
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

// Only prevent idle system sleep, never display sleep, lid close or forced sleep.
#[derive(Default)]
struct Power(u32);
#[link(name="IOKit",kind="framework")]
extern "C" {
 fn IOPMAssertionCreateWithName(kind:*const std::ffi::c_void,level:u32,reason:*const std::ffi::c_void,id:*mut u32)->i32;
 fn IOPMAssertionRelease(id:u32)->i32;
}
#[link(name="CoreFoundation",kind="framework")]
extern "C" {
 fn CFStringCreateWithCString(a:*const std::ffi::c_void,s:*const i8,encoding:u32)->*const std::ffi::c_void;
 fn CFRelease(s:*const std::ffi::c_void);
}
impl Power{
 fn set(&mut self,hold:bool){
  unsafe {
   if hold && self.0==0 {
    let kind=CFStringCreateWithCString(std::ptr::null(),c"PreventUserIdleSystemSleep".as_ptr(),0x08000100);
    let reason=CFStringCreateWithCString(std::ptr::null(),c"MoneyAgent strategy monitor".as_ptr(),0x08000100);
    if !kind.is_null() && !reason.is_null() && IOPMAssertionCreateWithName(kind,255,reason,&mut self.0)!=0 {self.0=0}
    if !kind.is_null(){CFRelease(kind)}
    if !reason.is_null(){CFRelease(reason)}
   }else if !hold && self.0!=0{IOPMAssertionRelease(self.0);self.0=0;}
  }
 }
}
impl Drop for Power{fn drop(&mut self){self.set(false)}}
pub fn sleep_preference(data:&Path,value:&Value)->Result<Value,String>{
 let path=data.join("trading/allow-idle-sleep");
 if value.is_null(){return Ok(json!(!path.exists()))}
 let hold=value.as_bool().ok_or("睡眠设置不正确")?;
 if hold{
   if let Err(e)=std::fs::remove_file(path){if e.kind()!=io::ErrorKind::NotFound{return Err("无法保存睡眠设置".into())}}
 }else{
   use std::os::unix::fs::OpenOptionsExt;
   std::fs::OpenOptions::new().write(true).create(true).truncate(false).custom_flags(libc::O_NOFOLLOW).mode(0o600).open(path).map_err(|_|"无法保存睡眠设置")?;
 }
 Ok(json!(hold))
}
