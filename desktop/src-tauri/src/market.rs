//! Two anonymous pipes only. Keep the broker ends in the supervisor so the
//! public reader can be restarted without touching the web or account service.
use std::{
    collections::VecDeque,
    io::{self, PipeReader, PipeWriter, Write},
    os::{fd::AsRawFd, unix::process::CommandExt},
    path::Path,
    process::{Child, Command, Stdio},
    thread,
    time::{Duration, Instant},
};
pub struct Channel {
    reader: PipeReader,
    writer: PipeWriter,
    broker: Option<Child>,
    recent: VecDeque<Instant>,
}
fn wire(
    command: &mut Command,
    a: impl AsRawFd + Send + Sync + 'static,
    b: impl AsRawFd + Send + Sync + 'static,
) {
    // pipe() descriptors are CLOEXEC. Duplicate above the target range before mapping,
    // including when the OS happened to assign one of them 3 or 4.
    unsafe {
        command.pre_exec(move || {
            let x = libc::fcntl(a.as_raw_fd(), libc::F_DUPFD_CLOEXEC, 10);
            let y = libc::fcntl(b.as_raw_fd(), libc::F_DUPFD_CLOEXEC, 10);
            if x < 0 || y < 0 || libc::dup2(x, 3) < 0 || libc::dup2(y, 4) < 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        });
    }
}
impl Channel {
    pub fn attach(command: &mut Command) -> io::Result<Self> {
        let (reader, request) = io::pipe()?;
        let (response, writer) = io::pipe()?;
        wire(command, request, response);
        Ok(Self {
            reader,
            writer,
            broker: None,
            recent: VecDeque::new(),
        })
    }
    pub fn start(&mut self, node: &Path, resources: &Path) -> io::Result<()> {
        let entry = resources.join(
            "runtime/trading/node_modules/@trading-agent/trading-core/dist/public-broker.mjs",
        );
        let mut command = Command::new(node);
        command
            .env_clear()
            .current_dir(resources)
            .process_group(0)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(feature = "m1-test")]
        if crate::portal_test::enabled() {
            let dir = crate::test_isolation::LAUNCH
                .get()
                .unwrap()
                .data
                .join("runtime");
            let mock = dir.join("public-fixture.mjs");
            if self.recent.is_empty() {
                std::fs::OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(&mock)?
                    .write_all(include_bytes!("../../scripts/public-fixture.mjs"))?;
            }
            command.arg("--import").arg(mock);
        }
        command.arg(entry);
        wire(
            &mut command,
            self.reader.try_clone()?,
            self.writer.try_clone()?,
        );
        self.broker = Some(command.spawn()?);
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
