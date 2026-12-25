//! Compiled solely for the M1 harness and the Rust test runner.
use std::fs::{self, DirBuilder};
use std::os::unix::fs::{DirBuilderExt, MetadataExt};
use std::path::{Path, PathBuf};

pub const ID: &str = "com.wenruiwei.tradingagent.deepseek.test";

fn check_dir(path: &Path) -> Result<(), &'static str> {
    let m = fs::symlink_metadata(path).map_err(|_| "missing directory")?;
    if !m.is_dir() || m.uid() != unsafe { libc::geteuid() } || m.mode() & 0o7777 != 0o700
        || path.canonicalize().map_err(|_| "bad test directory")?.as_os_str() != path.as_os_str() {
        return Err("untrusted test directory");
    }
    Ok(())
}

fn root() -> Result<PathBuf, &'static str> {
    // Use the account home even if a caller changes the environment.
    let home = unsafe {
        let entry = libc::getpwuid(libc::geteuid());
        if entry.is_null() { return Err("account home missing"); }
        PathBuf::from(std::ffi::CStr::from_ptr((*entry).pw_dir).to_str().map_err(|_| "bad home")?)
    };
    let base = home.join("Library/Application Support").join(ID);
    check_dir(&base)?;
    Ok(base)
}

fn run_path(request: &Path) -> Result<(), &'static str> {
    let name = request.file_name().and_then(|v| v.to_str()).ok_or("bad run name")?;
    let id = name.strip_prefix("run-").ok_or("not an isolated run")?;
    if id.len() != 32 || !id.bytes().all(|v| v.is_ascii_hexdigit())
        || request.as_os_str() != root()?.join(name).as_os_str() {
        return Err("invalid run");
    }
    Ok(())
}

#[cfg(test)]
pub fn fixture(name: &str) -> PathBuf {
    let run = PathBuf::from(std::env::var_os("DSH_TEST_RUN").expect("use isolated test runner"));
    run_path(&run).unwrap();
    check_dir(&run).unwrap();
    let dir = run.join(name);
    DirBuilder::new().mode(0o700).create(&dir).unwrap();
    check_dir(&dir).unwrap();
    dir
}

#[cfg(feature = "m1-test")]
pub struct Launch { pub data: PathBuf, pub broker: PathBuf }

#[cfg(feature = "m1-test")]
pub static LAUNCH: std::sync::OnceLock<Launch> = std::sync::OnceLock::new();

#[cfg(feature = "m1-test")]
pub fn prepare() -> Result<(), &'static str> {
    let single = |flag: &str| {
        let mut values = std::env::args().filter_map(|s| s.strip_prefix(flag).map(PathBuf::from));
        let path = values.next().ok_or("missing test option")?;
        if values.next().is_some() { return Err("duplicate test option"); }
        Ok(path)
    };
    let data = single("--m1-test-data=")?;
    let broker = single("--m1-test-broker=")?;
    run_path(&data)?;
    let fixture = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap().join(".build/m1-fixture");
    let helper = fixture.join("exchange-helper");
    if broker.as_os_str() != fixture.join("test-broker.mjs").as_os_str() ||
        broker.canonicalize().ok().as_ref() != Some(&broker) ||
        helper.canonicalize().ok().as_ref() != Some(&helper) ||
        fs::read(&broker).map_err(|_| "missing synthetic broker")? != include_bytes!("../../.build/m1-fixture/test-broker.mjs").as_slice() ||
        fs::read(&helper).map_err(|_| "missing synthetic helper")? != include_bytes!("../../.build/m1-fixture/exchange-helper").as_slice() {
        return Err("only the compiled synthetic fixture is accepted");
    }
    DirBuilder::new().mode(0o700).create(&data).map_err(|_| "run already exists or not creatable")?;
    check_dir(&data)?;
    if let Ok(owner)=std::env::var("DSH_TEST_OWNER") {
        use std::io::Write;
        if owner.len()!=32 || !owner.bytes().all(|v| v.is_ascii_hexdigit()) { return Err("invalid isolation marker"); }
        fs::OpenOptions::new().write(true).create_new(true).open(data.join(".test-owner"))
            .and_then(|mut f| f.write_all(owner.as_bytes())).map_err(|_|"cannot record test ownership")?;
    }
    LAUNCH.set(Launch{data,broker}).map_err(|_|"already initialized")
}

#[cfg(feature="m1-test")]
pub fn exercise_window(app: &tauri::AppHandle) {
    use tauri::Manager;
    static START: std::sync::Once = std::sync::Once::new();
    let quit = match std::env::var("DSH_TEST_ACTION").as_deref() {
        Ok("quit") => true,
        Ok("close") => false,
        _ => return,
    };
    START.call_once(|| {
        assert!(app.get_webview("agent").is_some());
        let data = LAUNCH.get().unwrap().data.join("runtime");
        let window = app.get_window("shell").unwrap();
        let path = std::ffi::CString::new(data.as_os_str().as_encoded_bytes()).unwrap();
        extern "C" {
            fn test_window_cycle(shell:*mut std::ffi::c_void, path:*const std::ffi::c_char, quit:bool);
        }
        // Only our own main-thread AppKit window, never global keyboard events.
        unsafe { test_window_cycle(window.ns_window().unwrap(),path.as_ptr(),quit); }
    });
}
