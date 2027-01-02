use crate::{trading::Broker, DesktopState};
use serde_json::{json, Value};
use std::{
    collections::{HashMap, HashSet},
    io::{BufRead, BufReader, Write},
    os::unix::process::CommandExt,
    path::Path,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{Arc, Mutex, OnceLock},
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager};

pub fn contract() -> &'static Value {
    static LIST: OnceLock<Value> = OnceLock::new();
    LIST.get_or_init(|| {
        serde_json::from_str(include_str!(
            "../../.build/resources/trading/pinned/entrances.json"
        ))
        .expect("invalid entrances")
    })
}
const PORT: u16 = if cfg!(feature = "m1-test") {
    3190
} else {
    3090
};
fn random() -> String {
    let mut b = [0u8; 32];
    unsafe { libc::arc4random_buf(b.as_mut_ptr().cast(), b.len()) }
    b.iter().map(|v| format!("{v:02x}")).collect()
}

#[derive(Default)]
struct Login {
    codes: HashMap<String, Instant>,
    sessions: HashSet<String>,
}
impl Login {
    fn issue(&mut self, now: Instant) -> String {
        self.codes.retain(|_, end| *end > now);
        let code = random();
        self.codes
            .insert(code.clone(), now + Duration::from_secs(60));
        code
    }
    fn exchange(&mut self, code: &str, now: Instant) -> Option<String> {
        if self.codes.remove(code)? <= now {
            return None;
        }
        let token = random();
        self.sessions.insert(token.clone());
        Some(token)
    }
}
pub struct Portal {
    child: Mutex<Option<Child>>,
    input: Mutex<Option<ChildStdin>>,
    login: Mutex<Login>,
    state: Mutex<String>,
}
impl Portal {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            child: Mutex::new(None),
            input: Mutex::new(None),
            login: Mutex::default(),
            state: Mutex::new("starting".into()),
        })
    }
    fn notify(&self, app: &AppHandle, state: &str) {
        *self.state.lock().unwrap() = state.into();
        for (id, title) in [
            ("openBrowser", "在浏览器中打开"),
            ("openSafari", "用 Safari 打开"),
        ] {
            if let Some(menu) = app.menu().and_then(|menu| menu.get("portal-menu")) {
                if let Some(item) = menu.as_submenu().and_then(|s| s.get(id)) {
                    if let Some(item) = item.as_menuitem() {
                        let _ = item.set_enabled(state == "ready");
                        let _ = item.set_text(if state == "busy" && id == "openBrowser" {
                            "网页入口不可用：端口被占用"
                        } else {
                            title
                        });
                    }
                }
            }
        }
        for label in ["shell", "automation"] {
            if let Some(shell) = app.get_webview(label) {
                let _ = shell.eval("window.dispatchEvent(new Event('trading:portal'))");
            }
        }
    }
    pub fn start(self: &Arc<Self>, app: &AppHandle, resources: &Path, data: &Path, port: u16) {
        let mut slot = self.child.lock().unwrap();
        if app
            .state::<Arc<DesktopState>>()
            .stopping
            .load(std::sync::atomic::Ordering::SeqCst)
        {
            return;
        }
        let Ok(mut child) = Command::new(resources.join("runtime/node/bin/node"))
            .arg(resources.join("runtime/web/server.mjs"))
            .arg(PORT.to_string())
            .arg(port.to_string())
            .env_clear()
            .current_dir(data.join("tmp"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .process_group(0)
            .spawn()
        else {
            drop(slot);
            self.notify(app, "offline");
            return;
        };
        *self.input.lock().unwrap() = child.stdin.take();
        let output = child.stdout.take().unwrap();
        *slot = Some(child);
        let host = app.clone();
        let portal = self.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else { break };
                let Ok(req) = serde_json::from_str::<Value>(&line) else {
                    break;
                };
                if let Some(state) = req["state"].as_str() {
                    portal.notify(&host, state);
                    continue;
                }
                let app = host.clone();
                let entry = portal.clone();
                tauri::async_runtime::spawn_blocking(move || {
                    let (status, body) = entry.handle(&app, &req);
                    entry.send(json!({"id":req["id"],"status":status,"body":body}));
                });
            }
            if portal.state.lock().unwrap().as_str() == "ready" {
                portal.notify(&host, "offline")
            }
        });
    }
    fn send(&self, value: Value) {
        if let Some(input) = self.input.lock().unwrap().as_mut() {
            let _ = writeln!(input, "{value}");
        }
    }
    pub fn stop(&self) {
        let mut slot = self.child.lock().unwrap();
        *self.state.lock().unwrap() = "offline".into();
        *self.login.lock().unwrap() = Login::default();
        if let Some(mut child) = slot.take() {
            if !matches!(child.try_wait(), Ok(Some(_))) {
                crate::terminate_tree(child)
            }
        }
        self.input.lock().unwrap().take();
    }
    pub(crate) fn issue(&self) -> Result<String, String> {
        if *self.state.lock().unwrap() != "ready" {
            return Err("网页版暂不可用".into());
        }
        Ok(self.login.lock().unwrap().issue(Instant::now()))
    }
    pub fn local(&self, action: &str) -> Result<Value, String> {
        if action == "status" {
            return Ok(json!(self.state.lock().unwrap().clone()));
        }
        if !matches!(action, "openBrowser" | "openSafari") {
            return Err("不支持的操作".into());
        }
        let code = self.issue()?;
        #[cfg(feature = "m1-test")]
        {
            let _ = code;
            return Err("测试版仅允许隔离浏览器".into());
        }
        #[cfg(not(feature = "m1-test"))]
        {
            extern "C" {
                fn moneyagent_open(link: *const std::ffi::c_char, safari: bool) -> bool;
            }
            let url = std::ffi::CString::new(format!("http://127.0.0.1:{PORT}/#{code}")).unwrap();
            if unsafe { moneyagent_open(url.as_ptr(), action == "openSafari") } {
                Ok(Value::Null)
            } else {
                Err("无法打开浏览器".into())
            }
        }
    }
    fn handle(&self, app: &AppHandle, r: &Value) -> (u16, Value) {
        let data = &r["data"];
        let denied = (403, Value::Null);
        if data.to_string().len() > 16384 {
            return (413, Value::Null);
        }
        let route = r["route"].as_str().unwrap_or("");
        if route == "login" {
            let token = self
                .login
                .lock()
                .unwrap()
                .exchange(data["code"].as_str().unwrap_or(""), Instant::now());
            return match token {
                Some(token) => (200, json!({"token":token})),
                None => (401, Value::Null),
            };
        }
        if !self
            .login
            .lock()
            .unwrap()
            .sessions
            .contains(r["auth"].as_str().unwrap_or(""))
        {
            return (401, Value::Null);
        }
        let result = match route {
            "events" => return (200, Value::Null),
            "bootstrap" => {
                return (
                    200,
                    json!({"license":crate::license::display(crate::license::current()),"agent":app.state::<Arc<DesktopState>>().bootstrap_url.lock().unwrap().as_ref().map(|u|u.as_str())}),
                )
            }
            "trading" => {
                let m = data["method"].as_str().unwrap_or("");
                if contract()["methods"][m] != "direct" {
                    return denied;
                }
                let Some(args) = data["args"].as_array() else {
                    return denied;
                };
                let id = |v: &Value| {
                    v.as_str().is_some_and(|s| {
                        s.len() == 36 && s.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-')
                    })
                };
                let valid = match m {
                    "view" => args.is_empty(),
                    "refresh" => {
                        matches!(data["source"].as_str(), Some("manual" | "timer"))
                            && (args.is_empty() || args.len() == 1 && id(&args[0]))
                    }
                    "disconnect" => args.len() == 1 && id(&args[0]),
                    _ => false,
                };
                if !valid {
                    return denied;
                }
                // Only host-generated IDs reach the shared Broker.
                broker_request(
                    app,
                    json!({"id":r["id"],"method":m,"args":args,"source":data["source"]}),
                )
            }
            "action" => {
                if !contract()["actions"]
                    .as_array()
                    .unwrap()
                    .contains(&data["name"])
                {
                    return denied;
                }
                match data["name"].as_str() {
                    Some("connect" | "replace") => {
                        let e = &data["entry"];
                        if !matches!(e["venue"].as_str(), Some("binance" | "okx" | "hyperliquid"))
                            || !matches!(e["environment"].as_str(), Some("test" | "live"))
                        {
                            return denied;
                        }
                        let replace = e["replace"].as_str().unwrap_or("");
                        if (data["name"] == "replace") != (!replace.is_empty())
                            || !replace.is_empty()
                                && (replace.len() != 36
                                    || !replace.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-'))
                        {
                            return denied;
                        }
                        let entry = json!({"venue":e["venue"],"environment":e["environment"],"replace":replace});
                        show(app);
                        let Some(shell) = app.get_webview("shell") else {
                            return denied;
                        };
                        shell.eval(format!("window.dispatchEvent(new CustomEvent('trading:connect',{{detail:{entry}}}))")).map(|_|Value::Null).map_err(|_|"无法打开客户端".to_owned())
                    }
                    Some("sources")=>{
                        if !data.as_object().is_some_and(|a|a.len()==2){return denied;}
                        source_action(app,&data["input"],true)
                    },
                    Some("strategy")=>{
                        if !data.as_object().is_some_and(|args| args.len()==2)||!valid_decision(&data["input"]) {return denied;}
                        strategy_origin(app,&data["input"],"web")
                    },
                    Some(a @ ("thsStatus" | "thsPrompt" | "thsCheck" | "thsRemove")) => {
                        if !data.as_object().is_some_and(|args| args.len() == 1) {return denied;}
                        data_action(app,a)
                    },
                    Some(action) => self.local(action),
                    None => return denied,
                }
            }
            _ => return denied,
        };
        (
            200,
            match result {
                Ok(v) => json!({"result":v}),
                Err(e) => json!({"error":e}),
            },
        )
    }
}
pub fn valid_decision(input:&Value)->bool{
    let Some(obj)=input.as_object() else{return false};
    match input["op"].as_str(){
        Some("planManual")=>obj.len()==2&&input["values"].as_array().is_some_and(|xs|xs.len()==5&&xs.iter().all(|n|n.as_f64().is_some_and(|v|v.is_finite()&&v>=0.&&v<=1200.))),
        Some("planReview")=>obj.len()==3&&input["items"].as_array().is_some_and(|xs|xs.len()<=250&&xs.iter().all(|v|v["environment"]=="live"&&v.as_object().is_some_and(|o|o.keys().all(|k|matches!(k.as_str(),"environment"|"kind"|"id"|"symbol"|"currency"|"amount"|"incomplete"|"strategy"|"rate")))))&&input["ignored"].as_array().is_some_and(|x|x.len()<=250),
        Some("planClass")=>obj.len()==3&&input["id"].is_string()&&input["category"].as_u64().is_some_and(|x|x<=2),
        Some("planHandled")=>obj.len()==2&&input["id"].is_string(),
        Some("planAccept"|"planDiscard")=>obj.len()==3&&input["approved"]==true&&input["id"].as_str().is_some_and(|s|s.len()==36),
        Some("planAsset"|"planRate")=>input["amount"].is_string()&&input["date"].is_string()&&input["currency"].is_string()&&
          (obj.len()==4&&input["op"]=="planRate"||obj.len()==6&&input["op"]=="planAsset"&&input["name"].is_string()&&input["category"].is_u64()),
        Some("planView"|"builtInPrices"|"chooseOKX"|"defaultSource"|"chooseBinance"|"chooseHL"|"list"|"publicStatus"|"events"|"seen"|"paper")=>obj.len()==1,
        Some("dismissCard")=>obj.len()==2&&input["id"].as_u64().is_some(),
        Some("limits")=>obj.len()==3&&input["approved"].is_boolean()&&input["value"].as_object().is_some_and(|a|a.len()==5&&a.values().all(|v|v.as_f64().is_some_and(|n|n>0.0&&n<=1e9))),
        Some("resetPaper"|"pauseAll")=>obj.len()==2&&input["approved"]==true,
        Some("resumePreview"|"copyDraft"|"chart"|"toggleSource"|"selectOKX"|"selectHL"|"selectBinance"|"flatten"|"toggleHours"|"reprice"|"switch"|"discard"|"confirm"|"notifyNow"|"pause"|"stop"|"resume"|"cancelPending")=>obj.len()==3&&
            input["id"].as_str().is_some_and(|id|id.len()==36&&id.bytes().all(|c|c.is_ascii_hexdigit()||c==b'-'))&&
            input["rev"].as_u64().is_some_and(|rev|rev>0),
        _=>false
    }
}
pub fn source_action(app:&AppHandle,input:&Value,browser:bool)->Result<Value,String>{
    let bad=||"操作未获准".to_owned();
    let obj=input.as_object().ok_or_else(bad)?;
    let op=input["op"].as_str().ok_or_else(bad)?;
    if browser && !matches!(op,"view"|"status"){return Err(bad())}
    let port=||input["port"].as_u64().is_some_and(|v|(1024..=65535).contains(&v));
    let valid=match op{
        "share"=>!browser&&obj.len()==4&&input["approved"]==true&&input["enabled"].is_boolean()&&input["securities"].is_boolean(),
        "shareOne"=>!browser&&obj.len()==4&&input["approved"]==true&&input["enabled"].is_boolean()&&input["id"].as_str().is_some_and(|x|x.len()<=36&&x.bytes().all(|c|c.is_ascii_alphanumeric()||c==b'-')),
        "privacy"=>!browser&&obj.len()==1,
        "htPlan"=>!browser&&obj.len()==2&&matches!(input["plan"].as_str(),Some("Free"|"Pulse"|"Surge"|"Flow"|"Stream")),
        "view"|"status"|"htUsage"|"htPrompt"|"htRemove"|"equityPrompt"|"equityRemove"|"quotesOff"|"refresh"|"fundOff"|"scan"|"accept"|"cancelScan"|"poll"|"cancelInspect"|"opendOff"=>obj.len()==1,
        "fundCard"=>!browser&&obj.len()==3&&input["buy"].is_boolean()&&input["code"].as_str().is_some_and(|s|s.len()==6&&s.bytes().all(|c|c.is_ascii_digit())),
        "quotesConnect"|"inspect"=>obj.len()==2&&port(),
        "save"=>obj.len()==3&&port()&&input["selected"].as_array().is_some_and(|a|(1..=8).contains(&a.len())&&a.iter().all(|v|v.as_str().is_some_and(|s|s.len()==24&&s.bytes().all(|c|c.is_ascii_hexdigit())))),
        _=>false
    };
    if !valid{return Err(bad())}
    if !matches!(op,"htPlan"|"htUsage"|"htPrompt"|"htRemove"|"equityPrompt"|"equityRemove"|"status"|"quotesConnect"|"quotesOff"){
        return app.state::<Arc<Broker>>().holdings(input)
    }
    let state=app.state::<Arc<DesktopState>>();
    let (seq,rx)=state.data_market.lock().unwrap().as_mut().ok_or_else(bad)?.decision(input)?;
    match rx.recv_timeout(std::time::Duration::from_secs(160)){
        Ok(v) if v.get("result").is_some()=>Ok(v["result"].clone()),
        _=>{
            if let Some(m)=state.data_market.lock().unwrap().as_ref(){m.forget(seq)}
            Err("请在客户端检查数据源状态和网络".into())
        }
    }
}
pub fn strategy_action(app:&AppHandle,input:&Value)->Result<Value,String>{
    strategy_origin(app,input,"desktop")
}
fn strategy_origin(app:&AppHandle,input:&Value,via:&str)->Result<Value,String>{
    if !crate::license::access(&crate::license::current(),input["op"].as_str().unwrap_or_default()){return Err("授权受限，请先核对或续费。仍可停止策略、模拟平仓。".into())}
    if !valid_decision(input){return Err("无效操作".into())}
    let mut payload=input.clone();payload["via"]=json!(via);
    let state=app.state::<Arc<DesktopState>>();
    let (seq,rx)=state.public_market.lock().unwrap().as_mut().ok_or("策略服务启动中")?.decision(&payload)?;
    match rx.recv_timeout(std::time::Duration::from_secs(12)){
        Ok(v) if v.get("result").is_some()=>{
            if let Some(events)=v["result"]["events"].as_array(){
                let n=events.iter().filter(|r|r["seen"].as_i64()==Some(0)).count();
                if let Some(w)=app.get_window("shell"){let _=w.set_badge_label((n>0).then(||n.to_string()));}
            }
            Ok(v["result"].clone())
        },
        Ok(v)=>Err(v["error"].as_str().unwrap_or("策略服务无响应").to_string()),
        Err(_)=>{
            if let Some(m)=state.public_market.lock().unwrap().as_ref(){m.forget(seq)}
            Err("请核对策略状态，勿重复确认".into())
        }
    }
}
pub fn data_action(app:&AppHandle,action:&str)->Result<Value,String>{
    let state=app.state::<Arc<DesktopState>>();
    let mut service=state.data_market.lock().unwrap();
    service.as_mut().ok_or("数据源正在启动")?.control(action)
}
pub fn show(app: &AppHandle) {
    if let Some(shell) = app.get_window("shell") {
        let _ = shell.show();
        let _ = shell.unminimize();
        let _ = shell.set_focus();
    }
}
pub fn broker_request(app: &AppHandle, request: Value) -> Result<Value, String> {
    let changed = matches!(request["method"].as_str(), Some("save" | "disconnect"));
    let result = app.state::<Arc<Broker>>().request(request);
    if changed && result.is_ok() {
        app.state::<Arc<Portal>>().send(json!({"event":"update"}));
        for label in ["shell", "automation"] {
            if let Some(shell) = app.get_webview(label) {
                let _ = shell.eval("window.dispatchEvent(new Event('trading:updated'))");
            }
        }
    }
    result
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn login_one_use_and_expiry() {
        let mut login = Login::default();
        let now = Instant::now();
        let first = login.issue(now);
        let second = login.issue(now);
        assert_ne!(first, second);
        assert!(login.exchange("forged", now).is_none());
        assert!(login
            .exchange(&first, now + Duration::from_secs(59))
            .is_some());
        assert!(login.exchange(&first, now).is_none());
        assert!(login
            .exchange(&second, now + Duration::from_secs(60))
            .is_none());
        assert!(Login::default().sessions.is_empty());
    }
}

// One monotonic schedule independent of renderer throttling. Views decide
// foreground/background eligibility and send a normal timer request.
pub fn start_clock(app: AppHandle, state: Arc<DesktopState>) {
    std::thread::spawn(move || {
        let start = Instant::now();
        let mut next = 1;
        loop {
            std::thread::sleep(
                (start + Duration::from_secs(30 * next)).saturating_duration_since(Instant::now()),
            );
            if state.stopping.load(std::sync::atomic::Ordering::SeqCst) {
                return;
            }
            let slot = (start.elapsed().as_secs() / 30).max(next);
            next = slot + 1;
            let mode = if slot % 4 == 0 {
                "background"
            } else {
                "foreground"
            };
            #[cfg(feature="m1-test")]
            crate::portal_test::TICKS.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            app.state::<Arc<Portal>>().send(json!({"event":mode}));
            if let Some(shell) = app.get_webview("shell") {
                let _ = shell.eval(format!(
                    "window.dispatchEvent(new CustomEvent('trading:tick',{{detail:'{mode}'}}))"
                ));
            }
        }
    });
}
