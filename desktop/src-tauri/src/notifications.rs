//! Host-owned notification cursor. No credentials, message bodies or identifiers in the cursor.
use super::*;
use serde_json::{json,Value};
#[cfg(not(feature="m1-test"))]
extern "C" { fn ma_notify(message:*const std::os::raw::c_char)->i32; }

pub fn send(body:&str)->Result<(),String>{
    let body:String=body.chars().filter(|c| !c.is_control()).take(160).collect();
    #[cfg(feature="m1-test")]
    {let _=body;return Err("自动化窗口不发送系统通知".into())}
    #[cfg(not(feature="m1-test"))]
    {
        let arg=std::ffi::CString::new(body.as_str()).map_err(|_|"通知格式无效")?;
        match unsafe{ma_notify(arg.as_ptr())}{
            1=>Ok(()),
            -1=>{
                // Local, unsigned builds may not have an application notification identity.
                let status=Command::new("/usr/bin/osascript").args(["-e","on run argv\n display notification (item 1 of argv) with title \"MoneyAgent\"\nend run","--",&body])
                    .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status();
                if status.is_ok_and(|s|s.success()){Ok(())}else{Err("系统通知暂不可用".into())}
            }
            _=>Err("未能发送通知，请检查系统设置里的通知权限。".into())
        }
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
            for (id,text) in fresh(events,last){
                if !reading && send(text).is_err(){blocked=true;break}
                if persist(&cursor,id).is_err(){last=id;break}
                last=id;
            }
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
