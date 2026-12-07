# DeepSeek 产品架构

日期：2026-11-20。当前仅为客户端基础设施，没有交易功能。

本机 Web 部署（2026-12-07已升rc.5）：`harness.py` → 本地 Node24.12.0/npm 中的官方 Harness0.2.2-rc.5 → Cordis Web profile。数据在 `.dsh/`，运行日志和进程记录在 `.runtime/`，本机依赖/缓存及 `workspace/` 不提交。旧 profile 仍加载项目外品牌插件和外部工作区，详见根 README；本次没有修改功能配置。

独立桌面 App：Tauri 2 Rust 主进程 → App 自带 Node 24.12.0 → 官方 Harness 0.2.2-rc.1 原版 Web profile → WebView。仅监听 127.0.0.1 随机端口，使用结构化启动描述和 HTTP 就绪检查。官方工作区接口在开放网页前初始化 App 数据目录下的 workspace，不改写 HOME。数据、配置、会话、日志和缓存位于 `~/Library/Application Support/com.wenruiwei.tradingagent.deepseek/`。

`harness/` 可能含模型凭据，`runtime/` 和日志可能含本机网页令牌，均不能提交或分享。App 退出会清理自有子进程，不导入旧部署配置、插件或凭据。

未来交易核心：数据 → Agent 决策 → Agent 外部风控 → 模拟盘执行 → 日志/回测。核心库保持普通框架无关代码，Agent 只提供适配器；如何与独立 Claude 产品共享核心库尚未决定。
