use std::{collections::HashMap, io::{BufRead,BufReader,Write},path::{Path,PathBuf},process::{Child,ChildStdin,Command,Stdio},os::unix::process::CommandExt,sync::{Arc,Mutex,mpsc},time::Duration};
use serde_json::Value;
use tauri::{Manager,Webview};

pub struct Broker {
    child:Mutex<Option<Child>>, stdin:Mutex<Option<ChildStdin>>,
    pending:Mutex<HashMap<String,mpsc::Sender<Value>>>,
}
impl Broker {
    pub fn start(resources:&Path,data:&Path)->Result<Arc<Self>,String>{
        let node=resources.join("runtime/node/bin/node");
        let package=resources.join("runtime/trading/node_modules/@trading-agent/trading-core/dist");
        let mut entry=package.join("broker.mjs");
        #[cfg(feature="m1-test")]
        if let Some(value)=std::env::args().find_map(|s|s.strip_prefix("--m1-test-broker=").map(str::to_owned)){entry=PathBuf::from(value);}
        let mut child=Command::new(node).arg(entry).arg(data).arg("com.wenruiwei.tradingagent.deepseek").arg(package.join("exchange-helper"))
            .env_clear().env("PATH","/usr/bin:/bin").env("LANG","zh_CN.UTF-8").env("TMPDIR",data.join("tmp"))
            .current_dir(data.join("workspace")).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).process_group(0)
            .spawn().map_err(|_|"无法启动交易所只读服务".to_string())?;
        let input=child.stdin.take();let output=child.stdout.take().ok_or("连接服务管道不可用")?;
        let broker=Arc::new(Self{child:Mutex::new(Some(child)),stdin:Mutex::new(input),pending:Mutex::new(HashMap::new())});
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
    fn request(&self,request:Value)->Result<Value,String>{
        let id=request.get("id").and_then(Value::as_str).ok_or("请求无效")?.to_owned();
        if id.len()!=36 || !id.bytes().all(|x|x.is_ascii_hexdigit()||x==b'-'){return Err("请求无效".into());}
        let method=request.get("method").and_then(Value::as_str).ok_or("操作无效")?;
        if !["view","validate","save","cancel","disconnect","refresh","appearance"].contains(&method){return Err("不接受此连接操作".into());}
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
fn local(webview:&Webview)->Result<(),String>{
    let url=webview.url().map_err(|_|"页面身份无效")?;
    let allowed=webview.label()=="shell" || cfg!(feature="m1-test")&&webview.label()=="automation";
    if !allowed || url.scheme()!="tauri" || url.host_str()!=Some("localhost"){return Err("此页面不能访问交易所服务".into());}
    Ok(())
}
#[tauri::command]
pub async fn trading(webview:Webview,request:Value,state:tauri::State<'_,Arc<Broker>>)->Result<Value,String>{
    local(&webview)?;let broker=state.inner().clone();
    tauri::async_runtime::spawn_blocking(move||broker.request(request)).await.map_err(|_|"连接服务异常")?
}
#[tauri::command]
pub fn agent_layout(webview:Webview,visible:bool)->Result<(),String>{
    local(&webview)?;let app=webview.app_handle();
    if let Some(state)=app.try_state::<Arc<crate::DesktopState>>(){state.agent_visible.store(visible,std::sync::atomic::Ordering::SeqCst);}
    if let Some(fallback)=app.get_webview_window("harness-window"){if visible{let _=fallback.show();}else{let _=fallback.hide();}}
    if let Some(agent)=app.get_webview("agent"){if visible{agent.show()}else{agent.hide()}.map_err(|_|"无法切换Agent页面")?;}
    Ok(())
}
#[tauri::command]
pub fn open_guide(webview:Webview,url:String)->Result<(),String>{
    local(&webview)?;
    if !["https://testnet.binance.vision/","https://demo.binance.com/","https://www.binance.com/en/my/settings/api-management","https://www.okx.com/docs-v5/en/#overview-demo-trading-services","https://www.okx.com/account/my-api"].contains(&url.as_str()){return Err("地址不受支持".into());}
    Command::new("/usr/bin/open").arg(url).spawn().map_err(|_|"无法打开说明")?;Ok(())
}
pub fn profile(data:&Path,home:&Path)->String{
    let literal=|p:&Path|serde_json::to_string(&p.to_string_lossy()).unwrap();
    let names=serde_json::to_string("^com\\.apple\\.(security|secd|SecurityServer|taskgated)").unwrap();
    format!("(version 1)\n(allow default)\n(deny mach-lookup (global-name-regex {names}))\n(deny mach-priv-task-port)\n(deny appleevent-send)\n(deny file-read-data (subpath {}))\n(deny file-write* (subpath {}))\n(deny file-read-data (subpath {}))",literal(&data.join("trading")),literal(&data.join("trading")),literal(&home.join("Library/Keychains")))
}
pub fn resize(app:&tauri::AppHandle){
    if let (Some(window),Some(agent))=(app.get_window("shell"),app.get_webview("agent")){
        if let (Ok(size),Ok(scale))=(window.inner_size(),window.scale_factor()){
            let size=size.to_logical::<f64>(scale);
            let _=agent.set_position(tauri::LogicalPosition::new(56.0,36.0));
            let _=agent.set_size(tauri::LogicalSize::new((size.width-56.0).max(1.0),(size.height-36.0).max(1.0)));
        }
    }
}
pub fn ready(app:&tauri::AppHandle){if let Some(shell)=app.get_webview("shell"){let _=shell.eval("window.agentStatus?.('ready')");}}

#[cfg(feature="m1-test")]
#[tauri::command]
pub fn test_agent_status(webview:Webview)->Result<Value,String>{
    local(&webview)?; let app=webview.app_handle(); let state=app.state::<Arc<crate::DesktopState>>();
    let agent=app.get_webview("agent");
    Ok(serde_json::json!({"embedded":agent.is_some(),"ready":state.agent_ready.load(std::sync::atomic::Ordering::SeqCst),
        "credentialAccessDenied":agent.as_ref().map(|a|local(a).is_err()).unwrap_or(false),
        "loopback":agent.as_ref().and_then(|a|a.url().ok()).map(|u|u.scheme()=="http"&&u.host_str()==Some("127.0.0.1")).unwrap_or(false)}))
}
