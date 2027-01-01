// Only the native shell invokes this command. Neither web entry nor Harness receives a signed ticket.
use std::{io::Write,process::{Command,Stdio},sync::{Arc,Mutex},time::{Duration,Instant,SystemTime,UNIX_EPOCH}};
use tauri::{AppHandle,Manager,Webview};
use serde_json::{Value,json};
use crate::DesktopState;

static LAST:Mutex<Option<(Value,Instant)>>=Mutex::new(None);
static CHECK:Mutex<()>=Mutex::new(());
fn epoch()->u64{ SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as u64 }
fn restricted()->Value{json!({"state":"UNACTIVATED","features":[],"offlineUntil":0,"floor":0,"deadline":null})}
pub fn visible(t:&Value)->bool{matches!(t["state"].as_str(), Some("CLOCK"|"STALE"|"UNSAFE"|"ACTIVE"))}
pub fn access(t:&Value,op:&str)->bool{
 t["state"]=="ACTIVE" || matches!(op,"planView"|"events"|"seen"|"list"|"paper"|"pause"|"pauseAll"|"stop"|"flatten"|"cancelPending"|"discard")||
 (op=="publicStatus" && visible(t))
}
fn advance(mut t:Value,now:u64,elapsed:u64)->Value{
 if !visible(&t){return t}
 let high=t["floor"].as_u64().unwrap_or(0).saturating_add(elapsed);
 // Ignore a pre-existing forward skew after receiving a freshly signed clock.
 let skew=t["verifiedWall"].as_u64().unwrap_or(0).saturating_sub(t["floor"].as_u64().unwrap_or(0));
 let effective=if t["online"]==true&&skew>300000{high.max(now.saturating_sub(skew))}else{high.max(now)};
 if t.get("verifiedWall").is_some(){t["verifiedWall"]=json!(effective.saturating_add(skew))}
 t["floor"]=json!(effective);
 if t["deadline"].as_u64().is_some_and(|d|d<=effective){t["state"]=json!("EXPIRED_WINDDOWN")}
 else if now.saturating_add(600000)<high{t["state"]=json!("CLOCK")}
 else if effective>=t["offlineUntil"].as_u64().unwrap_or(0){t["state"]=json!("STALE")}
 t
}
// 保留本机到期的计算结论，但先冻结新增风险，等本机助手核对后再通知策略退出。
fn observed(t:Value,now:u64,elapsed:u64)->Value{
 let was_current=visible(&t);
 let mut answer=advance(t,now,elapsed);
 if was_current&&answer["state"]=="EXPIRED_WINDDOWN"{
   answer["state"]=json!("CLOCK");
   answer["verifyExpiry"]=json!(true)
 }
 answer
}
pub fn current()->Value{
 #[cfg(feature="m1-test")]
 return json!({"state":"ACTIVE","features":["binance","cn_stock","futu"]});
 #[cfg(not(feature="m1-test"))]
 {
 let mut lock=LAST.lock().unwrap();
 let Some((t,stamp))=lock.as_mut() else{return restricted()};
 let now=epoch();
 let updated=observed(t.clone(),now,stamp.elapsed().as_millis() as u64);
 if updated["verifyExpiry"]==true{return updated}
 if now>t["floor"].as_u64().unwrap_or(0)+stamp.elapsed().as_millis() as u64 {
  *t=updated.clone();*stamp=Instant::now();
 }
 updated
 }
}
pub fn invoke(app:&AppHandle,op:&str,code:Option<String>)->Result<Value,String>{
 let _lock=CHECK.lock().map_err(|_|"授权核对被中断")?;
 if app.config().identifier!=env!("MONEYAGENT_BUNDLE"){return Err("此构建仅限独立测试标识".into())}
 let call=|v3:bool,op:&str,code:Option<&str>|->Result<Value,String>{
 let folder=crate::data_path(app).join(if v3{"license-v3"}else{"license"});
 crate::private_directory(&folder).map_err(|_|"无法打开授权目录")?;
 let helper=app.path().resource_dir().map_err(|_|"资源目录不可用")?.join(if v3{"runtime/license-helper-v3"}else{"runtime/license-helper"});
 let mut p=Command::new(helper).arg(folder).env_clear().env("PATH","/usr/bin:/bin")
  .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|_|"无法启动授权服务")?;
 let msg=serde_json::to_vec(&json!({"op":op,"code":code,"version":app.package_info().version.to_string()})).map_err(|_|"请求错误")?;
 if p.stdin.take().unwrap().write_all(&msg).is_err(){let _=p.wait();return Err("授权服务中断".into())}
 let output=p.wait_with_output().map_err(|_|"授权服务不可用")?;
 let t:Value=serde_json::from_slice(&output.stdout).map_err(|_|"无法核对授权，请检查网络")?;
 if !output.status.success(){return Err(t["error"].as_str().unwrap_or("未能核对授权").into())}
 Ok(t)
 };
 let public=app.config().identifier=="com.wenruiwei.tradingagent.deepseek";
 let mut t=if public{
  match call(true,op,code.as_deref()){
   Ok(v) if op!="activate" && v["state"]=="UNACTIVATED" && v["recoverable"]!=true=>call(false,op,None)?,
   // Only the production helper's explicit negative verdict can trigger the old service.
   Err(e) if op=="activate"&&e=="授权码无效或已过期，请检查输入。"&&crate::data_path(app).join("license/pass.json").is_file()=>
    call(false,op,code.as_deref()).map_err(|_|e)?,
   result=>result?
  }
 }else{call(false,op,code.as_deref())?};
 if op=="status"&&t["state"]=="EXPIRED_WINDDOWN"{
  t["state"]=json!("CLOCK");t["verifyExpiry"]=json!(true);
 }
 if !matches!(op,"updates"|"download"){
  *LAST.lock().unwrap()=Some((t.clone(),Instant::now()));
  if let Some(s)=app.try_state::<Arc<DesktopState>>(){
   if let Some(m)=s.public_market.lock().unwrap().as_mut(){m.entitlement(&t)}
   if let Some(m)=s.data_market.lock().unwrap().as_mut(){m.entitlement(&t)}
  }
 }
 Ok(t)
}
pub fn storage_unavailable(){
 // An inaccessible device record is not an invitation to create a new key.
 let mut t=restricted();
 t["state"]=json!("STORAGE_UNAVAILABLE");
 t["notice"]=json!("无法核对本机授权。请先解锁系统钥匙串，再点立即核对。原授权未重置。");
 *LAST.lock().unwrap()=Some((t,Instant::now()));
}
pub fn display(t:Value)->Value{
 json!({"state":t["state"],"recoverable":t["recoverable"]==true,"activatedAt":t["activatedAt"],"deadline":t["deadline"],"online":t["online"],"versions":t["versions"],"releases":t["releases"],"downloaded":t["downloaded"],"notice":t["notice"],"offlineUntil":t["offlineUntil"]})
}
static INVITE: std::sync::Mutex<Option<String>>=std::sync::Mutex::new(None);
fn activation_fragment(link:&str)->Option<&str>{
 let value=link.strip_prefix("moneyagent://activate#")?;
 (value.len()==16&&value.bytes().all(|b|b"0123456789ABCDEFGHJKMNPQRSTVWXYZ".contains(&b))).then_some(value)
}
pub fn on_link(handle:&AppHandle,link:&str){
 let Some(v)=activation_fragment(link) else{return};
 if let Ok(mut pending)=INVITE.lock(){*pending=Some(v.to_owned());}
 crate::portal::show(handle);
 if let Some(shell)=handle.get_webview("shell"){let _=shell.eval("window.dispatchEvent(new Event('ma:activation'))");}
}
#[test]
fn activation_link_exact_origin(){
 assert!(activation_fragment("moneyagent://activate#0000000000000000").is_some());
 for invalid in ["https://activate#0000000000000000","moneyagent://activate/#0000000000000000","moneyagent://activate?x#0000000000000000","moneyagent://activate#INVALID","moneyagent://activate#0000000000000000&"]{
  assert!(activation_fragment(invalid).is_none());
 }
}
#[tauri::command]
pub async fn authorization(webview:Webview,op:String,code:Option<String>)->Result<Value,String>{
 crate::trading::local(&webview)?;
 if webview.label()=="shell"&&op=="pendingActivation"{
  return Ok(json!(INVITE.lock().map_err(|_|"无法读取链接")?.take()))
 }
 if webview.label()=="shell"&&matches!(op.as_str(),"purchase"|"renew"|"recover"|"licenses"|"download"|"terms"|"privacy"|"refund"|"risk"){
  let op=if op=="renew"{"purchase#renew"}else{op.as_str()};
  Command::new("/usr/bin/open").arg(format!("https://aitrading1000.com/{op}")).spawn().map_err(|_|"无法打开默认浏览器")?;
  return Ok(display(current()))
 }
 if webview.label()!="shell"||!matches!(op.as_str(),"activate"|"status"|"check"|"updates"|"fetchUpdate"|"installUpdate")||code.as_ref().is_some_and(|s|s.len()>100){return Err("无效授权请求".into())}
 if op=="status"{return Ok(display(current()))}
 if matches!(op.as_str(),"fetchUpdate"|"installUpdate")&&(!matches!(current()["state"].as_str(),Some("ACTIVE"|"UNSAFE"))||!code.as_ref().is_some_and(|v|v.split('.').count()==3&&v.split('.').all(|x|x.parse::<u32>().is_ok()))){return Err("请先核对授权和目标版本".into())}
 if op=="installUpdate" {
  let app=webview.app_handle().clone();
  return tauri::async_runtime::spawn_blocking(move||crate::updater::install(app,code.unwrap())).await.map_err(|_|"更新助手中断".to_string())?
 }
 let op=if op=="fetchUpdate"{"download".to_string()}else{op};
 let app=webview.app_handle().clone();
 tauri::async_runtime::spawn_blocking(move||invoke(&app,&op,code).map(display)).await.map_err(|_|"授权服务中断".to_string())?
}
pub fn schedule(app:AppHandle,state:Arc<DesktopState>){
 std::thread::spawn(move||{
  let mut fail=0usize;let mut last=String::new();let mut due=epoch();
  while !state.stopping.load(std::sync::atomic::Ordering::SeqCst){
   let mut t=current();
   if t["verifyExpiry"]==true{
    t=invoke(&app,"check",None).unwrap_or_else(|_|{
     let mut verdict=t.clone();
     verdict["state"]=json!("EXPIRED_WINDDOWN");
     verdict["notice"]=json!("联网核对失败，按已到期处理。请联网重试。");
     verdict.as_object_mut().unwrap().remove("verifyExpiry");
     *LAST.lock().unwrap()=Some((verdict.clone(),Instant::now()));verdict
    });
    due=epoch()+if t["online"]==true{79200000}else{300000};
   }
   let mode=t["state"].as_str().unwrap_or_default();
   if mode!=last{
    last=mode.to_string();
    if let Some(shell)=app.get_webview("shell"){let _=shell.eval("window.dispatchEvent(new Event('license-change'))");}
    if let Some(m)=state.public_market.lock().unwrap().as_mut(){m.entitlement(&t)}
    if mode=="EXPIRED_WINDDOWN"{due=due.min(epoch()+300000)}
   }
   if epoch()>=due&&(mode!="UNACTIVATED"||t["recoverable"]==true)&&mode!="OTHER_MAC"{
    let success=invoke(&app,"check",None).is_ok_and(|v|v["online"]==true);
    let seconds=if success{fail=0;79200+epoch()%14400}else{let d=[300,1800,7200][fail.min(2)];fail+=1;d};
    due=epoch()+seconds*1000;
    if success&&visible(&current()){let _=invoke(&app,"updates",None);}
   }
   std::thread::sleep(Duration::from_secs(1));
  }
 });
}
#[cfg(test)]
mod tests{
 use super::*;
 #[test]fn private_status_is_not_a_license(){
  let t=display(json!({"state":"UNACTIVATED","device":"demo","recoverable":true,"pk":"dummy","envelope":"dummy"}));
  assert_eq!(t["recoverable"],true);
  assert!(t.get("device").is_none()&&t.get("pk").is_none()&&t.get("envelope").is_none());
  for state in ["UNACTIVATED","STORAGE_UNAVAILABLE","OTHER_MAC"]{
   let v=json!({"state":state});
   assert!(!visible(&v)&&!access(&v,"confirm"))
  }
 }
 #[test]fn before_publish(){
  let local=json!({"state":"ACTIVE","floor":1000000,"deadline":2000000,"offlineUntil":1700000});
  let decision=observed(local,2001000,50);
  assert_eq!(decision["state"],"CLOCK");
  assert_eq!(decision["verifyExpiry"],true);
  assert!(!access(&decision,"resume"));
  assert!(access(&decision,"flatten"));
 }
 #[test]fn enforcement(){
  for state in ["DAMAGED","UNACTIVATED","OTHER_MAC","WINDDOWN","ENDED","EXPIRED_WINDDOWN","EXPIRED","CLOCK","STALE","UNSAFE","ACTIVE"]{
   let t=json!({"state":state});
   for op in ["stop","pause","flatten","cancelPending"]{assert!(access(&t,op));}
   for op in ["confirm","resume","resetPaper","limits","switch","unknown"]{assert_eq!(access(&t,op),state=="ACTIVE");}
  }
 }
 #[test]fn recovered_anchor(){
  let v=json!({"state":"ACTIVE","floor":1000000,"deadline":2000000,"offlineUntil":1700000,"online":true,"verifiedWall":999000000});
  assert_eq!(advance(v.clone(),999001000,1000)["state"],"ACTIVE");
  assert_eq!(advance(v,999001000,1000000)["state"],"EXPIRED_WINDDOWN");
 }
 #[test]fn clock_and_expiry(){
  let a=json!({"state":"ACTIVE","floor":1000000,"deadline":2000000,"offlineUntil":1700000});
  assert_eq!(advance(a.clone(),1,1)["state"],"CLOCK");
  assert_eq!(advance(a.clone(),1700000,1)["state"],"STALE");
  assert_eq!(advance(a.clone(),1,1000000)["state"],"EXPIRED_WINDDOWN");
  assert_eq!(advance(a,2000000,0)["state"],"EXPIRED_WINDDOWN");
 }
}
