//! Each query broker has its own pair of anonymous pipes. The supervisor keeps the
//! broker ends to support restarts. Only the host holds the private control stream.
use serde_json::{json, Value};
use std::{
    collections::VecDeque,
    io::{self, PipeReader, PipeWriter, Write},
    io::{BufRead, BufReader},
    os::fd::{FromRawFd, OwnedFd},
    os::{fd::AsRawFd, unix::process::CommandExt},
    path::Path,
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::{Arc, Mutex},
    thread,
    time::{Duration, Instant},
};
type Pending = Arc<Mutex<std::collections::HashMap<u64,std::sync::mpsc::Sender<Value>>>>;
pub struct Channel {
    pub summary: Option<Arc<crate::trading::Broker>>,
    pub execution: Option<Arc<crate::execution::Router>>,
    pub strategy_path: Option<PathBuf>,
    quotes: Option<(PipeReader,PipeWriter)>,
    pending: Pending,
    seq: u64,
    target: Option<PathBuf>,
    status: Arc<Mutex<Value>>,
    // Keep both agent ends alive in the supervisor when the chat window shuts down.
    _strategy_guard:Option<(PipeWriter,PipeReader)>,
    reader: PipeReader,
    writer: PipeWriter,
    broker: Option<Child>,
    recent: VecDeque<Instant>,
}
pub(crate) fn wire(
    command: &mut Command,
    base: i32,
    a: impl AsRawFd + Send + Sync + 'static,
    b: impl AsRawFd + Send + Sync + 'static,
) -> io::Result<()> {
    // pipe() descriptors are CLOEXEC. Duplicate above the target range before mapping,
    // including when the OS happened to assign one of them 3 or 4.
    // Reserve high numbers in the parent so the second pair survives the first dup2.
    fn high(fd: i32) -> io::Result<OwnedFd> {
        let copy = unsafe { libc::fcntl(fd, libc::F_DUPFD_CLOEXEC, 16) };
        if copy < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(unsafe { OwnedFd::from_raw_fd(copy) })
    }
    let a = high(a.as_raw_fd())?;
    let b = high(b.as_raw_fd())?;
    unsafe {
        command.pre_exec(move || {
            if libc::dup2(a.as_raw_fd(), base) < 0 || libc::dup2(b.as_raw_fd(), base + 1) < 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        });
    }
    Ok(())
}
impl Channel {
    pub fn attach(command: &mut Command) -> io::Result<Self> {
        Self::attach_at(command, None)
    }
    pub fn attach_at(command: &mut Command, target: Option<PathBuf>) -> io::Result<Self> {
        let (reader, request) = io::pipe()?;
        let (response, writer) = io::pipe()?;
        let guard=Some((request.try_clone()?,response.try_clone()?));
        wire(
            command,
            if target.is_some() { 5 } else { 3 },
            request,
            response,
        )?;
        Ok(Self {
            target,
            summary:None, execution:None, strategy_path:None, quotes:None, pending:Default::default(), seq:0,
            status: Arc::new(Mutex::new(json!({"state":"checking"}))),
            _strategy_guard:guard,
            reader,
            writer,
            broker: None,
            recent: VecDeque::new(),
        })
    }
    // Keep the brokers and both directions of their pipes alive across chat restarts.
    pub fn reconnect(&self, command: &mut Command) -> io::Result<()> {
        let (tx,rx)=self._strategy_guard.as_ref().ok_or(io::ErrorKind::BrokenPipe)?;
        wire(command, if self.target.is_some(){5}else{3},tx.try_clone()?,rx.try_clone()?)
    }
    pub fn connect_quotes(&mut self,source:&mut Self)->io::Result<()>{
        let (incoming,write)=io::pipe()?; let (req,outgoing)=io::pipe()?;
        self.quotes=Some((incoming,outgoing));source.quotes=Some((req,write)); Ok(())
    }
    pub fn decision(&mut self, input:&Value) -> Result<(u64, std::sync::mpsc::Receiver<Value>),String> {
        if self.target.is_none() && self.strategy_path.is_none() {return Err("无效的策略入口".into());}
        let mut wait=self.pending.lock().unwrap();
        if wait.len()>=16 {return Err("请求过多，请稍后再试".into())}
        self.seq+=1;
        let (tx,rx)=std::sync::mpsc::channel();
        let pipe=self.broker.as_mut().and_then(|b| b.stdin.as_mut()).ok_or("策略服务未启动")?;
        let msg=if self.target.is_some(){json!({"method":"sources","seq":self.seq,"id":format!("ui-{}",self.seq),"args":input})}else{json!({"seq":self.seq,"input":input})};
        writeln!(pipe,"{}",msg).map_err(|_|"策略服务已断开")?;
        wait.insert(self.seq,tx);
        Ok((self.seq,rx))
    }
    pub fn entitlement(&mut self,ticket:&Value){
        if self.target.is_some() {
            if let Some(stdin)=self.broker.as_mut().and_then(|c|c.stdin.as_mut()){
                let _=writeln!(stdin,"{}",json!({"host":"modules","value":ticket["features"]}));
            }
        }else if ticket["device"].is_string(){
            if let Some(stdin)=self.broker.as_mut().and_then(|c|c.stdin.as_mut()){
                let _=writeln!(stdin,"{}",json!({"host":"ticket","value":ticket}));
            }
        }
    }
    pub fn on_resume(&mut self){
        if let Some(stdin)=self.broker.as_mut().and_then(|c|c.stdin.as_mut()){
            let _=writeln!(stdin,"{}",json!({"host":"wake"}));
        }
    }
    pub fn forget(&self,seq:u64){self.pending.lock().unwrap().remove(&seq);}
    pub fn control(&mut self, action: &str) -> Result<Value, String> {
        let unavailable = || "同花顺服务暂不可用".to_string();
        if action != "thsStatus" {
            if !matches!(action, "thsCheck" | "thsRemove" | "thsPrompt") {
                return Err(unavailable());
            }
            let pipe = self
                .broker
                .as_mut()
                .and_then(|c| c.stdin.as_mut())
                .ok_or_else(unavailable)?;
            writeln!(pipe, "{}", json!({"id":"ui","method":action})).map_err(|_| unavailable())?;
        }
        Ok(self.status.lock().unwrap().clone())
    }
    pub fn start(&mut self, node: &Path, resources: &Path) -> io::Result<()> {
        let entry = resources.join(
            "runtime/trading/pinned/public-broker.mjs",
        );
        let data = self.target.is_some();
        let entry = if data {
            resources.join("runtime/trading/pinned/data-broker.mjs")
        } else {
            entry
        };
        #[cfg(not(feature="license-qa"))]
        let mut command = Command::new(node);
        #[cfg(feature="license-qa")]
        let mut command = {
            let mut process = Command::new("/usr/bin/sandbox-exec");
            process.arg("-p").arg("(version 1)(allow default)(deny network-outbound)").arg(node);
            process
        };
        command
            .env_clear()
            .current_dir(resources)
            .process_group(0)
            .stdin(Stdio::piped())
            .stdout(if data || self.strategy_path.is_some() { Stdio::piped() } else { Stdio::null() })
            .stderr(Stdio::null());
        #[cfg(feature = "m1-test")]
        if crate::portal_test::enabled() {
            let dir = crate::test_isolation::LAUNCH
                .get()
                .unwrap()
                .data
                .join("runtime");
            let mock = dir.join(if data {
                "ths-fixture.mjs"
            } else {
                "public-fixture.mjs"
            });
            if self.recent.is_empty() {
                std::fs::OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(&mock)?
                    .write_all(if data {
                        &include_bytes!("../../scripts/ths-fixture.mjs")[..]
                    } else {
                        &include_bytes!("../../scripts/public-fixture.mjs")[..]
                    })?;
            }
            command.arg("--import").arg(mock);
        }
        #[cfg(feature="license-qa")]
        {
            if !data {
                // A data URL drops ordinary newlines, and treats ? and # as delimiters.
                let feed: String = include_bytes!("../../scripts/qa-feed.mjs")
                    .iter().map(|b|format!("%{b:02X}")).collect();
                command.arg("--import").arg(format!("data:text/javascript,{feed}"));
            }
        }
        command.arg(entry);
        if let Some(root)=&self.strategy_path{
            command.arg(root);
            #[cfg(not(any(test,feature="m1-test")))]
            command.env("MONEYAGENT_TICKET",crate::license::current().to_string());
            if !cfg!(any(feature="m1-test",feature="license-qa")) && !root.ends_with("diagnostics") {command.env("MONEYAGENT_STREAM","public");}
        }
        if let Some(root) = &self.target {
            #[cfg(not(any(test,feature="m1-test")))]
            command.env("MONEYAGENT_MODULES",crate::license::current()["features"].to_string());
            command.arg(root);
            if cfg!(feature = "m1-test") || env!("MONEYAGENT_BUNDLE").ends_with(".licensetest") || root.ends_with("diagnostics") {
                command.arg("isolated");
            }
        }
        wire(
            &mut command,
            3,
            self.reader.try_clone()?,
            self.writer.try_clone()?,
        )?;
        if let Some((r,w))=&self.quotes{wire(&mut command,9,r.try_clone()?,w.try_clone()?)?;command.env("MONEYAGENT_QUOTES","1");}
        // Only the strategy process receives these ends. The request can select
        // one public summary projection, never a method, account, endpoint or grant.
        let execution=self.execution.clone();
        if let Some(broker)=self.summary.clone(){
            let (reader,mut answer)=io::pipe()?;
            let (queries,writer)=io::pipe()?;
            wire(&mut command,11,reader,writer)?;
            command.env("MONEYAGENT_SUMMARY","1");
            thread::spawn(move||{
                use std::io::Read;
                let mut lines=BufReader::new(queries);
                loop{
                    let mut msg=String::new();
                    if !matches!(lines.by_ref().take(512).read_line(&mut msg),Ok(1..=511))||!msg.ends_with('\n'){break}
                    let Ok(v)=serde_json::from_str::<Value>(&msg) else {continue};
                    let Some(id)=v["id"].as_str() else {continue};
                    if !v.as_object().is_some_and(|o|o.len()==2)||id.len()!=36||!id.bytes().all(|c|c==b'-'||c.is_ascii_hexdigit()){continue}
                    if let Some(name)=v["section"].as_str().filter(|s|s.starts_with("trade_")){
                        let value=execution.as_ref().and_then(|e|e.summary(name).ok()).unwrap_or_else(||json!({"state":"交易状态暂不可用"}));
                        if writeln!(&mut answer,"{}",json!({"id":id,"value":value})).is_err(){break}
                        continue
                    }
                    if !matches!(v["section"].as_str(),Some("all"|"balances"|"positions"|"orders"|"availability")){continue}
                    let value=broker.holdings(&json!({"op":if v["section"]=="availability"{"availability"}else{"summary"},"section":v["section"]})).unwrap_or_else(|_|json!({"state":"摘要暂不可用"}));
                    if writeln!(&mut answer,"{}",json!({"id":id,"value":value})).is_err(){break}
                }
            });
        }
        let mut child = command.spawn()?;
        if self.strategy_path.is_some(){
            self.pending=Default::default();
            let pending=self.pending.clone();
            let out=child.stdout.take().ok_or(io::ErrorKind::BrokenPipe)?;
            thread::spawn(move||{
                for line in BufReader::new(out).lines().map_while(Result::ok){
                    if line.len()>512*1024 {break}
                    if let Ok(v)=serde_json::from_str::<Value>(&line){
                        if let Some(seq)=v["seq"].as_u64(){
                            if let Some(send)=pending.lock().unwrap().remove(&seq){let _=send.send(v);}
                        }
                    }
                }
                pending.lock().unwrap().clear();
            });
        } else if let Some(out) = child.stdout.take() {
            self.status = Arc::new(Mutex::new(json!({"state":"checking"})));
            let status = self.status.clone();
            self.pending=Default::default();let pending=self.pending.clone();
            thread::spawn(move || {
                for line in BufReader::new(out).lines().map_while(Result::ok) {
                    if line.len() > 2048 {
                        break;
                    }
                    if let Ok(obj) = serde_json::from_str::<Value>(&line) {
                        if let Some(seq)=obj["seq"].as_u64(){
                            if let Some(send)=pending.lock().unwrap().remove(&seq){let _=send.send(obj);}
                            continue;
                        }
                        if let Some(v) = obj.get("result") {
                            if matches!(
                                v["state"].as_str(),
                                Some(
                                    "checking"
                                        | "ready"
                                        | "empty"
                                        | "invalid"
                                        | "partial"
                                        | "daily"
                                        | "offline"
                                )
                            ) {
                                *status.lock().unwrap() = json!({"state":v["state"],"failed":v.get("failed").cloned().unwrap_or(json!([])),"checked":v["checked"]});
                            }
                        }
                    }
                }
                *status.lock().unwrap() = json!({"state":"offline"});
            });
        }
        self.broker = Some(child);
        Ok(())
    }
    #[cfg(feature="license-qa")]
    pub fn test_pid(&self)->Option<u32>{ self.broker.as_ref().map(|p|p.id()) }
    pub fn alive(&mut self) -> bool {
        self.broker.as_mut().is_some_and(|p|matches!(p.try_wait(),Ok(None)))
    }
    pub fn poll(&mut self, node: &Path, resources: &Path) {
        if let Some(child) = self.broker.as_mut() {
            if matches!(child.try_wait(), Ok(None)) {
                return;
            }
            self.broker.take();
            self.pending.lock().unwrap().clear();
            // Discard the tail of a possibly incomplete reply and reject pending calls.
            let _ = self.writer.write_all(b"\n{\"event\":\"broker-down\"}\n");
        }
        self.recent
            .retain(|t| t.elapsed() < Duration::from_secs(60));
        if self.recent.len() < 3 {
            self.recent.push_back(Instant::now());
            let _ = self.start(node, resources);
        }
    }
}
impl Drop for Channel {
    fn drop(&mut self) {
        if let Some(mut child) = self.broker.take() {
            drop(child.stdin.take());
            for _ in 0..20 {
                if let Ok(Some(_)) = child.try_wait() {
                    return;
                }
                thread::sleep(Duration::from_millis(25));
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}
#[cfg(test)]
mod tests {
    #[test]
    fn agent_disconnect_keeps_strategy_fifo_alive() {
        let mut c = Command::new("/usr/bin/true");
        let chan = Channel::attach(&mut c).unwrap();
        drop(c);
        let mut fd=libc::pollfd{fd:chan.reader.as_raw_fd(),events:libc::POLLIN,revents:0};
        assert_eq!(unsafe{libc::poll(&mut fd,1,10)},0,"strategy must survive EOF");
    }
    use super::*;
    #[test]
    fn restart_budget_keeps_same_anonymous_pipes() {
        let mut harness = Command::new("/usr/bin/true");
        let mut channel = Channel::attach(&mut harness).unwrap();
        exercise_restart(&mut channel);
    }
    #[test]
    fn private_controls_and_independent_data_restart() {
        let mut harness = Command::new("/usr/bin/true");
        let public = Channel::attach(&mut harness).unwrap();
        let mut data = Channel::attach_at(&mut harness, Some(PathBuf::from("."))).unwrap();
        assert_ne!(data.reader.as_raw_fd(), public.reader.as_raw_fd());
        assert_ne!(data.writer.as_raw_fd(), public.writer.as_raw_fd());
        assert!(data.control("read").is_err());
        assert!(data.control("thsSave").is_err());
        assert!(data.control("thsCheck").is_err());
        exercise_restart(&mut data);
        assert!(public.recent.is_empty());
    }
    fn exercise_restart(channel: &mut Channel) {
        let ids = (channel.reader.as_raw_fd(), channel.writer.as_raw_fd());
        let exe = Path::new("/usr/bin/true");
        let resources = Path::new(".");
        channel.start(exe, resources).unwrap();
        for count in 1..=3 {
            channel.broker.as_mut().unwrap().wait().unwrap();
            channel.poll(exe, resources);
            assert_eq!(channel.recent.len(), count);
            assert_eq!(
                ids,
                (channel.reader.as_raw_fd(), channel.writer.as_raw_fd())
            );
        }
        channel.broker.as_mut().unwrap().wait().unwrap();
        channel.poll(exe, resources);
        assert!(channel.broker.is_none());
        *channel.recent.front_mut().unwrap() = Instant::now() - Duration::from_secs(61);
        channel.poll(exe, resources);
        assert!(channel.broker.is_some());
    }
}
