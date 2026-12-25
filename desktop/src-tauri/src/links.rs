//! Handle target=_blank outside the agent. Never create a privileged WebView.
use std::net::{IpAddr, ToSocketAddrs};
use tauri::Url;

fn public(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v) => {
            let [a, b, c, _] = v.octets();
            !v.is_private()
                && !v.is_loopback()
                && !v.is_link_local()
                && !v.is_documentation()
                && a != 0
                && a < 224
                && !(a == 100 && (64..=127).contains(&b))
                && !(a == 198 && (b == 18 || b == 19))
                && !(a == 192 && (b == 0 && c == 0 || b == 88 && c == 99))
        }
        IpAddr::V6(v) => {
            let [a, b, ..] = v.segments();
            a & 0xe000 == 0x2000
                && a != 0x2002
                && !(a == 0x2001 && (b < 0x200 || b == 0xdb8))
                && a != 0x3fff
        }
    }
}
fn allowed(url: &Url, resolve: impl FnOnce(&str, u16) -> Vec<IpAddr>) -> bool {
    if !matches!(url.scheme(), "http" | "https")
        || !url.username().is_empty()
        || url.password().is_some()
    {
        return false;
    }
    let Some(host) = url.host_str() else {
        return false;
    };
    let host = host.trim_end_matches('.');
    let plain = host.trim_matches(['[', ']']);
    if let Ok(ip) = plain.parse::<IpAddr>() {
        return public(ip);
    }
    if !host.contains('.')
        || [".local", ".localhost", ".internal", ".home.arpa"]
            .iter()
            .any(|s| host.ends_with(s))
    {
        return false;
    }
    let ips = resolve(host, url.port_or_known_default().unwrap());
    !ips.is_empty() && ips.into_iter().all(public)
}
pub fn intercept(url: Url) -> tauri::webview::NewWindowResponse<tauri::Wry> {
    std::thread::spawn(move || {
        if !allowed(&url, |name, port| {
            (name, port)
                .to_socket_addrs()
                .map(|addrs| addrs.map(|a| a.ip()).collect())
                .unwrap_or_default()
        }) {
            return;
        }
        #[cfg(not(any(test, feature = "m1-test")))]
        if let Ok(value) = std::ffi::CString::new(url.as_str()) {
            extern "C" {
                fn moneyagent_open(link: *const std::ffi::c_char, safari: bool) -> bool;
            }
            unsafe {
                moneyagent_open(value.as_ptr(), false);
            }
        }
        #[cfg(feature = "m1-test")]
        if url.as_str() == "https://1.1.1.1/portal-link-test" {
            if let Some(launch) = crate::test_isolation::LAUNCH.get() {
                let _ = std::fs::write(launch.data.join("runtime/public-link"), url.as_str());
            }
        }
    });
    tauri::webview::NewWindowResponse::Deny
}
// On WKWebView, the navigation delegate can run before the new-window delegate.
// Convert only a live user gesture into a one-window handoff. Never allow the
// public site to replace the local agent or its authenticated context.
pub fn capture() -> (String, String) {
    let mut nonce = [0u8; 24];
    unsafe { libc::arc4random_buf(nonce.as_mut_ptr().cast(), nonce.len()) }
    let nonce: String = nonce.iter().map(|b| format!("{b:02x}")).collect();
    let prefix = format!("https://external.moneyagent.invalid/{nonce}?");
    let js = r#"(()=>{
      if(window!==top)return;
      const handoff=(raw)=>{
        const url=new URL(raw,location.href);
        if(!['http:','https:'].includes(url.protocol)||url.origin===location.origin)return false;
        location.assign('__PREFIX__'+new URLSearchParams({href:url.href}));
        return true;
      };
      addEventListener('click',e=>{
        const link=e.composedPath().find(n=>n instanceof HTMLAnchorElement);
        if(e.isTrusted&&link&&link.href&&handoff(link.href)){
          e.preventDefault();e.stopImmediatePropagation();
        }
      },true);
      const original=window.open.bind(window);
      window.open=(url,...args)=>{
        if(url&&navigator.userActivation?.isActive&&handoff(url))return null;
        return original(url,...args);
      };
    })()"#
        .replace("__PREFIX__", &prefix);
    (js, prefix)
}
pub fn navigation(u: &Url, port: u16, prefix: &str) -> bool {
    if u.as_str().starts_with(prefix) {
        if let Some((_, v)) = u.query_pairs().find(|(k, _)| k == "href") {
            if let Ok(destination) = Url::parse(&v) {
                let _ = intercept(destination);
            }
        }
        return false;
    }
    u.scheme() == "http" && u.host_str() == Some("127.0.0.1") && u.port() == Some(port)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn external_destinations() {
        for bad in [
            "http://127.1",
            "http://0",
            "http://[::1]",
            "https://[::ffff:127.0.0.1]",
            "https://10.4.3.2",
            "file:///tmp",
            "https://printer.local",
            "https://user:pass@public.example",
            "http://100.64.1.1",
            "http://192.168.0.2",
            "http://169.254.2.1",
        ] {
            assert!(!allowed(&Url::parse(bad).unwrap(), |_, _| vec!["1.1.1.1"
                .parse()
                .unwrap()]));
        }
        let link = Url::parse("https://public.example/test").unwrap();
        assert!(allowed(&link, |_, _| vec!["1.1.1.1".parse().unwrap()]));
        assert!(!allowed(&link, |_, _| vec![]));
        assert!(!allowed(&link, |_, _| vec![
            "1.1.1.1".parse().unwrap(),
            "::1".parse().unwrap()
        ]));
    }
}
