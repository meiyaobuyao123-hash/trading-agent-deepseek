fn main() {
    let manifest=std::fs::read_to_string("tauri.conf.json").unwrap();
    let name=manifest.lines().find(|l| l.trim_start().starts_with("\"identifier\":")).unwrap().split('"').nth(3).unwrap();
    assert!(name.ends_with(".licensetest"),"拒绝用体验服务构建销售版本");
    println!("cargo:rerun-if-env-changed=MA_PERSONAL_BUILD");
    let personal = std::env::var("MA_PERSONAL_BUILD").as_deref()==Ok("1");
    assert!(!personal || !cfg!(any(feature="m1-test",feature="license-qa")));
    let identity=if personal {name.strip_suffix(".licensetest").unwrap()}else{name};
    println!("cargo:rustc-env=MONEYAGENT_BUNDLE={identity}");
    #[cfg(not(feature = "m1-test"))]
    {
        let source = "src/browser.m";
        println!("cargo:rerun-if-changed=src/panel.inc");
        println!("cargo:rustc-link-lib=framework=UserNotifications");
        let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap()).join("browser.o");
        println!("cargo:rerun-if-changed={source}");
        assert!(std::process::Command::new("/usr/bin/xcrun")
            .arg("clang").args(if cfg!(feature="license-qa"){vec!["-DMA_QA=1"]}else{vec![]}).args(["-fobjc-arc","-c",source,"-o"]).arg(&out).status().unwrap().success());
        println!("cargo:rustc-link-arg={}",out.display());
    }
    #[cfg(feature = "m1-test")]
    {
        let source = "../scripts/test-actions.m";
        let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap()).join("test-actions.o");
        println!("cargo:rerun-if-changed={source}");
        assert!(std::process::Command::new("/usr/bin/xcrun")
            .arg("clang").args(if cfg!(feature="license-qa"){vec!["-DMA_QA=1"]}else{vec![]}).args(["-fobjc-arc","-c",source,"-o"]).arg(&out).status().unwrap().success());
        println!("cargo:rustc-link-arg={}",out.display());
    }
    tauri_build::build()
}
