//! Host-owned notification cursor. No credentials, message bodies or identifiers in the cursor.
use super::*;
use serde_json::{json,Value};
#[cfg(not(feature="m1-test"))]
extern "C" {
    fn ma_notify(message:*const std::os::raw::c_char)->i32;
    fn ma_panel(message:*const std::os::raw::c_char,key:*const std::os::raw::c_char,level:i32,sound:i32);
}
use std::sync::OnceLock;
static TARGET:OnceLock<(tauri::AppHandle,Arc<DesktopState>,PathBuf)>=OnceLock::new();
static MODE:Mutex<u64>=Mutex::new(0);

#[no_mangle]
pub extern "C" fn ma_notice_open(key:*const std::os::raw::c_char) {
    if key.is_null(){return}
    let id=unsafe{std::ffi::CStr::from_ptr(key)}.to_string_lossy();
    if let Some((app,_,_))=TARGET.get(){
        if let Some(w)=app.get_window("shell"){
            let _=app.show();let _=w.unminimize();let _=w.show();let _=w.set_focus();
            if let Some(page)=app.get_webview("shell"){let _=page.eval(format!("window.dispatchEvent(new CustomEvent('ma-notice',{{detail:{}}}))",json!(id)));}
        }
    }
}
fn set_mode(mode:u64)->Result<(),String>{
    let mut current=MODE.lock().unwrap();
    let (_,_,path)=TARGET.get().ok_or("提醒尚未就绪")?;
    persist(&path.join("trading/notice-mode"),mode).map_err(|_|"无法保存偏好")?;
    *current=mode;Ok(())
}
pub fn preference(value:&Value)->Result<Value,String>{
    let old=*MODE.lock().unwrap();
    if !value.is_null(){
        let v=value.as_u64().filter(|v|matches!(v,0|1|2|4|5|6)).ok_or("无效的提醒方式")?;
        if v%4==1&&old%4!=1 {
            #[cfg(feature="m1-test")]
            return Err("自动化窗口不申请系统权限".into());
            #[cfg(not(feature="m1-test"))]{
                if !TARGET.get().and_then(|t|t.0.get_window("shell")).is_some_and(|w|w.is_focused().unwrap_or(false)){return Err("请先打开主窗口".into())}
                match unsafe { ma_notify(c"".as_ptr()) }{
                    1=>{},0=>return Err("已在系统设置中关闭".into()),_=>return Err("这个版本不支持".into())
                }
            }
        }
        set_mode(v)?;
    }
    Ok(json!(*MODE.lock().unwrap()))
}
fn critical(body:&str)->bool{
    ["紧急","持仓不一致","强平","授权失效","止损未","止损没有挂","止损失败","连续三次","连续3次"].iter().any(|s|body.contains(s))
}
pub fn send(body:&str)->Result<(),String>{notice("",body)}
pub fn notice(id:&str,body:&str)->Result<(),String>{
    #[cfg(feature="m1-test")]
    {let _=(id,body);return Err("自动化窗口不发送系统通知".into())}
    #[cfg(not(feature="m1-test"))]
    {
        let mode=*MODE.lock().unwrap();
        let urgent=critical(body);
        if !urgent&&mode%4==2{return Ok(())}
        if let Some((app,state,_))=TARGET.get(){
            if !urgent&&state.viewing_records.load(Ordering::SeqCst)&&app.get_window("shell").is_some_and(|w|w.is_focused().unwrap_or(false)&&w.is_visible().unwrap_or(false)&&!w.is_minimized().unwrap_or(true)){return Ok(())}
        }
        let text:String=body.chars().filter(|c| !c.is_control()).take(160).collect();
        let arg=std::ffi::CString::new(text).map_err(|_|"通知格式无效")?;
        let key=std::ffi::CString::new(id).map_err(|_|"提醒编号无效")?;
        if !urgent&&mode%4==1{
            if unsafe{ma_notify(arg.as_ptr())}==1{return Ok(())}
            let _=set_mode(mode&4);
        }
        let level=if urgent{2}else if id.starts_with("order-"){1}else{0};
        unsafe{ma_panel(arg.as_ptr(),key.as_ptr(),level,(urgent||mode<4) as i32)};
        Ok(())
    }
}
fn fresh(events:&[Value],after:u64)->Vec<(u64,&str)>{
    let mut batch:Vec<_>=events.iter().filter_map(|e|{
        let id=e["n"].as_u64()?;
        if id<=after||e["seen"]!=0{return None}
        Some((id,e["msg"].as_str()?))
    }).collect();
    batch.sort_unstable_by_key(|item|item.0);
    batch.dedup_by_key(|item|item.0);
    batch
}
fn persist(path:&Path,id:u64)->std::io::Result<()>{
    let tmp=path.with_extension("next");
    let mut f=OpenOptions::new().create(true).write(true).truncate(true)
      .custom_flags(libc::O_NOFOLLOW).mode(0o600).open(&tmp)?;
    writeln!(f,"{id}")?;
    f.sync_all()?;
    fs::rename(tmp,path)
}
pub fn start(app:tauri::AppHandle,state:Arc<DesktopState>,data:PathBuf){
    if cfg!(feature="m1-test"){return}
    let _=TARGET.set((app.clone(),state.clone(),data.clone()));
    *MODE.lock().unwrap()=fs::read_to_string(data.join("trading/notice-mode")).ok().and_then(|s|s.trim().parse().ok()).filter(|n|matches!(n,0|1|2|4|5|6)).unwrap_or(0);
    thread::spawn(move||{
        let cursor=data.join("trading/last-alert.seq");
        let mut last=fs::read_to_string(&cursor).ok().and_then(|s|s.trim().parse().ok()).unwrap_or(0);
        while !state.stopping.load(Ordering::SeqCst){
            thread::sleep(Duration::from_secs(3));
            if state.stopping.load(Ordering::SeqCst){break}
            let Ok(result)=portal::strategy_action(&app,&json!({"op":"events"})) else{continue};
            let Some(events)=result["events"].as_array() else{continue};
            let reading=state.viewing_records.load(Ordering::SeqCst)&&app.get_window("shell").is_some_and(|w|
               w.is_visible().unwrap_or(false)&&w.is_focused().unwrap_or(false)&&!w.is_minimized().unwrap_or(true));
            let mut blocked=false;
            let now=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_millis() as u64;
            let mut old=0;
            for (id,text) in fresh(events,last){
                let Some(e)=events.iter().find(|e|e["n"]==id) else{continue};
                if now.saturating_sub(e["stamp"].as_u64().unwrap_or(0))>600000{old+=1}
                else if !reading && notice(e["id"].as_str().unwrap_or(""),text).is_err(){blocked=true;break}
                if persist(&cursor,id).is_err(){last=id;break}
                last=id;
            }
            if old>0 && !reading{let _=send(&format!("有 {old} 条未读提醒"));}
            if blocked{thread::sleep(Duration::from_secs(3));}
            if !blocked&&events.iter().all(|e|e["seen"]!=0){
                if let Some(high)=events.iter().filter_map(|e|e["n"].as_u64()).max().filter(|v|*v>last){
                    if persist(&cursor,high).is_ok(){last=high}
                }
            }
        }
    });
}
#[test]
fn notifications_arrive_once_in_sequence(){
 let rows=json!([{"n":4,"seen":0,"msg":"ETH"},{"n":2,"seen":0,"msg":"BTC"},{"n":3,"seen":1,"msg":"SOL"},{"n":2,"seen":0,"msg":"BTC"}]);
 assert_eq!(fresh(rows.as_array().unwrap(),1),vec![(2,"BTC"),(4,"ETH")]);
 assert!(fresh(rows.as_array().unwrap(),4).is_empty());
}

#[test]
fn notification_cursor_survives_restart_without_storing_text() {
    let dir = std::env::temp_dir().join(format!("moneyagent-panel-{}-{}",std::process::id(),
        std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()));
    fs::create_dir(&dir).unwrap();
    let cursor = dir.join("last-alert.seq");
    let rows = json!([{"n":9,"seen":0,"msg":"合成提醒"}]);
    let events = rows.as_array().unwrap();
    let batch = fresh(events,0);
    assert_eq!(batch.len(),1);
    persist(&cursor,batch[0].0).unwrap();
    let raw = fs::read_to_string(&cursor).unwrap();
    assert_eq!(raw,"9\n");
    assert!(fresh(events,raw.trim().parse().unwrap()).is_empty());
    fs::remove_file(cursor).unwrap();
    fs::remove_dir(dir).unwrap();
}
#[test]
fn critical_events_are_always_visible(){
    for s in ["止损没有挂出","持仓不一致","被强平","连续三次没有确认","授权失效"]{assert!(critical(s));}
    assert!(!critical("正常成交"));
}
