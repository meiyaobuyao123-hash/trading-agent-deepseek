//! Handle target=_blank outside the agent. Never create a privileged WebView.
use std::net::{IpAddr, ToSocketAddrs};
use tauri::{AppHandle, Manager, Url};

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
    !ips.is_empty()
        && ips.into_iter().all(|ip| {
            public(ip) || matches!(ip,IpAddr::V4(v) if matches!(v.octets(), [198,18..=19,_,_]))
        })
}
fn notify(app: &AppHandle, label: &str, blocked: bool) {
    if let Some(view) = app.get_webview(label) {
        // No URL or platform error text crosses back into the agent page.
        let notice = if blocked {
            "链接地址未通过安全检查，已拒绝打开。"
        } else {
            "无法打开链接，请检查默认浏览器后重试。"
        };
        let _=view.eval(format!(r#"(()=>{{
          const n=document.createElement('div');
          n.setAttribute('role','status');
          n.textContent='{notice}';
          n.style.cssText='position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#24272c;color:white;padding:10px 16px;border-radius:8px;z-index:2147483647;pointer-events:none';
          document.body.append(n);setTimeout(()=>n.remove(),4000)
        }})()"#));
    }
}
pub fn intercept(
    app: AppHandle,
    label: &'static str,
    url: Url,
) -> tauri::webview::NewWindowResponse<tauri::Wry> {
    std::thread::spawn(move || {
        if !allowed(&url, |name, port| {
            (name, port)
                .to_socket_addrs()
                .map(|addrs| addrs.map(|a| a.ip()).collect())
                .unwrap_or_default()
        }) {
            notify(&app, label, true);
            return;
        }
        #[cfg(not(any(test, feature = "m1-test")))]
        if let Ok(value) = std::ffi::CString::new(url.as_str()) {
            extern "C" {
                fn moneyagent_external(link: *const std::ffi::c_char) -> bool;
            }
            if unsafe { moneyagent_external(value.as_ptr()) } {
                return;
            }
        }
        #[cfg(feature = "m1-test")]
        if url.as_str() == "https://1.1.1.1/portal-link-test" {
            if let Some(launch) = crate::test_isolation::LAUNCH.get() {
                let _ = std::fs::write(launch.data.join("runtime/public-link"), url.as_str());
                return;
            }
        }
        notify(&app, label, false);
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
        if(url.origin===location.origin && url.protocol===location.protocol)return false;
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
pub fn navigation(app: &AppHandle, label: &'static str, u: &Url, port: u16, prefix: &str) -> bool {
    if u.as_str().starts_with(prefix) {
        if let Some((_, v)) = u.query_pairs().find(|(k, _)| k == "href") {
            if let Ok(destination) = Url::parse(&v) {
                let _ = intercept(app.clone(), label, destination);
            } else {
                notify(app, label, true);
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
    fn proxy_dns_only() {
        let link = Url::parse("https://quotes.example/path").unwrap();
        for address in ["198.18.0.0", "198.18.123.9", "198.19.255.255"] {
            let ip: IpAddr = address.parse().unwrap();
            assert!(allowed(&link, |_, _| vec![ip]));
            let direct = Url::parse(&format!("http://{address}/")).unwrap();
            assert!(!allowed(&direct, |_, _| panic!(
                "literal IP must not resolve"
            )));
            assert!(!allowed(&link, |_, _| vec![
                ip,
                "127.0.0.1".parse().unwrap()
            ]));
        }
        assert!(!allowed(
            &Url::parse("http://[::ffff:198.18.0.1]/").unwrap(),
            |_, _| vec![]
        ));
        assert!(!allowed(&link, |_, _| vec![]));
    }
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
