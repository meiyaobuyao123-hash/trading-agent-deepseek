mod trading;
mod execution;
mod license;
mod updater;
mod market;
mod portal;
mod links;
mod notifications;
#[cfg(feature="m1-test")]
mod portal_test;
#[cfg(any(test, feature="m1-test"))]
mod test_isolation;
use serde::Deserialize;
use std::{
    collections::HashSet,
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    net::{SocketAddr, TcpStream},
    os::{fd::AsRawFd, unix::{fs::{OpenOptionsExt, PermissionsExt}, process::CommandExt}},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{Arc, Mutex, atomic::{AtomicBool, AtomicU16, Ordering}},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use tauri::{Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WebviewBuilder};

struct DesktopState {
    child: Mutex<Option<Child>>,
    data_market: Mutex<Option<market::Channel>>,
    public_market: Mutex<Option<market::Channel>>,
    stopping: AtomicBool,
    retry: AtomicBool,
    viewing_records: AtomicBool,
    port: AtomicU16,
    error: Mutex<Option<(String, String)>>,
    bootstrap_url: Mutex<Option<Url>>,
    bootstrap_retried: AtomicBool,
    agent_visible: AtomicBool,
    agent_ready: AtomicBool,
    // 保持操作系统锁，第二个实例不创建窗口或启动 Harness。
    _instance_lock: File,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Descriptor {
    launch_id: String,
    pid: u32,
    port: u16,
    origin: String,
    launch_url: String,
    node: String,
    node_version: String,
    workspace: String,
}

fn private_directory(path: &Path) -> Result<(), String> {
    fs::create_dir_all(path).map_err(|e| e.to_string())?;
    fs::set_permissions(path, fs::Permissions::from_mode(0o700)).map_err(|e| e.to_string())
}

fn instance_lock(data: &Path) -> Result<Option<File>, String> {
    let file = OpenOptions::new().create(true).truncate(false).read(true).write(true)
        .mode(0o600).open(data.join("instance.lock")).map_err(|e| e.to_string())?;
    if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0 {
        return Ok(Some(file));
    }
    let error = std::io::Error::last_os_error();
    if error.kind() == std::io::ErrorKind::WouldBlock { Ok(None) } else { Err(error.to_string()) }
}

fn descendants(root: u32) -> Vec<i32> {
    let Ok(output) = Command::new("/bin/ps").args(["-axo", "pid=,ppid="]).output() else { return vec![]; };
    let rows: Vec<(i32, i32)> = String::from_utf8_lossy(&output.stdout).lines().filter_map(|line| {
        let mut fields = line.split_whitespace();
        Some((fields.next()?.parse().ok()?, fields.next()?.parse().ok()?))
    }).collect();
    let mut known = HashSet::from([root as i32]);
    loop {
        let old_len = known.len();
        for (pid, parent) in &rows {
            if known.contains(parent) { known.insert(*pid); }
        }
        if known.len() == old_len { break; }
    }
    known.remove(&(root as i32));
    known.into_iter().collect()
}

fn terminate_tree(mut child: Child) {
    let pid = child.id() as i32;
    let children = descendants(child.id());
    // 先快照后代，覆盖 PTY 等创建独立进程组的后代。
    unsafe {
        libc::kill(-pid, libc::SIGTERM);
        for descendant in &children { libc::kill(*descendant, libc::SIGTERM); }
    }
    let deadline = Instant::now() + Duration::from_secs(3);
    while Instant::now() < deadline {
        let parent_done = child.try_wait().ok().flatten().is_some();
        let descendants_done = children.iter().all(|pid| unsafe { libc::kill(*pid, 0) != 0 });
        if parent_done && descendants_done { return; }
        thread::sleep(Duration::from_millis(50));
    }
    // 只对本应用创建的组和退出前快照中的子进程做最后清理。
    unsafe {
        libc::kill(-pid, libc::SIGKILL);
        for descendant in children { libc::kill(descendant, libc::SIGKILL); }
    }
    let _ = child.wait();
}

fn stop(state: &DesktopState) {
    state.stopping.store(true, Ordering::SeqCst);
    if let Some(child) = state.child.lock().unwrap().take() { terminate_tree(child); }
    drop(state.public_market.lock().unwrap().take());drop(state.data_market.lock().unwrap().take());
}

fn show_error(app: &tauri::AppHandle, message: &str, log: &Path) {
    if let Some(state) = app.try_state::<Arc<DesktopState>>() {
        *state.error.lock().unwrap() = Some((message.to_owned(), log.display().to_string()));
    }
    if let Some(shell) = app.get_webview("shell") {
        let message=serde_json::to_string(message).unwrap_or_default();
        let log=serde_json::to_string(&log.display().to_string()).unwrap_or_default();
        let _=shell.eval(format!("window.showStartupError?.({message},{log})"));
    }
}

fn validate_descriptor(descriptor: &Descriptor, launch_id: &str, pid: u32, node: &Path, workspace: &Path) -> Result<Url, String> {
    let url = Url::parse(&descriptor.launch_url).map_err(|e| e.to_string())?;
    let expected_origin = format!("http://127.0.0.1:{}", descriptor.port);
    let node_spec: serde_json::Value = serde_json::from_str(include_str!("../../runtime/node-version.json")).map_err(|e| e.to_string())?;
    let expected_version = format!("v{}", node_spec["version"].as_str().ok_or("缺少 Node 版本")?);
    if descriptor.launch_id != launch_id || descriptor.pid != pid || descriptor.port == 0
        || descriptor.origin.trim_end_matches('/') != expected_origin
        || url.scheme() != "http" || url.host_str() != Some("127.0.0.1")
        || url.port() != Some(descriptor.port) || url.path() != "/"
        || url.query_pairs().filter(|(key, value)| key == "token" && !value.is_empty()).count() != 1
        || Path::new(&descriptor.node) != node || Path::new(&descriptor.workspace) != workspace
        || descriptor.node_version != expected_version
    { return Err("Harness 启动描述不符合预期，未打开页面".into()); }
    Ok(url)
}

// 查询认证入口；官方使用 303（亦兼容 302），合法 Cookie 表明认证入口就绪。
// 不读取凭据文件，也不从日志提取端口或令牌。
fn http_ready(url: &Url) -> bool {
    let Some(port) = url.port() else { return false; };
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(500)) else { return false; };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
    let request = format!("GET /?{} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n", url.query().unwrap_or(""));
    if stream.write_all(request.as_bytes()).is_err() { return false; }
    let mut bytes = Vec::new();
    if stream.take(32768).read_to_end(&mut bytes).is_err() { return false; }
    valid_auth_response(&String::from_utf8_lossy(&bytes))
}

fn valid_auth_response(response: &str) -> bool {
    let response = response.to_ascii_lowercase();
    (response.starts_with("http/1.1 303") || response.starts_with("http/1.1 302"))
        && response.contains("\r\nset-cookie:") && response.contains("\r\nlocation: ./")
}

fn launch(app: tauri::AppHandle, state: Arc<DesktopState>, data: PathBuf, resources: PathBuf) -> Result<(), String> {
    let launch_id = format!("{}-{}", std::process::id(), SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos());
    let logs = data.join("logs");
    let log_path = logs.join(format!("harness-{launch_id}.log"));
    let descriptor_path = data.join("runtime").join(format!("launch-{launch_id}.json"));
    let workspace = data.join("workspace");
    let node = resources.join("runtime/node/bin/node").canonicalize().map_err(|e| format!("找不到自带 Node：{e}"))?;
    let harness_resources = resources.join("runtime/harness").canonicalize().map_err(|e| format!("找不到 Harness 资源：{e}"))?;
    let entry = harness_resources.join("desktop-entry.mjs");
    let log = OpenOptions::new().create_new(true).write(true).mode(0o600)
        .open(&log_path).map_err(|e| e.to_string())?;
    let stderr = log.try_clone().map_err(|e| e.to_string())?;
    let mut command = Command::new("/usr/bin/sandbox-exec");
    let policy=trading::profile(&data, &app.path().home_dir().map_err(|_|"找不到用户目录")?, &node, &harness_resources);
    #[cfg(feature="license-qa")]
    let policy=format!("{policy}\n(deny network-outbound (remote ip \"*:*\"))");
    command.arg("-p").arg(policy).arg(&node);
    #[cfg(feature="m1-test")]
    if portal_test::enabled(){
        let mock=data.join(format!("tmp/portal-mock-{launch_id}.mjs"));
        OpenOptions::new().create_new(true).write(true).mode(0o600).open(&mock)
            .and_then(|mut f| f.write_all(include_bytes!("../../scripts/portal-mock.mjs"))).map_err(|_|"替身加载失败")?;
        command.arg("--import").arg(mock);
        fs::write(data.join("runtime/probe.sb"),trading::profile(&data,&app.path().home_dir().map_err(|_|"home")?,&node,&harness_resources)).map_err(|_|"profile")?;
    }
    #[cfg(feature="license-qa")]
    if data.join("gate-local").is_file() {
        let mock=data.join(format!("tmp/trade-mock-{launch_id}.mjs"));
        OpenOptions::new().create_new(true).write(true).mode(0o600).open(&mock)
            .and_then(|mut f| f.write_all(&fs::read(resources.join("qa-chat.mjs"))?)).map_err(|_|"隔离模型加载失败")?;
        command.arg("--import").arg(mock);
    }
    command.arg(entry).current_dir(&workspace).env_clear().env("LANG", "en_US.UTF-8")
        .env("PATH", format!("{}:/usr/bin:/bin:/usr/sbin:/sbin", node.parent().unwrap().display()))
        .env("DSH_DESKTOP_DESCRIPTOR", &descriptor_path).env("DSH_DESKTOP_LAUNCH_ID", &launch_id)
        .stdin(Stdio::null()).stdout(Stdio::from(log)).stderr(Stdio::from(stderr)).process_group(0);
    for (key, directory) in [
        ("DSH_HOME", "harness"), ("DSH_AGENTS_HOME", "agents"),
        ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
        ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
        ("TMPDIR", "tmp"), ("COREPACK_HOME", "cache/corepack"),
        ("npm_config_cache", "cache/npm"),
    ] { command.env(key, data.join(directory)); }
    {
        let mut public=state.public_market.lock().unwrap();
        let mut providers=state.data_market.lock().unwrap();
        if let (Some(m),Some(source))=(public.as_ref(),providers.as_ref()){
            m.reconnect(&mut command).map_err(|_|"无法恢复行情管道")?;
            source.reconnect(&mut command).map_err(|_|"无法恢复数据源管道")?;
        }else{
            let mut market=market::Channel::attach(&mut command).map_err(|_| "无法建立行情管道")?;
            market.strategy_path=Some(data.clone());
            market.summary=Some(app.state::<Arc<trading::Broker>>().inner().clone());
            market.execution=app.try_state::<Arc<execution::Router>>().map(|s|s.inner().clone());
            let mut sources=market::Channel::attach_at(&mut command,Some(data.clone())).map_err(|_| "无法建立数据源管道")?;
            market.connect_quotes(&mut sources).map_err(|_|"盯盘数据通道启动失败")?;
            market.start(&node,&resources).map_err(|_| "无法启动公开行情服务")?;
            sources.start(&node,&resources).map_err(|_|"无法启动数据源服务")?;
            *public=Some(market);
            *providers=Some(sources);
        }
    }
    let child = command.spawn().map_err(|e| format!("无法启动自带 Node：{e}"))?;
    drop(command);
    let pid = child.id();
    {
        let mut slot = state.child.lock().unwrap();
        if state.stopping.load(Ordering::SeqCst) { terminate_tree(child); return Ok(()); }
        *slot = Some(child);
    }
    let deadline = Instant::now() + Duration::from_secs(90);
    let mut loaded = false;
    while Instant::now() < deadline && !state.stopping.load(Ordering::SeqCst) {
        {
            let mut slot = state.child.lock().unwrap();
            if let Some(child) = slot.as_mut() {
                if let Some(status) = child.try_wait().map_err(|e| e.to_string())? {
                    if status.code() == Some(78) {
                        return Err("无法启动凭据服务。harness/.credentials.yaml 可能损坏、不可读或权限过宽。请先备份，再确认只有本人可读写（600），或从可信备份恢复该文件后重试。请勿发送文件内容。".into());
                    }
                    return Err(format!("Harness 提前退出（{status}），日志：{}", log_path.display()));
                }
            } else { return Ok(()); }
        }
        if !license::visible(&license::current()){return Ok(())}
        if let Ok(bytes) = fs::read(&descriptor_path) {
            let descriptor: Descriptor = serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
            let url = validate_descriptor(&descriptor, &launch_id, pid, &node, &workspace)?;
            if http_ready(&url) {
                state.port.store(descriptor.port, Ordering::SeqCst);
                *state.bootstrap_url.lock().unwrap() = Some(url.clone());
                if !state.stopping.load(Ordering::SeqCst) {
                    *state.error.lock().unwrap()=None;
                    app.state::<Arc<portal::Portal>>().start(&app,&resources,&data,descriptor.port);
                    let handle=app.clone(); let next=state.clone();
                    app.run_on_main_thread(move||{ if attach_agent(&handle,next,url).is_err(){show_error(&handle,"无法嵌入Harness，请查看日志",&data_path(&handle).join("logs"));} }).map_err(|_|"无法创建Harness视图")?;
                }
                #[cfg(all(feature="license-qa",not(feature="m1-test")))]
                {
                    static OBSERVE: std::sync::Once=std::sync::Once::new();
                    extern "C" { fn ma_observe_alerts(); }
                    if data.join("gate-local").is_file(){
                        let handle=app.clone();let root=data.clone();let stop=state.clone();
                        let driver=fs::read_to_string(resources.join("qa-driver.js")).map_err(|_|"隔离操作脚本缺失")?;
                        OBSERVE.call_once(||{thread::spawn(move||{
                            for _ in 0..1550{
                                if stop.stopping.load(Ordering::SeqCst){break}
                                thread::sleep(Duration::from_millis(320));
                                let Ok(n)=fs::read_to_string(root.join("gate-step")).unwrap_or_default().parse::<u32>() else{continue};
                                if n==90{handle.exit(0);break}
                                if !(1..=58).contains(&n){continue}
                                if (45..=48).contains(&n) && root.join("gate-notice").is_file(){
                                    extern "C" { fn ma_qa_card(step:i32)->i32; }
                                    let Some(window)=handle.get_window("shell") else{continue};
                                    let dest=root.join("runtime/check-panel");
                                    let _=handle.run_on_main_thread(move||{
                                        if n==45 && window.hide().is_err(){return}
                                        let Ok(visible)=window.is_visible() else{return};
                                        let result=unsafe {ma_qa_card(n as i32)};
                                        if result>=0{let _=fs::write(dest,format!("{n} {visible} {result}"));}
                                    });
                                    if n!=47{continue}
                                }
                                let label=if (20..30).contains(&n){"agent"}else{"shell"};
                                if let Some(page)=handle.get_webview(label){
                                    let _=page.eval(format!("{}({n})",driver));
                                }
                            }
                        });});
                    }else{OBSERVE.call_once(||unsafe{ma_observe_alerts()});}
                    fs::write(data.join("runtime/observed-pids"),format!("{} {}",pid,state.public_market.lock().unwrap().as_ref().and_then(|m|m.test_pid()).unwrap_or(0))).map_err(|_|"QA metadata")?;
                }
                loaded = true;
                break;
            }
        }
        thread::sleep(Duration::from_millis(150));
    }
    if !loaded && !state.stopping.load(Ordering::SeqCst) {
        return Err(format!("等待 Harness HTTP 就绪超时，日志：{}", log_path.display()));
    }
    while !state.stopping.load(Ordering::SeqCst) {
        thread::sleep(Duration::from_millis(500));
        if !license::visible(&license::current()){break;}
        let mut slot = state.child.lock().unwrap();
        if let Some(child) = slot.as_mut() {
            if child.try_wait().map_err(|e| e.to_string())?.is_some() {
                return Err(format!("Harness 服务意外退出，日志：{}", log_path.display()));
            }
        } else { break; }
    }
    Ok(())
}

fn data_path(app:&tauri::AppHandle)->PathBuf {
    #[cfg(feature="license-qa")]
    let path={
        use std::os::unix::fs::MetadataExt;
        assert!(app.config().identifier.ends_with(".licensetest"));
        let p=PathBuf::from(std::env::var_os("MA_ISOLATED_TRIAL").expect("需要独立测试目录"));
        let parent=p.parent().unwrap();
        assert_eq!(parent.parent(), Some(std::path::Path::new("/private/tmp")));
        assert!(parent.file_name().unwrap().to_string_lossy().starts_with("ma12."));
        assert!(parent.join(".moneyagent-local-v2").is_file());
        assert_eq!(p.canonicalize().unwrap(),p);
        assert!(p.file_name().unwrap().to_string_lossy().starts_with("run-"));
        for d in [p.as_path(),parent]{let st=d.metadata().unwrap();assert_eq!(st.uid(),unsafe{libc::geteuid()});assert_eq!(st.mode() & 0o077,0);}
        p
    };
    #[cfg(not(feature="license-qa"))]
    let path=app.path().app_data_dir().unwrap();
    #[cfg(feature="m1-test")]
    {
        assert_eq!(app.config().identifier, test_isolation::ID);
        assert_eq!(app.config().product_name.as_deref(), Some("MoneyAgent Test"));
        assert_eq!(path.file_name().unwrap(), test_isolation::ID);
        return test_isolation::LAUNCH.get().unwrap().data.clone();
    }
    #[cfg(not(feature="m1-test"))]
    { if std::env::args().any(|a|a=="--diagnostic-no-key"){path.join("diagnostics")}else{path} }
}
#[cfg(feature="m1-test")]
static CHAT_FINISHED:std::sync::atomic::AtomicUsize=std::sync::atomic::AtomicUsize::new(0);

fn finished(app:&tauri::AppHandle,label:&str,url:&Url,state:&Arc<DesktopState>){
    if url.scheme()=="http" && url.host_str()==Some("127.0.0.1") && url.port()==Some(state.port.load(Ordering::SeqCst)){
        #[cfg(feature="m1-test")]
        if label=="agent" {CHAT_FINISHED.fetch_add(1,Ordering::SeqCst);}
        if !state.bootstrap_retried.swap(true,Ordering::SeqCst){
            if let (Some(agent),Some(bootstrap))=(app.get_webview(label),state.bootstrap_url.lock().unwrap().as_ref()) {let _=agent.navigate(bootstrap.clone());}
        }else{state.agent_ready.store(true,Ordering::SeqCst);trading::ready(app);}
    }
}
fn attach_agent(app:&tauri::AppHandle,state:Arc<DesktopState>,url:Url)->Result<(),String>{
    let window=app.get_window("shell").ok_or("主窗口已关闭")?;
    let page=state.clone(); let navigation=state.clone();
    let (capture,external)=links::capture();
    let opener=app.clone(); let navigated=app.clone();
    let builder=WebviewBuilder::new("agent",WebviewUrl::External(url.clone())).incognito(true)
        .initialization_script(&capture)
        .on_new_window(move|url,_|links::intercept(opener.clone(),"agent",url))
        .on_navigation(move|u|u.as_str()=="about:blank" || links::navigation(&navigated,"agent",u,navigation.port.load(Ordering::SeqCst),&external))
        .on_page_load(move|view,payload|{if payload.event()==tauri::webview::PageLoadEvent::Finished {finished(view.app_handle(),view.label(),payload.url(),&page);}});
    #[cfg(feature="license-qa")]
    let builder=builder.on_document_title_changed(|view,title|{
        if let Some(code)=title.strip_prefix("qa-step-").and_then(|s|s.parse::<u8>().ok()){
            let dir=data_path(view.app_handle());
            if dir.join("gate-local").is_file(){let _=fs::write(dir.join("runtime/chat-status"),code.to_string());}
        }
    });
    let (position,size)=trading::chat_bounds(&window)?;
    match window.add_child(builder,position,size){
        Ok(agent)=>{trading::resize(app);if !state.agent_visible.load(Ordering::SeqCst){let _=agent.hide();}Ok(())},
        Err(_)=>{
            // 预先评审的备用窗口；仍与shell隔离，不授交易所能力。
            let page=state.clone();let navigation=state.clone();
            let (capture,external)=links::capture();
            let opener=app.clone(); let navigated=app.clone();
            WebviewWindowBuilder::new(app,"harness-window",WebviewUrl::External(url)).title("MoneyAgent")
                .title_bar_style(tauri::TitleBarStyle::Transparent)
                .theme(Some(tauri::Theme::Light)).background_color(tauri::webview::Color(255,255,255,255))
                .inner_size(1180.0,800.0).incognito(true)
                .initialization_script(&capture)
                .on_new_window(move|url,_|links::intercept(opener.clone(),"harness-window",url))
                .on_navigation(move|u|links::navigation(&navigated,"harness-window",u,navigation.port.load(Ordering::SeqCst),&external))
                .on_page_load(move|view,payload|{if payload.event()==tauri::webview::PageLoadEvent::Finished {finished(view.app_handle(),view.label(),payload.url(),&page);}})
                .build().map_err(|_|"备用Harness窗口创建失败")?;
            if let Some(shell)=app.get_webview("shell"){let _=shell.eval("window.agentStatus?.('separate')");} Ok(())
        }
    }
}
fn retry_delay(count:usize)->Duration {
    Duration::from_secs(match count {0|1=>2,2=>10,3=>30,_=>60})
}
fn supervise_markets(state:Arc<DesktopState>,resources:PathBuf){
    thread::spawn(move||{
        let node=resources.join("runtime/node/bin/node");
        let mut last=SystemTime::now();
        while !state.stopping.load(Ordering::SeqCst) {
            let now=SystemTime::now();
            let resumed=now.duration_since(last).map_or(true,|elapsed|elapsed>Duration::from_secs(15));
            last=now;
            if let Some(m)=state.data_market.lock().unwrap().as_mut(){m.poll(&node,&resources);}
            if let Some(m)=state.public_market.lock().unwrap().as_mut(){m.poll(&node,&resources);if resumed{m.on_resume();}}
            thread::sleep(Duration::from_millis(500));
        }
    });
}
#[test]
fn bounded_chat_restart(){
    assert_eq!([1,2,3,4,99].map(|i|retry_delay(i).as_secs()),[2,10,30,60,60]);
}
static QUIT_APP:std::sync::OnceLock<tauri::AppHandle>=std::sync::OnceLock::new();
pub static WAITING_FOR_REVIEW:Mutex<Option<Instant>>=Mutex::new(None);
fn review_exit(app:&tauri::AppHandle)->bool {
    #[cfg(feature="license-qa")]
    let _=fs::write(data_path(app).join("runtime/exit-attempt"),if trading::QUIT_REVIEW.load(Ordering::SeqCst){"ready"}else{"early"});
    if !trading::QUIT_REVIEW.load(Ordering::SeqCst)&& !license::visible(&license::current()){return false}
    let Some(view)=app.get_webview("shell") else{return false};
    {
        let mut waiting=WAITING_FOR_REVIEW.lock().unwrap();
        if let Some(since)=*waiting {
            // Only a second explicit request may bypass an unresponsive page.
            return since.elapsed()<Duration::from_secs(10);
        }
        *waiting=Some(Instant::now());
    }
    portal::show(app);
    view.eval("window.dispatchEvent(new Event('ma:quit-review'))").is_ok()
}
extern "C" fn dock_review()->bool { QUIT_APP.get().is_some_and(review_exit) }

fn main() {
    #[cfg(feature="m1-test")]
    if let Err(reason) = test_isolation::prepare() {
        eprintln!("拒绝启动测试版：{reason}");
        std::process::exit(64);
    }
    let builder = tauri::Builder::default();
    #[cfg(feature="m1-test")]
    let builder=builder.plugin(tauri_plugin_wdio::init()).plugin(tauri_plugin_wdio_webdriver::init()).invoke_handler(tauri::generate_handler![trading::trading,trading::agent_layout,trading::shell_action,trading::open_guide,trading::test_agent_status]);
    #[cfg(not(feature="m1-test"))]
    let builder=builder.invoke_handler(tauri::generate_handler![trading::trading,trading::agent_layout,trading::shell_action,trading::open_guide,license::authorization]);
    let app=builder
        .setup(|app| {
            let data = data_path(app.handle()); private_directory(&data)?;
            let Some(lock)=instance_lock(&data)? else{std::process::exit(0);};
            for directory in ["harness","workspace","logs","runtime","agents","config","cache","data","state","tmp","webview"]{private_directory(&data.join(directory))?;}
            let resources=app.path().resource_dir()?;
            #[cfg(feature="m1-test")]
            if std::env::args().any(|arg|arg=="-AppleInterfaceStyle"){
                let trading=data.join("trading");
                private_directory(&trading)?;
                use std::io::Write;
                std::fs::OpenOptions::new().write(true).create_new(true).open(trading.join("connections.json"))?
                    .write_all(br#"{"schemaVersion":1,"connections":[],"settings":{"appearance":"dark"},"snapshots":[]}"#)?;
            }
            #[cfg(not(feature="m1-test"))]
            if let Err(e)=license::invoke(app.handle(),"status",None){license::storage_unavailable();eprintln!("本机授权尚不可用：{e}");}
            app.manage(portal::Portal::new());
            app.manage(trading::Broker::start(&resources,&data)?);
            let state=Arc::new(DesktopState{child:Mutex::new(None),data_market:Mutex::new(None),public_market:Mutex::new(None),stopping:AtomicBool::new(false),retry:AtomicBool::new(false),viewing_records:AtomicBool::new(false),port:AtomicU16::new(0),error:Mutex::new(None),bootstrap_url:Mutex::new(None),bootstrap_retried:AtomicBool::new(false),agent_visible:AtomicBool::new(true),agent_ready:AtomicBool::new(false),_instance_lock:lock});
            app.manage(state.clone());
            if resources.join("runtime/trading/pinned/trade-helper").is_file(){
                let trades=Arc::new(execution::Router::default());
                app.manage(trades.clone());
                trades.watch(resources.clone(),data.clone(),state.clone());
            }
            let large = app.primary_monitor()?.is_some_and(|m| m.scale_factor() >= 1.5);
            let (artwork, size): (&[u8], u32) = if large {(include_bytes!("../../assets/menu@2x.rgba"), 36)} else {(include_bytes!("../../assets/menu.rgba"), 18)};
            tauri::tray::TrayIconBuilder::with_id("moneyagent")
                .icon(tauri::image::Image::new(artwork,size,size))
                .icon_as_template(true)
                .tooltip("MoneyAgent")
                .on_tray_icon_event(|tray, event| {
                    if let tauri::tray::TrayIconEvent::Click {button_state:tauri::tray::MouseButtonState::Up,..} = event {
                        if let Some(shell)=tray.app_handle().get_webview_window("shell") {
                            let _=shell.show(); let _=shell.unminimize(); let _=shell.set_focus();
                        }
                    }
                }).build(app)?;
            portal::start_clock(app.handle().clone(),state.clone());
            let page=state.clone();
            WebviewWindowBuilder::new(app,"shell",WebviewUrl::App("index.html".into()))
                .title_bar_style(tauri::TitleBarStyle::Transparent)
                .theme(Some(tauri::Theme::Light)).background_color(tauri::webview::Color(255,255,255,255))
                .title(format!("MoneyAgent{} {}",if env!("MONEYAGENT_BUNDLE").ends_with(".licensetest"){" 体验版"}else{""},app.package_info().version))
                .inner_size(1240.0,820.0).min_inner_size(900.0,640.0).incognito(true).data_directory(data.join("webview"))
                .on_navigation(|url|url.scheme()=="tauri" && url.host_str()==Some("localhost") || url.as_str()=="about:blank")
                .on_page_load(move|view,payload|{if payload.event()==tauri::webview::PageLoadEvent::Finished {
                    #[cfg(feature="m1-test")]
                    portal_test::SHELL_LOADS.fetch_add(1, Ordering::SeqCst);
                    if page.agent_ready.load(Ordering::SeqCst){let _=view.eval("window.agentStatus?.('ready')");}
                    if let Some((message,log))=page.error.lock().unwrap().as_ref(){let _=view.eval(format!("window.showStartupError?.({},{})",serde_json::to_string(message).unwrap(),serde_json::to_string(log).unwrap()));}
                }}).build()?;
            #[cfg(feature="m1-test")]
            if !portal_test::enabled(){
            WebviewWindowBuilder::new(app,"automation",WebviewUrl::App("index.html".into())).title("DeepSeek M1 自动化测试")
                .title_bar_style(tauri::TitleBarStyle::Transparent)
                .theme(Some(tauri::Theme::Light)).background_color(tauri::webview::Color(255,255,255,255))
                .inner_size(1240.0,820.0).build()?;
            }
            let menu=tauri::menu::Menu::default(app.handle())?;
            // In the pinned Tauri macOS app submenu the last item calls terminate: directly.
            let items=menu.items()?;
            let Some(tauri::menu::MenuItemKind::Submenu(first))=items.first() else{return Err("缺少应用菜单".into())};
            let last=first.items()?.len().checked_sub(1).ok_or("缺少退出菜单")?;
            first.remove_at(last)?;
            first.append(&tauri::menu::MenuItem::with_id(app,"review-quit","退出 MoneyAgent",true,Some("CmdOrCtrl+Q"))?)?;
            let _=QUIT_APP.set(app.handle().clone());
            extern "C" { fn moneyagent_dock_review(callback:extern "C" fn()->bool); }
            unsafe{moneyagent_dock_review(dock_review)}
            let submenu=tauri::menu::SubmenuBuilder::new(app,"页面")
                .item(&tauri::menu::MenuItem::with_id(app,"page-agent","Agent",true,Some("CmdOrCtrl+1"))?)
                .item(&tauri::menu::MenuItem::with_id(app,"page-exchanges","连接",true,Some("CmdOrCtrl+2"))?)
                .item(&tauri::menu::MenuItem::with_id(app,"page-assets","资产",true,Some("CmdOrCtrl+3"))?)
                .item(&tauri::menu::MenuItem::with_id(app,"page-strategies","策略",true,Some("CmdOrCtrl+4"))?)
                .item(&tauri::menu::MenuItem::with_id(app,"page-events","记录",true,Some("CmdOrCtrl+5"))?)
                .item(&tauri::menu::MenuItem::with_id(app,"page-settings","设置",true,Some("CmdOrCtrl+,"))?).build()?;
            menu.append(&submenu)?;
            let links=tauri::menu::SubmenuBuilder::with_id(app,"portal-menu","网页版")
                .item(&tauri::menu::MenuItem::with_id(app,"openBrowser","在浏览器中打开",false,None::<&str>)?)
                .item(&tauri::menu::MenuItem::with_id(app,"openSafari","用 Safari 打开",false,None::<&str>)?).build()?;
            menu.append(&links)?;app.set_menu(menu)?;
            #[cfg(feature="m1-test")]
            if portal_test::enabled(){portal_test::control(app.handle().clone());}
            app.on_menu_event(|app,event|{
                if event.id().as_ref()=="review-quit" {if !review_exit(app){app.exit(0)}return}
                if matches!(event.id().as_ref(),"openBrowser"|"openSafari"){
                    let _=app.state::<Arc<portal::Portal>>().local(event.id().as_ref());return
                }
                let page=match event.id().as_ref(){"page-agent"=>Some("agent"),"page-exchanges"=>Some("exchanges"),"page-assets"=>Some("assets"),"page-strategies"=>Some("strategies"),"page-events"=>Some("events"),"page-settings"=>Some("settings"),_=>None};
                if let (Some(page),Some(shell))=(page,app.get_webview("shell")){let _=shell.eval(format!("window.dispatchEvent(new CustomEvent('trading:navigate',{{detail:{}}}))",serde_json::to_string(page).unwrap()));}
            });
            let handle=app.handle().clone();
            #[cfg(not(feature="m1-test"))]
            license::schedule(handle.clone(),state.clone());
            updater::monitor(handle.clone(),state.clone());
            notifications::start(handle.clone(),state.clone(),data.clone());
            supervise_markets(state.clone(),resources.clone());
            thread::spawn(move||{
                let mut failures=std::collections::VecDeque::new();
                while !state.stopping.load(Ordering::SeqCst){
                    if !license::visible(&license::current()){
                        let mut pipes=Command::new(resources.join("runtime/node/bin/node"));
                        if matches!(license::current()["state"].as_str(),Some("EXPIRED_WINDDOWN"|"WINDDOWN"|"EXPIRED"|"ENDED")){
                            // No Harness on cold expiry. Keep only the simulator available for protective actions.
                            let mut m=match market::Channel::attach(&mut pipes){Ok(m)=>m,Err(_)=>break};
                            m.strategy_path=Some(data.clone());
                            if m.start(&resources.join("runtime/node/bin/node"),&resources).is_err(){break}
                            *state.public_market.lock().unwrap()=Some(m);
                        }
                        let mode=license::current()["state"].clone();
                        while !state.stopping.load(Ordering::SeqCst)&&mode==license::current()["state"]{

                            thread::sleep(Duration::from_millis(250));
                        }
                        drop(state.public_market.lock().unwrap().take());
                        continue
                    }
                    if let Err(error)=launch(handle.clone(),state.clone(),data.clone(),resources.clone()){
                        if state.stopping.load(Ordering::SeqCst){break}
                        let failed=Instant::now();
                        failures.retain(|t:&Instant|t.elapsed()<Duration::from_secs(600));
                        failures.push_back(failed);
                        state.agent_ready.store(false,Ordering::SeqCst);
                        state.bootstrap_retried.store(false,Ordering::SeqCst);
                        *state.bootstrap_url.lock().unwrap()=None;
                        state.port.store(0,Ordering::SeqCst);
                        if let Some(child)=state.child.lock().unwrap().take(){terminate_tree(child);}
                        handle.state::<Arc<portal::Portal>>().stop();
                        if let Some(agent)=handle.get_webview("agent"){let _=agent.close();}
                        if let Some(win)=handle.get_webview_window("harness-window"){let _=win.close();}
                        let running=state.public_market.lock().unwrap().is_some();
                        let status=if failures.len()>=3&&running{"对话服务没有启动，提醒和模拟策略正常运行"}else{"对话暂时不可用，正在重试"};
                        show_error(&handle,&format!("{status}。{error}"),&data.join("logs"));
                        let until=Instant::now()+retry_delay(failures.len());
                        while Instant::now()<until && !state.stopping.load(Ordering::SeqCst)
                            && license::visible(&license::current()) && !state.retry.swap(false,Ordering::SeqCst){
                            thread::sleep(Duration::from_millis(100));
                        }
                        if !license::visible(&license::current()){
                            drop(state.data_market.lock().unwrap().take());
                            drop(state.public_market.lock().unwrap().take());
                        }
                        continue
                    }
                    if !state.stopping.load(Ordering::SeqCst){
                        if let Some(child)=state.child.lock().unwrap().take(){terminate_tree(child);}
                        if let Some(agent)=handle.get_webview("agent"){let _=agent.close();}
                        handle.state::<Arc<portal::Portal>>().stop();
                        state.agent_ready.store(false,Ordering::SeqCst);
                        state.bootstrap_retried.store(false,Ordering::SeqCst);
                        *state.bootstrap_url.lock().unwrap()=None;
                        state.port.store(0,Ordering::SeqCst);
                        // Retain the strategy supervisor while winding down, including during restart.
                        drop(state.data_market.lock().unwrap().take());
                        while !state.stopping.load(Ordering::SeqCst)&&!license::visible(&license::current()){

                            thread::sleep(Duration::from_millis(250));
                        }
                        drop(state.public_market.lock().unwrap().take());drop(state.data_market.lock().unwrap().take());
                    }
                }
            });
            Ok(())
        }).on_window_event(|window,event|{
            if let tauri::WindowEvent::CloseRequested{api,..}=event{
                if window.label()=="shell"{api.prevent_close();let _=window.hide();}
            }
            if matches!(event,tauri::WindowEvent::Resized(_)){trading::resize(window.app_handle());}
        }).build(tauri::generate_context!()).expect("无法初始化桌面应用");
    app.run(|handle,event|{
        if let RunEvent::Opened{ref urls}=event{
            if urls.len()==1 {license::on_link(handle,urls[0].as_str());}
        }
        if matches!(event,RunEvent::Reopen{..}){portal::show(handle);}
        // Only intercept a user quit with active local work. Programmatic exits have a code.
        if let RunEvent::ExitRequested {code:None,ref api,..}=event{
            if review_exit(handle){api.prevent_exit();return}
        }
        if matches!(event,RunEvent::ExitRequested{..}|RunEvent::Exit){if let Some(state)=handle.try_state::<Arc<DesktopState>>(){state.stopping.store(true,Ordering::SeqCst);
            if let Some(gateway)=handle.try_state::<Arc<portal::Portal>>(){gateway.stop();}
            stop(state.inner());
        }if let Some(broker)=handle.try_state::<Arc<trading::Broker>>(){broker.stop();}}});
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "由无真实凭据的隔离测试脚本提供专用合成钥匙串项"]
    fn harness_keychain_isolation() {
        let probe=std::env::var("M1_KEYCHAIN_PROBE").expect("missing synthetic probe");
        let account=std::env::var("M1_KEYCHAIN_ACCOUNT").expect("missing synthetic account");
        let home=PathBuf::from(std::env::var("HOME").unwrap());
        let data=crate::test_isolation::fixture("keychain");
        let output=Command::new("/usr/bin/sandbox-exec").arg("-p").arg(trading::profile(&data, &home, Path::new(&probe), Path::new(&probe).parent().unwrap())).arg(probe).arg("read").arg(account).output().unwrap();
        assert!(output.status.success(),"sandbox probe failed");
        let result:serde_json::Value=serde_json::from_slice(&output.stdout).unwrap();
        assert_eq!(result["ok"],false,"Harness must not access synthetic Keychain item");
    }

    #[test]
    fn official_auth_redirect_is_ready() {
        assert!(valid_auth_response("HTTP/1.1 303 See Other\r\nLocation: ./\r\nSet-Cookie: local-session=example\r\n\r\n"));
        assert!(!valid_auth_response("HTTP/1.1 401 Unauthorized\r\n\r\n"));
        assert!(!valid_auth_response("HTTP/1.1 303 See Other\r\nLocation: https://example.com/\r\nSet-Cookie: local-session=example\r\n\r\n"));
    }

    #[test]
    fn shutdown_releases_owned_process_tree() {
        let mut command = Command::new("/bin/sh");
        command.args(["-c", "/bin/sleep 60 & wait"]).process_group(0);
        let child = command.spawn().unwrap();
        let pid = child.id();
        thread::sleep(Duration::from_millis(100));
        let descendants = descendants(pid);
        assert!(!descendants.is_empty());
        terminate_tree(child);
        thread::sleep(Duration::from_millis(100));
        assert!(unsafe { libc::kill(pid as i32, 0) != 0 });
        for descendant in descendants { assert!(unsafe { libc::kill(descendant, 0) != 0 }); }
    }
}
