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
pub struct Channel {
    target: Option<PathBuf>,
    status: Arc<Mutex<Value>>,
    reader: PipeReader,
    writer: PipeWriter,
    broker: Option<Child>,
    recent: VecDeque<Instant>,
}
fn wire(
    command: &mut Command,
    base: i32,
    a: impl AsRawFd + Send + Sync + 'static,
    b: impl AsRawFd + Send + Sync + 'static,
) -> io::Result<()> {
    // pipe() descriptors are CLOEXEC. Duplicate above the target range before mapping,
    // including when the OS happened to assign one of them 3 or 4.
    // Reserve high numbers in the parent so the second pair survives the first dup2.
    fn high(fd: i32) -> io::Result<OwnedFd> {
        let copy = unsafe { libc::fcntl(fd, libc::F_DUPFD_CLOEXEC, 12) };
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
        wire(
            command,
            if target.is_some() { 5 } else { 3 },
            request,
            response,
        )?;
        Ok(Self {
            target,
            status: Arc::new(Mutex::new(json!({"state":"checking"}))),
            reader,
            writer,
            broker: None,
            recent: VecDeque::new(),
        })
    }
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
            "runtime/trading/node_modules/@trading-agent/trading-core/dist/public-broker.mjs",
        );
        let data = self.target.is_some();
        let entry = if data {
            entry.with_file_name("data-broker.mjs")
        } else {
            entry
        };
        let mut command = Command::new(node);
        command
            .env_clear()
            .current_dir(resources)
            .process_group(0)
            .stdin(Stdio::piped())
            .stdout(if data { Stdio::piped() } else { Stdio::null() })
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
        command.arg(entry);
        if let Some(root) = &self.target {
            command.arg(root);
            if cfg!(feature = "m1-test") || root.ends_with("diagnostics") {
                command.arg("isolated");
            }
        }
        wire(
            &mut command,
            3,
            self.reader.try_clone()?,
            self.writer.try_clone()?,
        )?;
        let mut child = command.spawn()?;
        if let Some(out) = child.stdout.take() {
            self.status = Arc::new(Mutex::new(json!({"state":"checking"})));
            let status = self.status.clone();
            thread::spawn(move || {
                for line in BufReader::new(out).lines().map_while(Result::ok) {
                    if line.len() > 2048 {
                        break;
                    }
                    if let Ok(obj) = serde_json::from_str::<Value>(&line) {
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
    pub fn poll(&mut self, node: &Path, resources: &Path) {
        if let Some(child) = self.broker.as_mut() {
            if matches!(child.try_wait(), Ok(None)) {
                return;
            }
            self.broker.take();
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
