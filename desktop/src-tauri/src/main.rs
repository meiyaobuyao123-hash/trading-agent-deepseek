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
use tauri::{Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};

struct DesktopState {
    child: Mutex<Option<Child>>,
    stopping: AtomicBool,
    port: AtomicU16,
    error: Mutex<Option<(String, String)>>,
    bootstrap_url: Mutex<Option<Url>>,
    bootstrap_retried: AtomicBool,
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
}

fn show_error(app: &tauri::AppHandle, message: &str, log: &Path) {
    if let Some(state) = app.try_state::<Arc<DesktopState>>() {
        *state.error.lock().unwrap() = Some((message.to_owned(), log.display().to_string()));
    }
    if let Some(window) = app.get_webview_window("main") {
        // 重新加载本地错误页，并在页面加载完成后显示错误，避免初始文档加载的竞态。
        let _ = window.navigate(Url::parse("tauri://localhost/index.html").unwrap());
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
    let entry = resources.join("runtime/harness/desktop-entry.mjs");
    let log = OpenOptions::new().create_new(true).write(true).mode(0o600)
        .open(&log_path).map_err(|e| e.to_string())?;
    let stderr = log.try_clone().map_err(|e| e.to_string())?;
    let mut command = Command::new(&node);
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
    let child = command.spawn().map_err(|e| format!("无法启动自带 Node：{e}"))?;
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
                    return Err(format!("Harness 提前退出（{status}），日志：{}", log_path.display()));
                }
            } else { return Ok(()); }
        }
        if let Ok(bytes) = fs::read(&descriptor_path) {
            let descriptor: Descriptor = serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
            let url = validate_descriptor(&descriptor, &launch_id, pid, &node, &workspace)?;
            if http_ready(&url) {
                state.port.store(descriptor.port, Ordering::SeqCst);
                *state.bootstrap_url.lock().unwrap() = Some(url.clone());
                if !state.stopping.load(Ordering::SeqCst) {
                    app.get_webview_window("main").ok_or("主窗口已关闭")?.navigate(url).map_err(|e| e.to_string())?;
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
    // WebView 继续存在时检测后端异常退出，避免静默留下失效页面。
    while !state.stopping.load(Ordering::SeqCst) {
        thread::sleep(Duration::from_millis(500));
        let mut slot = state.child.lock().unwrap();
        if let Some(child) = slot.as_mut() {
            if child.try_wait().map_err(|e| e.to_string())?.is_some() {
                return Err(format!("Harness 服务意外退出，日志：{}", log_path.display()));
            }
        } else { break; }
    }
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let data = app.path().app_data_dir()?;
            private_directory(&data)?;
            let Some(lock) = instance_lock(&data)? else { std::process::exit(0); };
            for directory in ["harness", "workspace", "logs", "runtime", "agents", "config", "cache", "data", "state", "tmp", "webview"] {
                private_directory(&data.join(directory))?;
            }
            let resources = app.path().resource_dir()?;
            let state = Arc::new(DesktopState { child: Mutex::new(None), stopping: AtomicBool::new(false), port: AtomicU16::new(0), error: Mutex::new(None), bootstrap_url: Mutex::new(None), bootstrap_retried: AtomicBool::new(false), _instance_lock: lock });
            app.manage(state.clone());
            let navigation_state = state.clone();
            let page_state = state.clone();
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title(app.config().product_name.as_deref().unwrap_or("DeepSeek Harness"))
                .inner_size(1240.0, 820.0).min_inner_size(800.0, 560.0)
                // 浏览器存储只驻留内存；模型和界面设置由 Harness 保存在应用数据目录。
                .incognito(true).data_directory(data.join("webview"))
                .on_page_load(move |window, payload| {
                    if payload.event() == tauri::webview::PageLoadEvent::Finished {
                        // 从 tauri:// 进入 HTTP 时，WebKit 的 Strict Cookie 可能在首个
                        // 跨站重定向链中被排除。成为本机站点后，仅重做一次官方认证跳转。
                        // 不改变 Cookie 属性，不关闭认证，也不读取任何模型凭据。
                        if payload.url().scheme() == "http"
                            && payload.url().host_str() == Some("127.0.0.1")
                            && payload.url().port() == Some(page_state.port.load(Ordering::SeqCst))
                            && !page_state.bootstrap_retried.swap(true, Ordering::SeqCst)
                        {
                            if let Some(url) = page_state.bootstrap_url.lock().unwrap().as_ref() {
                                let _ = window.navigate(url.clone());
                            }
                            return;
                        }
                        if let Some((message, log)) = page_state.error.lock().unwrap().as_ref() {
                            let message = serde_json::to_string(message).unwrap_or_default();
                            let log = serde_json::to_string(log).unwrap_or_default();
                            let _ = window.eval(format!("window.showStartupError?.({message},{log})"));
                        }
                    }
                })
                .on_navigation(move |url| {
                    (url.scheme() == "tauri" && url.host_str() == Some("localhost"))
                        || url.as_str() == "about:blank"
                        || (url.scheme() == "http" && url.host_str() == Some("127.0.0.1")
                            && url.port() == Some(navigation_state.port.load(Ordering::SeqCst)))
                }).build()?;
            let handle = app.handle().clone();
            thread::spawn(move || {
                if let Err(error) = launch(handle.clone(), state.clone(), data.clone(), resources) {
                    if !state.stopping.load(Ordering::SeqCst) {
                        show_error(&handle, &error, &data.join("logs"));
                        if let Some(child) = state.child.lock().unwrap().take() { terminate_tree(child); }
                    }
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::CloseRequested { .. }) { window.app_handle().exit(0); }
        })
        .build(tauri::generate_context!())
        .expect("无法初始化桌面应用");
    app.run(|handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            if let Some(state) = handle.try_state::<Arc<DesktopState>>() { stop(state.inner()); }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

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
