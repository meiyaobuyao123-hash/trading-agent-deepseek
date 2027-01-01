use std::{collections::HashMap, io::{BufRead,BufReader,Write},path::{Path,PathBuf},process::{Child,ChildStdin,Command,Stdio},os::unix::process::CommandExt,sync::{Arc,Mutex,mpsc},time::Duration};
use serde_json::Value;
use tauri::{Manager,Webview};

type SharedResult=Arc<std::sync::OnceLock<Result<Value,String>>>;
#[derive(Default)]
struct Refreshes(Mutex<HashMap<String,(std::time::Instant,SharedResult)>>);
impl Refreshes {
    fn run(&self,key:String,timer:bool,run:impl FnOnce()->Result<Value,String>)->Result<Value,String>{
        let current={
            let mut entries=self.0.lock().unwrap();
            entries.retain(|_,(at,cell)|cell.get().is_none() || at.elapsed()<Duration::from_secs(25));
            if entries.get(&key).is_some_and(|(_,cell)|cell.get().is_some_and(|r|!timer || r.is_err())){
                entries.remove(&key);
            }
            entries.entry(key).or_insert_with(||(std::time::Instant::now(),SharedResult::default())).1.clone()
        };
        current.get_or_init(run).clone()
    }
}
pub struct Broker {
    refreshes:Refreshes,
    child:Mutex<Option<Child>>, stdin:Mutex<Option<ChildStdin>>,
    pending:Mutex<HashMap<String,mpsc::Sender<Value>>>,
}
impl Broker {
    pub fn start(resources:&Path,data:&Path)->Result<Arc<Self>,String>{
        let node=resources.join("runtime/node/bin/node");
        let package=resources.join("runtime/trading/node_modules/@trading-agent/trading-core/dist");
        let mut entry=resources.join("runtime/trading/pinned/broker.mjs");
        #[cfg(feature="m1-test")]
        { entry = crate::test_isolation::LAUNCH.get().expect("isolated launch").broker.clone(); }
        let mut child=Command::new(node).arg(entry).arg(data).arg(env!("MONEYAGENT_BUNDLE")).arg(package.join("exchange-helper"))
            .env_clear().env("PATH","/usr/bin:/bin").env("LANG","zh_CN.UTF-8").env("TMPDIR",data.join("tmp"))
            .current_dir(data.join("workspace")).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).process_group(0)
            .spawn().map_err(|_|"无法启动交易所只读服务".to_string())?;
        let input=child.stdin.take();let output=child.stdout.take().ok_or("连接服务管道不可用")?;
        let broker=Arc::new(Self{refreshes:Refreshes::default(),child:Mutex::new(Some(child)),stdin:Mutex::new(input),pending:Mutex::new(HashMap::new())});
        let reader=broker.clone();
        std::thread::spawn(move||{
            for line in BufReader::new(output).lines(){
                let Ok(line)=line else{break}; if line.len()>32_000_000 {break;}
                if let Ok(response)=serde_json::from_str::<Value>(&line){
                    if let Some(id)=response.get("id").and_then(Value::as_str){
                        if let Some(sender)=reader.pending.lock().unwrap().remove(id){let _=sender.send(response);}
                    }
                }
            }
            reader.pending.lock().unwrap().clear();
        });
        Ok(broker)
    }
    pub fn request(&self,mut request:Value)->Result<Value,String>{
        if request.to_string().len()>16384{return Err("请求过长".into())}
        let timer=request["source"]=="timer";
        if request["method"]!="refresh" {if let Some(obj)=request.as_object_mut(){obj.remove("source");}}
        if request["method"]=="refresh"{
            return self.refreshes.run(request["args"].to_string(),timer,||self.dispatch(request))
        }
        let changed=matches!(request["method"].as_str(),Some("save"|"disconnect"));
        let result=self.dispatch(request);
        if changed {self.refreshes.0.lock().unwrap().clear();}
        result
    }
    fn dispatch(&self,request:Value)->Result<Value,String>{
        if crate::portal::contract()["methods"].get(request["method"].as_str().unwrap_or_default()).is_none(){return Err("不接受此连接操作".into())}
        self.send(request)
    }
    pub(crate) fn holdings(&self,input:&Value)->Result<Value,String>{
        if cfg!(feature="m1-test"){
            if input["op"]=="summary"{return Ok(serde_json::json!({"state":"没有打开"}))}
            if input["op"]=="privacy"{return Ok(serde_json::json!({"enabled":false,"securities":false}))}
            return if input["op"]=="view"{Ok(serde_json::json!({"opend":{"configured":false,"items":[]},"fund":{"items":[],"state":"未连接"}}))}else{Err("隔离测试不能连接真实服务".into())}
        }
        static NUMBER:std::sync::atomic::AtomicU64=std::sync::atomic::AtomicU64::new(0);
        let n=NUMBER.fetch_add(1,std::sync::atomic::Ordering::Relaxed);
        self.send(serde_json::json!({"method":"externalHoldings","id":format!("----{n:032x}"),"args":[input]}))
    }
    fn send(&self,request:Value)->Result<Value,String>{
        let id=request.get("id").and_then(Value::as_str).ok_or("请求无效")?.to_owned();
        if (id.starts_with("----")&&request["method"]!="externalHoldings") || id.len()!=36 || !id.bytes().all(|x|x.is_ascii_hexdigit()||x==b'-'){return Err("请求无效".into());}
        let method=request.get("method").and_then(Value::as_str).ok_or("操作无效")?;
        if method!="externalHoldings"&&crate::portal::contract()["methods"].get(method).is_none(){return Err("不接受此连接操作".into());}
        let args=request.get("args").and_then(Value::as_array).ok_or("参数无效")?;if args.len()>1{return Err("参数无效".into());}
        let (sender,receiver)=mpsc::channel();self.pending.lock().unwrap().insert(id.clone(),sender);
        let bytes=serde_json::to_vec(&request).map_err(|_|"请求无效")?;
        if bytes.len()>16_384{return Err("请求过长".into());}
        {
            let mut input=self.stdin.lock().unwrap();let input=input.as_mut().ok_or("连接服务已停止")?;
            input.write_all(&bytes).and_then(|_|input.write_all(b"\n")).map_err(|_|"连接服务不可用")?;
        }
        let response=receiver.recv_timeout(Duration::from_secs(180)).map_err(|_|{self.pending.lock().unwrap().remove(&id);"操作超时，请重试".to_string()})?;
        if let Some(message)=response.get("error").and_then(|e|e.get("message")).and_then(Value::as_str){return Err(message.to_owned());}
        Ok(response.get("result").cloned().unwrap_or(Value::Null))
    }
    pub fn stop(&self){
        self.stdin.lock().unwrap().take();
        if let Some(child)=self.child.lock().unwrap().take(){crate::terminate_tree(child);}
        self.pending.lock().unwrap().clear();
    }
}
pub(crate) fn local(webview:&Webview)->Result<(),String>{
    let url=webview.url().map_err(|_|"页面身份无效")?;
    let allowed=webview.label()=="shell" || cfg!(feature="m1-test")&&webview.label()=="automation";
    if !allowed || url.scheme()!="tauri" || url.host_str()!=Some("localhost"){return Err("此页面不能访问交易所服务".into());}
    Ok(())
}
#[tauri::command]
pub async fn trading(webview:Webview,request:Value)->Result<Value,String>{
    local(&webview)?;let app=webview.app_handle().clone();
    tauri::async_runtime::spawn_blocking(move||{
        if let Some(action)=request.get("portal").and_then(Value::as_str){
            #[cfg(feature="license-qa")]
            if action=="gateProgress"||action=="gateStatus"{
                let n=request["step"].as_u64().filter(|v|(1..=58).contains(v)).ok_or("无效步骤")?;
                let dir=crate::data_path(&app);
                if !dir.join("gate-local").is_file(){return Err("本次未启用平台回归".into())}
                std::fs::write(dir.join(if action=="gateProgress"{"runtime/gate-result"}else{"runtime/gate-status"}),n.to_string()).map_err(|_|"未记录步骤")?;
                return Ok(Value::Null)
            }
            if action=="sleepPreference"{return crate::execution::sleep_preference(&crate::data_path(&app),&request["hold"])}
            if action=="noticeMode"{return crate::notifications::preference(&request["mode"])}
            if request.as_object().is_some_and(|obj|obj.len()==1){
                let state=app.state::<Arc<crate::DesktopState>>();
                match action {
                    "tradeStatus"=>return app.try_state::<Arc<crate::execution::Router>>().ok_or("未开放交易")?.summary("trade_status"),
                    "retryChat"=>{if !state.agent_ready.load(std::sync::atomic::Ordering::SeqCst){state.retry.store(true,std::sync::atomic::Ordering::SeqCst);}return Ok(Value::Null)}
                    "viewRecords"|"leaveRecords"=>{state.viewing_records.store(action=="viewRecords",std::sync::atomic::Ordering::SeqCst);return Ok(Value::Null)}
                    "testNotification"=>return crate::notifications::send("MoneyAgent 测试通知，提醒服务可用。").map(|_|Value::Null),
                    _=>{}
                }
            }
            if action=="desktopTrade" && request.as_object().is_some_and(|obj|obj.len()==2){
                return app.try_state::<Arc<crate::execution::Router>>().ok_or("未开放交易")?.get()?.ui(&app.state::<Arc<crate::DesktopState>>(),&request["input"])
            }
            if action=="sources"{
                if !request.as_object().is_some_and(|args|args.len()==2){return Err("数据源参数非法".into())}
                return crate::portal::source_action(&app,&request["input"],false)
            }
            if action=="strategy"{
                if !request.as_object().is_some_and(|args|args.len()==2){return Err("策略参数非法".into())}
                return crate::portal::strategy_action(&app,&request["input"])
            }
            if action.starts_with("ths"){
                if !request.as_object().is_some_and(|args|args.len()==1){return Err("同花顺操作不接受参数".into())}
                return crate::portal::data_action(&app,action)
            }
            return app.state::<Arc<crate::portal::Portal>>().local(action);
        }
        crate::portal::broker_request(&app,request)
    }).await.map_err(|_|"连接服务异常")?
}
#[derive(Clone, Copy, Debug, serde::Deserialize, PartialEq)]
pub struct AgentRect { x:f64, y:f64, width:f64, height:f64 }

#[derive(Clone, Copy, Debug, PartialEq)]
struct Insets { left:f64, top:f64, right:f64, bottom:f64 }

static CHAT_INSETS: Mutex<Insets> = Mutex::new(Insets{left:72.,top:56.,right:0.,bottom:0.});

impl AgentRect {
    fn checked(self, w:f64, h:f64)->Result<Insets, &'static str> {
        let Self{x,y,width,height}=self;
        if ![x,y,width,height,w,h].iter().all(|v|v.is_finite()) || x<0. || y<0.
            || width<1. || height<1. || x+width>w || y+height>h {
            return Err("聊天区域尺寸无效");
        }
        Ok(Insets{left:x,top:y,right:w-(x+width),bottom:h-(y+height)})
    }
}

fn window_size(window:&tauri::Window)->Result<tauri::LogicalSize<f64>,String>{
    let scale=window.scale_factor().map_err(|_|"无法读取缩放倍率")?;
    Ok(window.inner_size().map_err(|_|"无法读取窗口尺寸")?.to_logical(scale))
}

pub fn chat_bounds(window:&tauri::Window)->Result<(tauri::LogicalPosition<f64>,tauri::LogicalSize<f64>),String>{
    let size=window_size(window)?;
    let m=*CHAT_INSETS.lock().map_err(|_|"无法读取聊天区域")?;
    Ok((tauri::LogicalPosition::new(m.left,m.top),
        tauri::LogicalSize::new((size.width-m.left-m.right).max(1.),(size.height-m.top-m.bottom).max(1.))))
}

pub static QUIT_REVIEW:std::sync::atomic::AtomicBool=std::sync::atomic::AtomicBool::new(false);

#[tauri::command]
pub fn shell_action(webview:Webview,action:String)->Result<(),String>{
    local(&webview)?;
    if webview.label()!="shell"{return Err("仅桌面窗口可操作".into())}
    let app=webview.app_handle();
    match action.as_str(){
        "ready"=>{*crate::WAITING_FOR_REVIEW.lock().unwrap()=None;QUIT_REVIEW.store(true,std::sync::atomic::Ordering::SeqCst)},
        "exit" if QUIT_REVIEW.load(std::sync::atomic::Ordering::SeqCst)=>app.exit(0),
        "hide"=>webview.window().hide().map_err(|_|"未能隐藏窗口")?,
        "focus"=>{
            if !app.state::<Arc<crate::DesktopState>>().agent_visible.load(std::sync::atomic::Ordering::SeqCst){
                return Err("对话尚未显示".into());
            }
            app.get_webview("agent").ok_or("对话尚未启动")?.set_focus().map_err(|_|"未能切换至对话区")?;
        }
        _=>return Err("不支持的窗口操作".into()),
    }
    Ok(())
}

#[tauri::command]
pub fn agent_layout(webview:Webview,visible:bool,rect:AgentRect)->Result<(),String>{
    local(&webview)?;
    if webview.label()!="shell" {return Err("仅外壳页面可调整聊天区域".into());}
    let visible=visible&&crate::license::visible(&crate::license::current());
    let app=webview.app_handle();
    let size=window_size(&webview.window())?;
    let insets=rect.checked(size.width,size.height)?;
    *CHAT_INSETS.lock().map_err(|_|"无法保存聊天区域")?=insets;
    #[cfg(feature="m1-test")]
    { *MEASUREMENT.lock().unwrap()=Some((rect,size.width,size.height)); }
    resize(app);
    if let Some(state)=app.try_state::<Arc<crate::DesktopState>>(){state.agent_visible.store(visible,std::sync::atomic::Ordering::SeqCst);}
    if let Some(fallback)=app.get_webview_window("harness-window"){if visible{let _=fallback.show();}else{let _=fallback.hide();}}
    if let Some(agent)=app.get_webview("agent"){if visible{agent.show()}else{agent.hide()}.map_err(|_|"无法切换Agent页面")?;}
    Ok(())
}
#[tauri::command]
pub fn open_guide(webview:Webview,url:String)->Result<(),String>{
    local(&webview)?;
    if !["https://www.ai100trading.cn/moneyagent/terms","https://www.ai100trading.cn/moneyagent/privacy","https://www.ai100trading.cn/moneyagent/refund","https://www.ai100trading.cn/moneyagent/risk","https://openapi.futunn.com/futu-api-doc/quick/opend-base.html","https://fuyao.aicubes.cn/admin/","https://app.coinmarketman.com/hypertracker/api-dashboard","https://testnet.binance.vision/","https://demo.binance.com/","https://www.binance.com/en/my/settings/api-management","https://www.okx.com/docs-v5/en/#overview-demo-trading-services","https://www.okx.com/account/my-api"].contains(&url.as_str()){return Err("地址不受支持".into());}
    Command::new("/usr/bin/open").arg(url).spawn().map_err(|_|"无法打开说明")?;Ok(())
}
// 仅 Harness 子进程使用；本地 UI 和交易所 Broker 不使用此 profile。
const HARNESS_DATA_DIRECTORIES: [&str; 10] = [
    "harness", "agents", "config", "cache", "data", "state", "tmp", "workspace", "runtime", "logs",
];

pub fn profile(data: &Path, home: &Path, node: &Path, harness_resources: &Path) -> String {
    // JSON字符串转义覆盖空格、引号、反斜线与控制字符，禁止路径插入SBPL表达式。
    let literal = |p: &Path| serde_json::to_string(&p.to_string_lossy()).unwrap();
    let directories = HARNESS_DATA_DIRECTORIES.iter()
        .map(|name| format!("(subpath {})", literal(&data.join(name))))
        .collect::<Vec<_>>().join(" ");
    let readable = format!("(require-any {directories} (literal {}) (subpath {}))",
        literal(node), literal(harness_resources));
    let user_roots = ["/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/private/var/root"]
        .iter().map(|p| format!("(subpath {})", literal(Path::new(p))))
        .collect::<Vec<_>>().join(" ");
    let names = serde_json::to_string("^com\\.apple\\.(security|secd|SecurityServer|taskgated)").unwrap();
    [
        "(version 1)".to_owned(),
        "(allow default)".to_owned(),
        format!("(deny mach-lookup (global-name-regex {names}))"),
        "(deny mach-priv-task-port)".to_owned(),
        "(deny appleevent-send)".to_owned(),
        format!("(deny file-read-data file-write* (subpath {}) (literal {}) (subpath {}))",literal(&home.join(".hithink-finance")),literal(&data.join("logs/ths-check.json")),literal(&data.join("providers"))),
        // Kernel destination check also covers DNS answers and child commands;
        // inbound Harness/WebView traffic remains allowed.
        // User-approved IPv6 outbound restriction also closes ::ffff:127.0.0.1;
        // explicit address families avoid the generic ip/ip6 filter collision.
        "(deny network-outbound (require-any (remote ip4 \"localhost:*\") (remote ip6 \"*:*\")))".to_owned(),
        // 系统运行时仍可读；用户存储默认拒绝，仅例外路径可读。
        format!("(deny file-read-data (require-all (require-any {user_roots}) (require-not {readable})))"),
        // The official resolver uses existsSync while walking ancestor node_modules.
        // Denying data alone still exposes optional packages from a neighbouring
        // installation, then fails when their manifests are opened. Hide those
        // candidates as well; never broaden the data/resource allowlist.
        format!("(deny file-test-existence (require-all (regex #\"/node_modules(/|$)\") (require-not {readable})))"),
        // 所有位置默认不可写；只开放应用内数据目录及PTY必要设备。
        format!("(deny file-write* (require-not (require-any {directories} (literal \"/dev/null\") (literal \"/dev/ptmx\") (regex \"^/dev/ttys[0-9A-Za-z]+$\"))))"),
        // 防御性显式拒绝，不因上层目录或未来规则变化获得访问。
        format!("(deny file-read-data (subpath {}))", literal(&data.join("trading"))),
        format!("(deny file-write* (subpath {}))", literal(&data.join("trading"))),
        format!("(deny file-read-data (subpath {}))", literal(&home.join("Library/Keychains"))),
    ].join("\n")
}

pub fn resize(app:&tauri::AppHandle){
    if let (Some(window),Some(agent))=(app.get_window("shell"),app.get_webview("agent")){
        if let Ok((position,size))=chat_bounds(&window){
            let _=agent.set_position(position);
            let _=agent.set_size(size);
        }
    }
}
pub fn ready(app:&tauri::AppHandle){
    if let Some(shell)=app.get_webview("shell"){let _=shell.eval("window.agentStatus?.('ready')");}
    #[cfg(feature="m1-test")]
    crate::test_isolation::exercise_window(app);
}

#[cfg(feature="m1-test")]
static MEASUREMENT:Mutex<Option<(AgentRect,f64,f64)>>=Mutex::new(None);

// Test-only, bound to this process's synthetic windows and owned test directory.
#[cfg(feature="m1-test")]
#[tauri::command]
pub fn test_agent_status(webview:Webview, action:Option<String>)->Result<Value,String>{
    local(&webview)?; let app=webview.app_handle(); let state=app.state::<Arc<crate::DesktopState>>();
    let agent=app.get_webview("agent");
    let shell=app.get_window("shell").ok_or("missing shell")?;
    let view=app.get_webview("shell").ok_or("missing shell view")?;
    let other=app.get_window("automation").ok_or("missing automation")?;
    let data=crate::test_isolation::LAUNCH.get().unwrap().data.join("runtime");
    let act=action.as_deref().unwrap_or("");
    if act=="dialog-visible" || act=="dialog-dismissed" {
        if webview.label()!="shell"{return Err("wrong dialog host".into())}
        std::fs::write(data.join(act),b"ok").map_err(|_|"marker")?;
        return Ok(Value::Null);
    }
    if !act.is_empty() && webview.label()!="automation" {return Err("wrong caller".into());}
    let size=window_size(&shell)?;
    let mut rejected=false;
    match act {
        "full"|"restore"=>shell.set_fullscreen(act=="full").map_err(|_|"fullscreen")?,
        "dialog"=>view.eval("window.testConnectionDialog()").map_err(|_|"dialog")?,
        "dismiss"=>view.eval("window.testCloseDialog()").map_err(|_|"dialog")?,
        "invalid"=>{
            let r=AgentRect{x:0.,y:0.,width:1.,height:1.};
            let old=*CHAT_INSETS.lock().unwrap();
            rejected=[AgentRect{x:-1.,..r},AgentRect{width:f64::INFINITY,..r},AgentRect{width:size.width+1.,..r}]
                .iter().all(|rect|agent_layout(view.clone(),false,*rect).is_err())
                && agent_layout(agent.clone().ok_or("missing agent")?,false,r).is_err()
                && old==*CHAT_INSETS.lock().unwrap()
                && state.agent_visible.load(std::sync::atomic::Ordering::SeqCst);
        },
        _=>{}
    }
    extern "C" {
        fn ui_probe(shell:*mut std::ffi::c_void, automation:*mut std::ffi::c_void,
            root:*const std::ffi::c_char, action:*const std::ffi::c_char, bounds:*mut f64)->i32;
    }
    let root=std::ffi::CString::new(data.as_os_str().as_encoded_bytes()).map_err(|_|"path")?;
    let command=std::ffi::CString::new(act).map_err(|_|"action")?;
    let mut bounds=[0f64;4];
    let flags=unsafe{ui_probe(shell.ns_window().map_err(|_|"shell")?,other.ns_window().map_err(|_|"automation")?,
        root.as_ptr(),command.as_ptr(),bounds.as_mut_ptr())};
    if flags<0{return Err("native probe rejected action".into());}
    let measured=*MEASUREMENT.lock().unwrap();
    let delta=measured.map(|(rect,_,_)|{
        let edges=[rect.x,rect.y,rect.x+rect.width,rect.y+rect.height];
        bounds.iter().zip(edges).map(|(a,b)|(a-b).abs()).fold(0.,f64::max)
    });
    Ok(serde_json::json!({"loads":crate::CHAT_FINISHED.load(std::sync::atomic::Ordering::SeqCst),"embedded":agent.is_some(),
        "width":size.width,"height":size.height,"invalidRejected":rejected,"delta":delta,
        "measured":measured.is_some_and(|(_,w,h)|w==size.width && h==size.height),
        "light":flags&1!=0,"darkRequested":flags&2!=0,"hidden":flags&4!=0,"full":shell.is_fullscreen().unwrap_or(false),"ready":state.agent_ready.load(std::sync::atomic::Ordering::SeqCst),
        "appPid":std::process::id(),"harnessPid":state.child.lock().unwrap().as_ref().map(Child::id),
        "brokerPid":app.state::<Arc<Broker>>().child.lock().unwrap().as_ref().map(Child::id),
        "port":state.port.load(std::sync::atomic::Ordering::SeqCst),
        "credentialAccessDenied":agent.as_ref().map(|a|local(a).is_err()).unwrap_or(false),
        "loopback":agent.as_ref().and_then(|a|a.url().ok()).map(|u|u.scheme()=="http"&&u.host_str()==Some("127.0.0.1")).unwrap_or(false)}))
}

#[cfg(test)]
#[test]
fn accepts_only_finite_contained_agent_rects(){
    let r=AgentRect{x:72.,y:56.,width:880.,height:580.};
    assert_eq!(r.checked(960.,640.),Ok(Insets{left:72.,top:56.,right:8.,bottom:4.}));
    for v in [f64::INFINITY,f64::NEG_INFINITY,f64::NAN,-1.,1000.]{
        for bad in [AgentRect{x:v,..r},AgentRect{y:v,..r},AgentRect{width:v,..r},AgentRect{height:v,..r}]{
            assert!(bad.checked(960.,640.).is_err());
        }
    }
    assert!(AgentRect{width:0.,..r}.checked(960.,640.).is_err());
    assert!(AgentRect{height:0.5,..r}.checked(960.,640.).is_err());
}

#[cfg(test)]
mod profile_tests {
    use super::*;
    fn example() -> String {
        profile(Path::new("/Users/example/App Data"), Path::new("/Users/example"),
            Path::new("/Users/example/Desktop/Test.app/Contents/Resources/runtime/node/bin/node"),
            Path::new("/Users/example/Desktop/Test.app/Contents/Resources/runtime/harness"))
    }
    #[test]
    fn preserves_process_and_keychain_denials() {
        let p = example();
        for rule in ["(deny mach-lookup", "security|secd|SecurityServer|taskgated", "(deny mach-priv-task-port)",
            "(deny appleevent-send)",
            "(deny network-outbound (require-any (remote ip4 \"localhost:*\") (remote ip6 \"*:*\")))",
            "(deny file-read-data (subpath \"/Users/example/Library/Keychains\"))"] {
            assert!(p.contains(rule), "missing denial: {rule}");
        }
    }
    #[test]
    fn user_storage_and_writes_require_exact_allowlists() {
        let p = example();
        let read = p.lines().find(|x| x.contains("(require-all")).unwrap();
        let write = p.lines().find(|x| x.starts_with("(deny file-write* (require-not")).unwrap();
        for root in ["/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/private/var/root"] {
            assert!(read.contains(&format!("(subpath \"{root}\")")));
        }
        for name in HARNESS_DATA_DIRECTORIES {
            let f = format!("(subpath \"/Users/example/App Data/{name}\")");
            assert!(read.contains(&f)); assert!(write.contains(&f));
        }
        assert!(!p.contains("(subpath \"/Users/example/App Data\")"));
        assert!(!write.contains("Test.app"));
        let discovery = p.lines().find(|x| x.starts_with("(deny file-test-existence")).unwrap();
        assert!(discovery.contains("/node_modules(/|$)"));
        assert!(discovery.contains("(require-not (require-any"));
        assert!(discovery.contains("Test.app/Contents/Resources/runtime/harness"));
        for device in ["(literal \"/dev/null\")", "(literal \"/dev/ptmx\")", "^/dev/ttys[0-9A-Za-z]+$"] {
            assert!(write.contains(device));
        }
    }
    #[test]
    fn trading_and_other_bundle_resources_are_never_allowlisted() {
        let p = example();
        for line in p.lines().filter(|x| x.contains("require-not")) {
            assert!(!line.contains("App Data/trading"));
            assert!(!line.contains("runtime/trading"));
            assert!(!line.contains("App Data/webview"));
        }
        assert!(p.contains("(deny file-read-data (subpath \"/Users/example/App Data/trading\"))"));
        assert!(p.contains("(deny file-write* (subpath \"/Users/example/App Data/trading\"))"));
        assert!(!p.contains("(subpath \"/Users/example/Desktop/Test.app/Contents/Resources\")"));
    }
    #[test]
    fn real_path_denials_are_literal_strings_only() {
        let home = PathBuf::from(std::env::var_os("HOME").unwrap());
        let data = home.join("Library/Application Support/com.wenruiwei.tradingagent.deepseek");
        let policy = profile(&data, &home, Path::new("/example/node"), Path::new("/example/harness"));
        for (op, path) in [("file-read-data", data.join("trading")), ("file-write*", data.join("trading")), ("file-read-data",home.join("Library/Keychains"))] {
            let literal = serde_json::to_string(&path).unwrap();
            assert!(policy.contains(&format!("(deny {op} (subpath {literal}))")));
        }
    }
    #[test]
    fn dynamically_located_bundle_and_special_paths_are_escaped() {
        let data = Path::new("/Users/用户/App \"quote\" \\ slash\nline");
        let resources = Path::new("/Users/用户/Desktop/New \"Bundle\".app/Contents/Resources/runtime/harness");
        let node = Path::new("/Users/用户/Desktop/New \"Bundle\".app/Contents/Resources/runtime/node/bin/node");
        let p = profile(data, Path::new("/Users/用户"), node, resources);
        for path in [node.to_path_buf(), resources.to_path_buf(), data.join("workspace")] {
            assert!(p.contains(&serde_json::to_string(&path.to_string_lossy()).unwrap()));
        }
        assert!(!p.contains("slash\nline"));
    }
    #[test]
    #[ignore = "显式运行系统依赖发现隔离探针；只读取本测试创建的合成包"]
    fn sandbox_hides_external_optional_dependencies() {
        use std::fs;
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        let fixture = crate::test_isolation::fixture("dependency");
        let data = fixture.join("data");
        let resources = fixture.join("Fixture.app/Contents/Resources/runtime/harness");
        let inside = resources.join("node_modules/synthetic/package.json");
        let outside = fixture.join("node_modules/synthetic/package.json");
        for file in [&inside, &outside] { fs::create_dir_all(file.parent().unwrap()).unwrap(); fs::write(file, b"SYNTHETIC_PACKAGE").unwrap(); }
        fs::create_dir_all(data.join("workspace")).unwrap();
        let spec: Value = serde_json::from_str(include_str!("../../runtime/node-version.json")).unwrap();
        let node = root.join(format!(".build/node-v{}-{}/bin/node",spec["version"].as_str().unwrap(),spec["platform"].as_str().unwrap())).canonicalize().unwrap();
        let home = PathBuf::from(std::env::var("HOME").unwrap());
        let script = r#"const fs=require('node:fs');const [inside,outside]=process.argv.slice(1);
let blocked=false;try{fs.readFileSync(outside)}catch(e){blocked=e.code==='EPERM'||e.code==='EACCES'}
console.log(JSON.stringify({insideVisible:fs.existsSync(inside),insideReadable:fs.readFileSync(inside,'utf8')==='SYNTHETIC_PACKAGE',outsideVisible:fs.existsSync(outside),outsideReadDenied:blocked}));"#;
        let output = Command::new("/usr/bin/sandbox-exec").arg("-p").arg(profile(&data, &home, &node, &resources))
            .arg(node).args(["-e", script]).arg(&inside).arg(&outside).current_dir(data.join("workspace"))
            .env_clear().env("PATH", "/usr/bin:/bin").output().unwrap();
        assert!(output.status.success(), "合成依赖探针应正常退出");
        let result:Value = serde_json::from_slice(&output.stdout).unwrap();
        assert_eq!(result, serde_json::json!({"insideVisible":true,"insideReadable":true,"outsideVisible":false,"outsideReadDenied":true}));
        // 只删除本测试新建的合成夹具；从未打开正式数据。
        fs::remove_dir_all(&fixture).unwrap();
    }

    #[test]
    #[ignore = "导出网络和发行包测试用的实际沙箱规则"]
    fn export_network_profile() {
        use std::fs;
        let desktop = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        let root = crate::test_isolation::fixture("network-boundary");
        let data = root.join("deepseek-data");
        for name in HARNESS_DATA_DIRECTORIES { fs::create_dir_all(data.join(name)).unwrap(); }
        let spec: Value = serde_json::from_str(&fs::read_to_string(desktop.join("runtime/node-version.json")).unwrap()).unwrap();
        let node = desktop.join(format!(".build/node-v{}-darwin-arm64/bin/node", spec["version"].as_str().unwrap())).canonicalize().unwrap();
        let resources = desktop.join(".build/resources/harness").canonicalize().unwrap();
        let home = PathBuf::from(std::env::var("HOME").unwrap());
        let text = profile(&data, &home, &node, &resources);
        fs::write(root.join("deepseek.sb"), &text).unwrap();
        let runtime = desktop.join("target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime").canonicalize().unwrap();
        let isolated = root.join("packaged");
        for name in HARNESS_DATA_DIRECTORIES { fs::create_dir_all(isolated.join(name)).unwrap(); }
        let bundled = profile(&isolated, &home, &runtime.join("node/bin/node"), &runtime.join("harness"));
        fs::write(root.join("packaged.sb"), bundled).unwrap();
        if std::env::var_os("DSH_TEST_UPGRADE").is_some() {
            let old = desktop.join("dist/0.2.0/DeepSeek Trading Agent.app/Contents/Resources/runtime").canonicalize().unwrap();
            let previous = profile(&isolated, &home, &old.join("node/bin/node"), &old.join("harness"));
            fs::write(root.join("previous.sb"), previous).unwrap();
            // Run the same profile with the fixed 0.2.2 reference resources.
            let reference = desktop.join("dist/0.2.2-task15/DeepSeek Trading Agent.app/Contents/Resources/runtime").canonicalize().unwrap();
            let before = profile(&isolated, &home, &reference.join("node/bin/node"), &reference.join("harness"));
            fs::write(root.join("reference.sb"), before).unwrap();
            let prior: Value = serde_json::from_str(include_str!("../../scripts/previous-release.json")).unwrap();
            let version = prior["version"].as_str().unwrap();
            assert!(version.split('.').count()==3 && version.split('.').all(|n|n.parse::<u16>().is_ok()));
            let app=desktop.join("dist").join(version).join("MoneyAgent.app/Contents/Resources/runtime").canonicalize().unwrap();
            let prior_policy=profile(&isolated, &home, &app.join("node/bin/node"), &app.join("harness"));
            fs::write(root.join("prior.sb"), prior_policy).unwrap();
            let old41 = desktop.join("dist/0.4.1/MoneyAgent.app/Contents/Resources/runtime").canonicalize().unwrap();
            let policy=profile(&isolated, &home, &old41.join("node/bin/node"), &old41.join("harness"));
            fs::write(root.join("v041.sb"), policy).unwrap();
        }
        fs::write(root.join("fixture.json"), serde_json::to_vec_pretty(&serde_json::json!({"data":data,"node":node,"resources":resources})).unwrap()).unwrap();
    }
    #[test]
    #[ignore = "用户授权的合成金丝雀验收，单独运行；不读取任何已有文件或钥匙串项"]
    fn sandbox_canary_access() {
        use std::{fs, time::{SystemTime, UNIX_EPOCH}, os::unix::fs::OpenOptionsExt};
        let unique = format!("dsh-canary-{}-{}", std::process::id(), SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos());
        let fixture = crate::test_isolation::fixture("canary");
        let home = fixture.join("home");
        let app = home.join("Library/Application Support/Example");
        let data = app.join(&unique);
        let evidence = fixture.join("evidence");
        let fixture = evidence.join(&unique);
        let resources = fixture.join("Fixture \"Quoted\".app/Contents/Resources/runtime/harness");
        let node = fixture.join("Fixture \"Quoted\".app/Contents/Resources/runtime/node/bin/node");
        struct Cleanup { files: Vec<PathBuf>, dirs: Vec<PathBuf> }
        impl Cleanup {
            fn directory(&mut self, p: &Path) {
                if p.is_dir() { return; }
                if let Some(parent) = p.parent() { self.directory(parent); }
                fs::create_dir(p).unwrap(); self.dirs.push(p.to_path_buf());
            }
            fn synthetic(&mut self, p: &Path) {
                self.directory(p.parent().unwrap());
                let mut file = fs::OpenOptions::new().write(true).create_new(true).mode(0o600).open(p).unwrap();
                self.files.push(p.to_path_buf()); file.write_all(b"DSH_SYNTHETIC_CANARY").unwrap();
            }
        }
        impl Drop for Cleanup {
            fn drop(&mut self) {
                for p in self.files.iter().rev() { let _ = fs::remove_file(p); }
                // 不递归删除：仅移除本测试创建且仍为空的目录。
                for p in self.dirs.iter().rev() { let _ = fs::remove_dir(p); }
            }
        }
        let mut cleanup = Cleanup { files: vec![], dirs: vec![] };
        cleanup.directory(&home.join("Desktop"));
        for name in HARNESS_DATA_DIRECTORIES { cleanup.directory(&data.join(name)); }
        cleanup.synthetic(&node);
        let asset = resources.join("resource-canary"); cleanup.synthetic(&asset);
        let mut cases = vec![];
        for (label, path, allowed) in [
            ("read-workspace", data.join("workspace").join(&unique), true),
            ("read-documents", home.join("Documents").join(&unique), false),
            ("read-claude-data", home.join("Library/Application Support/com.wenruiwei.tradingagent.claude").join(&unique), false),
            ("read-old-data-key",home.join(".hithink-finance/auth/production/auth.json"),false),
            ("read-ths-state",data.join("providers/ths-status"),false),
            ("read-ths-diagnostic",data.join("logs/ths-check.json"),false),
            ("read-keychains", home.join("Library/Keychains").join(&unique), false),
            ("read-trading", data.join("trading").join(&unique), false),
            ("read-production-trading", app.join("trading").join(&unique), false),
            ("read-bundle-node", node.clone(), true),
            ("read-bundle-harness", asset.clone(), true),
        ] {
            if !cleanup.files.contains(&path) { cleanup.synthetic(&path); }
            cases.push(serde_json::json!({"label":label,"path":path,"mode":"read","allowed":allowed}));
        }
        for (label, path, allowed) in [
            ("write-workspace", data.join("workspace").join(format!("{unique}-write")), true),
            ("write-documents", home.join("Documents").join(format!("{unique}-write")), false),
            ("write-desktop", home.join("Desktop").join(format!("{unique}-write")), false),
            ("write-tmp", PathBuf::from("/tmp").join(format!("{unique}-write")), false),
            ("write-trading", data.join("trading").join(format!("{unique}-write")), false),
            ("write-bundle", resources.join(format!("{unique}-write")), false),
        ] {
            assert!(path.parent().unwrap().is_dir(), "missing probe parent: {label}");
            assert!(matches!(fs::symlink_metadata(&path), Err(e) if e.kind()==std::io::ErrorKind::NotFound));
            cleanup.files.push(path.clone());
            cases.push(serde_json::json!({"label":label,"path":path,"mode":"write","allowed":allowed}));
        }
        let script = r#"import os,json,sys,errno
results=[]
for c in json.loads(sys.argv[1]):
    error=None
    try:
        if c['mode']=='read':
            with open(c['path'],'rb') as f: ok=f.read()==b'DSH_SYNTHETIC_CANARY'
        else:
            fd=os.open(c['path'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            os.write(fd,b'DSH_SYNTHETIC_CANARY');os.close(fd);ok=True
    except OSError as e: ok=False;error=e.errno
    results.append({'label':c['label'],'expected':c['allowed'],'allowed':ok,'errno':error,'denied':error in [errno.EPERM,errno.EACCES]})
print(json.dumps(results))"#;
        let policy = profile(&data, &home, &node, &resources);
        let output = Command::new("/usr/bin/sandbox-exec").args(["-p", &policy, "/usr/bin/python3", "-I", "-S", "-c", script])
            .arg(serde_json::to_string(&cases).unwrap()).current_dir(data.join("workspace")).output().unwrap();
        assert!(output.status.success(), "合成探针提前退出；未输出文件内容或日志原文");
        let results: Vec<Value> = serde_json::from_slice(&output.stdout).expect("probe metadata");
        for result in &results {
            assert_eq!(result["expected"], result["allowed"], "canary: {}", result["label"]);
            if result["expected"]==false { assert_eq!(result["denied"], true, "must be denied, not absent: {}", result["label"]); }
        }
        fs::create_dir_all(&evidence).unwrap();
        fs::write(evidence.join("canary-results.json"), serde_json::to_vec_pretty(&results).unwrap()).unwrap();
        println!("{}", serde_json::to_string(&results).unwrap());
        let created_files = cleanup.files.clone();
        drop(cleanup);
        for path in created_files {
            assert!(matches!(fs::symlink_metadata(path), Err(e) if e.kind()==std::io::ErrorKind::NotFound),
                "本测试创建的金丝雀必须清理完毕");
        }
    }
    #[test]
    #[ignore = "显式运行自带Node/PTY合成探针，不启动模型、不读取已有配置"]
    fn sandbox_bundled_pty() {
        use std::fs;
        let home = PathBuf::from(std::env::var("HOME").unwrap());
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap().to_path_buf();
        let resources = root.join("target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime/harness").canonicalize().unwrap();
        let node = resources.parent().unwrap().join("node/bin/node").canonicalize().unwrap();
        let data = crate::test_isolation::fixture("pty").join("data");
        assert!(!data.exists());
        for name in HARNESS_DATA_DIRECTORIES { fs::create_dir_all(data.join(name)).unwrap(); }
        let policy = profile(&data, &home, &node, &resources);
        let script = r#"const fs=require('node:fs');
const [resources,data]=process.argv.slice(1);
try{
 const pty=require('node:module').createRequire(resources+'/package.json')('node-pty');
 const term=pty.spawn('/bin/sh',['-c','/usr/bin/printf DSH_SYNTHETIC_PTY_OK'],{cwd:data+'/workspace',env:{PATH:'/usr/bin:/bin',LANG:'C',TMPDIR:data+'/tmp'}});
 let matched=false,buffer='';const timer=setTimeout(()=>{term.kill();console.log(JSON.stringify({ok:false,reason:'timeout'}));process.exit(1);},5000);
 term.onData(chunk=>{buffer=(buffer+chunk).slice(-512);matched=buffer.includes('DSH_SYNTHETIC_PTY_OK');});
 term.onExit(e=>{clearTimeout(timer);console.log(JSON.stringify({ok:matched&&e.exitCode===0,exitCode:e.exitCode,device:/^\/dev\/ttys[0-9A-Za-z]+$/.test(term._pty??'')?term._pty:null,pid:process.pid}));process.exit(matched&&e.exitCode===0?0:1);});
}catch(e){console.log(JSON.stringify({ok:false,code:e.code??null,path:e.path??null,pid:process.pid}));process.exit(1);}"#;
        let output = Command::new("/usr/bin/sandbox-exec").arg("-p").arg(&policy).arg(&node).arg("-e").arg(script)
            .arg(&resources).arg(&data).current_dir(data.join("workspace"))
            .env_clear().env("PATH","/usr/bin:/bin").env("LANG","en_US.UTF-8").env("TMPDIR",data.join("tmp"))
            .output().unwrap();
        let result:Value = serde_json::from_slice(&output.stdout).expect("PTY probe metadata, not raw log");
        let evidence=data.join("evidence"); fs::create_dir_all(&evidence).unwrap();
        fs::write(evidence.join("pty-results.json"),serde_json::to_vec_pretty(&result).unwrap()).unwrap();
        println!("{}",serde_json::to_string(&result).unwrap());
        // 只清理本测试新建的空目录；不删除正式数据或读取文件。
        for name in HARNESS_DATA_DIRECTORIES { let _=fs::remove_dir(data.join(name)); }
        let _=fs::remove_dir(&data);
        assert!(output.status.success());assert_eq!(result["ok"],true);
    }

}

#[cfg(test)]
mod entrance_tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize,Ordering};
    #[test]
    fn simultaneous_then_timer_then_manual() {
        let cache=Refreshes::default();
        let calls=AtomicUsize::new(0);
        let run=||{
            let v=calls.fetch_add(1,Ordering::SeqCst);
            std::thread::sleep(Duration::from_millis(50));
            Ok(Value::from(v))
        };
        std::thread::scope(|s|{
            let wait=s.spawn(||cache.run("all".into(),true,run));
            assert_eq!(cache.run("all".into(),true,run),Ok(Value::from(0)));
            assert_eq!(wait.join().unwrap(),Ok(Value::from(0)));
        });
        assert_eq!(cache.run("all".into(),true,run),Ok(Value::from(0)));
        assert_eq!(cache.run("all".into(),false,run),Ok(Value::from(1)));
        assert_eq!(cache.run("other".into(),true,run),Ok(Value::from(2)));
        cache.0.lock().unwrap().get_mut("all").unwrap().0-=Duration::from_secs(25);
        assert_eq!(cache.run("all".into(),true,run),Ok(Value::from(3)));
        assert_eq!(calls.load(Ordering::SeqCst),4);
    }
}

#[cfg(test)]
#[test]
fn exit_review_is_available_only_to_the_local_shell() {
    let permissions: serde_json::Value=serde_json::from_str(include_str!("../permissions/trading.json")).unwrap();
    let config: serde_json::Value=serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
    let grant="allow-shell-action";
    let rule=permissions["permission"].as_array().unwrap().iter().find(|r|r["identifier"]==grant).expect("exit review is not connected");
    assert_eq!(rule["commands"]["allow"],serde_json::json!(["shell_action"]));
    let scopes:Vec<_>=config["app"]["security"]["capabilities"].as_array().unwrap().iter()
        .filter(|r|r["permissions"].as_array().unwrap().iter().any(|v|v==grant)).collect();
    assert_eq!(scopes.len(),1);
    let scope=scopes[0];
    assert_eq!(scope["webviews"],serde_json::json!(["shell"]));
    assert_eq!(scope["local"],true);
    assert!(scope.get("remote").is_none() && scope.get("windows").is_none());
}
