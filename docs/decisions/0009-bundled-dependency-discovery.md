# ADR 0009：隔离 App 外的可选依赖发现

日期：2026-12-08。状态：已实施，验证结果见路线图。

## 背景

客户端仍打包 Harness 0.2.2-rc.1。2026-12-07 根 npm 部署升级 rc.5 后，在源码目录内打开 App，官方 `collectInstallationScopePackages` 对未随 App 安装的可选/peer 依赖采用 Node 向上查找。它发现了根部署的 `@deepseek-ai/libreoffice-kit-wasm/package.json`，随后被既有文件读白名单拒绝，启动失败。使用全新、无凭据的应用数据子目录也可复现，排除了现有会话/凭据配置的必要性。

仅拒绝 `file-read-data` 不能阻止 `existsSync` 的发现过程。合成探针确认：`file-read-metadata` 和 `file-read*` 拒绝时 Node 的 `existsSync` 仍返回 true；`file-test-existence` 拒绝才返回 false。失败探针不计为通过。官方 `resolvedProfile/installAnchor` 接口仍使用相同的向上依赖查找，不能当成扫描边界。

另一个问题是旧 App 实例持续运行：Claude 主进程始于 11 月 20 日，DeepSeek 始于 11 月 23 日更新前。单实例机制只唤起旧进程，磁盘上已有新包不等于进程已加载新代码。以后替换或重建安装包前先正常退出；重开后必须验证实际页面与新功能提示。

## 决定

只修改桌面启动器 `desktop/src-tauri/src/trading.rs` 的系统规则，增加：对路径组件 `node_modules`，如果不属于既有数据/资源白名单，则拒绝 `file-test-existence`。官方加载器因此把外部候选视为不存在，继续使用独立安装，不改 Harness 包源码、依赖版本、HOME 或 profile 配置，不安装补缺插件。

既有读写白名单、Mach/Keychain、task port、Apple Events、trading 目录和回环/全部 IPv6 出站拒绝完全保留。没有放开项目根目录或外部插件。App 数据中原本允许的目录及 App 内 Harness 资源仍可发现依赖；Node 可执行文件仍是精确只读例外。

增加结构断言，以及显式运行的 Rust 合成集成测试：包内合成 manifest 可发现且可读，包外合成 manifest 不可发现且不可读。集成测试不访问真实凭据或日志。

## 后果与边界

- App 即使位于带另一套 node_modules 的项目树下，也不应借用外部可选依赖；文件权限变得更严格。
- 如未来功能确实需要未打包依赖，必须显式评估并打包，不通过开放父目录解决；当前未增加 Computer Use 或交易能力。
- macOS SBPL 的实际行为需要系统测试，字符串断言不能替代；原 M1/PTY/网络与真实嵌入页面继续回归。
- 正式会话、凭据及旧诊断数据均保留。开发助手不发送模型请求；真实联网搜索和持久模型会话由用户自行验收。

## 验证记录

在 desktop/ 下使用现有 CARGO_HOME/CARGO_TARGET_DIR 缓存及 --locked --offline，未更新依赖：

- `cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked --offline`：6通过，5默认忽略。分别显式运行 `sandbox_hides_external_optional_dependencies`、`export_network_profile`、`sandbox_bundled_pty`（`-- --ignored`）：各1通过。原全套跨用户目录金丝雀与合成Keychain项本轮未跑。
- `node scripts/test-network.mjs`：两profile共12项全部通过；只用自建服务及example.com，不访问既有3080服务。
- 按 desktop/README 的既有测试配置构建后，`node scripts/test-web-regression.mjs`：1 spec/2测试通过，退出后App/Harness/Broker均消失且端口释放。首跑忘加 `--config src-tauri/tauri.test.conf.json`，automation能力被拒导致2失败；未改生产能力来修测试，补齐测试配置重测通过。
- 无m1-test的生产App实际打开原版Harness、通用设置和新会话草稿；设置显示rc.1，不读模型页凭据、不发送消息。正常退出后本包所有进程消失、端口释放。DMG重生成且hdiutil verify通过（588.18 MiB），仍未签名/公证。
- 初步启动探针一次路径替换漏掉子目录，错误地触发uv_cwd拒绝；修正后复现真正的父目录依赖错误。另一HTTP探针没有保留认证Cookie，重定向后401不算就绪通过；最终以真实生产页面及M1回归作为验收。
