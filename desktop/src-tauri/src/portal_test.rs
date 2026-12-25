// Compiled only into a fixture-verified isolated app. This socket is inherited,
// not a listener. Ephemeral login codes never enter argv, stdout or files.
use super::*;
use serde_json::json;
use std::{
    io::{BufRead, BufReader},
    os::{fd::FromRawFd, unix::net::UnixStream},
};
pub static TICKS: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
pub static SHELL_LOADS: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
pub fn enabled() -> bool {
    std::env::var("DSH_TEST_ACTION").as_deref() == Ok("dual")
}
pub fn control(app: tauri::AppHandle) {
    let fd: i32 = std::env::var("DSH_TEST_PIPE").unwrap().parse().unwrap();
    assert!(fd > 2);
    let mut pipe = unsafe { UnixStream::from_raw_fd(fd) };
    pipe.peer_addr().unwrap();
    thread::spawn(move || {
        for line in BufReader::new(pipe.try_clone().unwrap()).lines() {
            let Ok(cmd) = line else { break };
            let service = app.state::<Arc<portal::Portal>>();
            let win = app.get_window("shell").unwrap();
            let result = match cmd.as_str() {
                "issue" => json!(service.issue().ok()),
                "status" => json!({"portal":service.local("status").unwrap(),
                  "visible":win.is_visible().unwrap(),"ready":app.state::<Arc<DesktopState>>().agent_ready.load(Ordering::SeqCst),
                  "ticks":TICKS.load(Ordering::SeqCst),"shellLoads":SHELL_LOADS.load(Ordering::SeqCst),
                  "loads":CHAT_FINISHED.load(Ordering::SeqCst),
                  "menu":app.menu().unwrap().get("portal-menu").unwrap().as_submenu().unwrap().get("openBrowser").unwrap().as_menuitem().unwrap().text().unwrap()}),
                "show" => {
                    portal::show(&app);
                    json!(true)
                }
                _ => {
                    let action = std::ffi::CString::new(cmd).unwrap();
                    let path = std::ffi::CString::new(
                        test_isolation::LAUNCH
                            .get()
                            .unwrap()
                            .data
                            .join("runtime")
                            .as_os_str()
                            .as_encoded_bytes(),
                    )
                    .unwrap();
                    app.run_on_main_thread(move || {
                        extern "C" {
                            fn portal_probe(
                                shell: *mut std::ffi::c_void,
                                dir: *const std::ffi::c_char,
                                action: *const std::ffi::c_char,
                            );
                        }
                        unsafe {
                            portal_probe(win.ns_window().unwrap(), path.as_ptr(), action.as_ptr())
                        };
                    })
                    .unwrap();
                    json!(true)
                }
            };
            if writeln!(pipe, "{result}").is_err() {
                break;
            }
        }
    });
}
