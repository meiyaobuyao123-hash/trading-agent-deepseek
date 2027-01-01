//! Native-only handoff. Untrusted views never choose a path, digest or process.
use std::{fs,io::BufRead,path::PathBuf,process::{Command,Stdio},sync::{Arc,atomic::{AtomicBool,Ordering}}};
use tauri::{AppHandle,Manager};
use crate::{execution::Router,license,DesktopState,data_path};
static INSTALLING:AtomicBool=AtomicBool::new(false);
fn worker(app:&AppHandle)->Result<Arc<crate::execution::Execution>,String>{
    app.try_state::<Arc<Router>>().ok_or("交易服务未就绪")?.get()
}
fn prepare(app:&AppHandle,v:&str)->Result<(),String>{
    let data=data_path(app);
    let here=std::env::current_exe().map_err(|_|"无法定位运行中的软件")?;
    if !here.starts_with("/Applications/MoneyAgent.app/Contents/MacOS") ||
       app.config().identifier!="com.wenruiwei.tradingagent.deepseek" ||
       data.join("trading/install-pending").exists(){
        return Err("请先将 MoneyAgent 移到“应用程序”，并完成上一次更新。".into())
    }
    let releases=license::invoke(app,"updates",None)?;
    let release=releases["releases"].as_array().and_then(|a|a.iter().find(|r|r["version"]==v)).ok_or("未找到通过签名检查的更新")?;
    let sha=release["sha"].as_str().ok_or("更新摘要缺失")?;
    let size=release["size"].as_u64().ok_or("缺少安装包大小")?;
    if sha.len()!=64|| !sha.bytes().all(|b|b.is_ascii_hexdigit()) {return Err("无效更新".into())}
    let pid=std::process::id();
    let at=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_err(|_|"请核对系统时间")?.as_millis();
    let work=data.with_extension(format!("deepseek.update-{at}-{pid}"));
    use std::os::unix::fs::DirBuilderExt;
    fs::DirBuilder::new().mode(0o700).create(&work).map_err(|_|"无法准备更新目录")?;
    let node=app.path().resource_dir().map_err(|_|"资源不可用")?.join("runtime/node/bin/node");
    fs::copy(node,work.join("node")).map_err(|_|"无法复制更新服务，请检查剩余空间")?;
    fs::write(work.join("install.mjs"),include_bytes!("../../license/install-update.mjs")).map_err(|_|"更新助手不可用")?;
    use std::os::unix::process::CommandExt;
    let mut cmd=Command::new(work.join("node"));
    cmd.env_clear().env("PATH","/usr/bin:/bin:/usr/sbin:/sbin");
    for k in ["HOME","USER","TMPDIR","LOGNAME","LANG"] {
        if let Some(v)=std::env::var_os(k){cmd.env(k,v);}
    }
    let mut child=cmd.arg(work.join("install.mjs")).arg(pid.to_string()).arg(v)
        .arg(app.package_info().version.to_string()).arg(sha).arg(size.to_string())
        .process_group(0).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null())
        .spawn().map_err(|_|"无法启动更新助手")?;
    let mut first=String::new();
    std::io::BufReader::new(child.stdout.take().unwrap()).read_line(&mut first).map_err(|_|"更新中断")?;
    if first.trim()!="prepared"{
        let _=child.wait();
        if let Some(mb)=first.trim().strip_prefix("space ").and_then(|n|n.parse::<u64>().ok()){
            return Err(format!("请再腾出 {mb} MiB 空间后重试。"))
        }
        return Err("安装包或现有程序验证失败，请重新下载。".into())
    }
    let trade=worker(app)?;
    let result=trade.update_barrier(true).and_then(|_|fs::write(work.join("go"),b"").map_err(|_|"无法交接更新任务".to_string()));
    if result.is_err(){let _=trade.update_barrier(false);}
    result
}
pub fn install(app:AppHandle,version:String)->Result<serde_json::Value,String>{
    if INSTALLING.swap(true,Ordering::SeqCst){return Err("更新正在进行".into())}
    if let Err(err)=prepare(&app,&version){
        INSTALLING.store(false,Ordering::SeqCst);
        return Err(err)
    }
    app.exit(0);
    Ok(serde_json::json!({"scheduled":true}))
}
pub fn monitor(app:AppHandle,state:Arc<DesktopState>){
    let data=data_path(&app);
    let flag=data.join("trading/install-pending");
    let Ok(s)=fs::read_to_string(&flag) else{return};
    let dir=PathBuf::from(s);
    if dir.parent()!=data.parent()|| !dir.file_name().and_then(|n|n.to_str()).is_some_and(|n|n.starts_with("com.wenruiwei.tradingagent.deepseek.update-")) ||
        dir.canonicalize().ok()!=Some(dir.clone())|| !dir.join("go").is_file(){return}
    std::thread::spawn(move||{
        for _ in 0..115 {
            std::thread::sleep(std::time::Duration::from_secs(1));
            if state.stopping.load(Ordering::SeqCst){return}
            if !state.agent_ready.load(Ordering::SeqCst)||license::current()["state"]!="ACTIVE" {continue}
            if !state.public_market.lock().unwrap().as_mut().is_some_and(|p|p.alive())||
               !state.data_market.lock().unwrap().as_mut().is_some_and(|p|p.alive()){continue}
            let Ok(trades)=worker(&app) else{continue};
            if trades.update_barrier(true).is_err(){continue}
            if fs::write(dir.join("healthy"),b"ready").is_err(){return}
            for _ in 0..100{
                if !flag.exists()&&dir.join("accepted").exists(){let _=trades.update_barrier(false);return}
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
            return
        }
    });
}

