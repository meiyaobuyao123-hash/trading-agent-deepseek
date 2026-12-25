fn main() {
    #[cfg(not(feature = "m1-test"))]
    {
        let source = "src/browser.m";
        let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap()).join("browser.o");
        println!("cargo:rerun-if-changed={source}");
        assert!(std::process::Command::new("/usr/bin/xcrun")
            .args(["clang","-fobjc-arc","-c",source,"-o"]).arg(&out).status().unwrap().success());
        println!("cargo:rustc-link-arg={}",out.display());
    }
    #[cfg(feature = "m1-test")]
    {
        let source = "../scripts/test-actions.m";
        let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap()).join("test-actions.o");
        println!("cargo:rerun-if-changed={source}");
        assert!(std::process::Command::new("/usr/bin/xcrun")
            .args(["clang","-fobjc-arc","-c",source,"-o"]).arg(&out).status().unwrap().success());
        println!("cargo:rustc-link-arg={}",out.display());
    }
    tauri_build::build()
}
