# DeepSeek Harness Mac 客户端

第一版使用 Tauri 2 包装 DeepSeek Harness 自带的原版网页界面，不包含 `deepbyte-brand`，没有交易数据接口或交易功能。它与上一级目录的现有部署相互独立，不导入原有配置、会话或凭据。

## 构建

需要 Apple 芯片 Mac、Xcode 命令行工具、Rust stable（本次环境为 rustc/cargo 1.100.0）和 Python 3。构建不依赖本机的 Node 或 pnpm：脚本下载并校验官方 Node，再使用这份 Node 自带的 npm 准备依赖。

在本目录运行一条命令：

```sh
bash scripts/build-mac.sh
```

构建时需要网络。脚本依次校验官方 Node `24.12.0 darwin-arm64` 的 SHA-256、按锁文件安装 `@deepseek-ai/dsh@0.2.2-rc.1` 与 Tauri CLI、实际启动 PTY 测试程序检查原生模块兼容性、构建 `.app`，最后使用系统 `hdiutil` 生成压缩 `.dmg`。首次准备后续构建所需的下载和编译缓存均在本目录 `.build/` 与 `target/` 内。

产物：

```text
target/aarch64-apple-darwin/release/bundle/macos/DeepSeek Trading Agent.app
dist/DeepSeek Trading Agent_0.1.0_aarch64.dmg
```

构建产物、下载的 Node、Cargo/npm 缓存及所有 `node_modules/` 均不提交到 Git。`package-lock.json`、`runtime/package-lock.json` 和 `src-tauri/Cargo.lock` 用于锁定构建依赖。构建不会运行上一级部署的安装命令。

## 运行

打开构建出的 `.app`，或从 `.dmg` 中取出 App 后打开。App 使用自己携带的 Node 和 Harness，首次运行不下载运行时依赖。

启动时先显示加载页，随后官方 Web profile 绑定 `127.0.0.1` 的系统分配端口。启动适配器从官方运行上下文取得端口及认证链接，Rust 通过 HTTP 检查官方认证入口就绪后才加载页面，不解析日志第一行。窗口不会向网页提供 Tauri 原生命令权限。

模型 API Key 由使用者自行在原版界面的“设置 → 模型”填写。构建和验证不填写、读取或导入任何模型凭据。启动适配器在开放网页前，调用官方 `ctx.workspaceRegistry.initializeDefault(resolveDirectory)`，将默认工作区初始化为下面数据目录中的 `workspace/`；重启时复用官方持久化的默认工作区标记，不触发系统 Documents 目录的默认策略。没有改写 HOME，也没有修改 Harness 包源码或安全配置。

关闭主窗口或使用“退出”结束 App。App 会请求 Harness 正常退出，并清理自己创建的进程组及其子进程；超过宽限期仍未结束的自有进程会被强制清理。操作系统文件锁保证只运行一个实例。不要手工删除仍在使用的数据目录。

## 应用身份与数据

App 显示名称和 bundle id 统一配置在 `src-tauri/tauri.conf.json`，代码从该配置获取名称和数据目录。当前名称为 `DeepSeek Trading Agent`，bundle id 为 `com.wenruiwei.tradingagent.deepseek`。改 bundle id 会使用另一个数据目录，不会自动迁移已有数据。

所有由客户端管理的可写数据都位于：

```text
~/Library/Application Support/com.wenruiwei.tradingagent.deepseek/
├── harness/      # DSH_HOME：官方 profile、设置、会话、凭据
├── workspace/    # 本地工作区和 Node 进程工作目录
├── logs/         # 每次启动的 Harness 日志
├── runtime/      # 当前启动的端口、进程及认证入口描述
├── agents/       # DSH_AGENTS_HOME
├── cache/        # XDG、npm、Corepack 缓存
├── tmp/          # 临时文件
├── config/       # XDG 配置
├── data/         # XDG 数据
├── state/        # XDG 状态
├── webview/      # 为 WebView 指定的应用内目录
└── instance.lock # 单实例锁
```

WebView 使用非持久化浏览器存储；设置的持久化由 Harness 的文件存储负责，不依赖浏览器缓存。子进程使用新建的环境变量白名单，不继承调用者的 API Key 环境变量。Harness 的沙箱、访问模式和安全设置保持官方默认。

`harness/` 含敏感凭据；`logs/` 与 `runtime/` 可能包含本机网页访问令牌，不要分享、上传或提交这些目录。排查问题时只分享已脱敏的错误信息。

## 日志与启动失败

启动失败会在加载页显示原因和日志目录。每次启动写入 `logs/harness-<启动编号>.log`，历史日志保留，不会覆盖。日志不作为就绪信号。若需排查，请先退出 App，再查看对应日志；不要打开或分享 Harness 的凭据文件。

## 已知限制

- 第一版仅支持 Apple 芯片 macOS，最低系统版本为 13.5，与内置 Node 的最低版本一致。
- 未使用 Developer ID 签名或苹果公证；本地工具链可能为运行生成临时签名。首次打开若被系统阻止，需要使用者自行在“系统设置 → 隐私与安全性”允许打开。
- 不包含现有部署的品牌插件或外部工作区登记，也不导入其 API Key。
- App 体积约 839 MiB，后续需要瘦身（裁剪依赖等），本次不处理。
- 早期测试版曾沿用 Harness 的 Documents 默认工作区策略。修正后会拒绝继续使用这种异常默认登记，不会自动迁移或清理外部目录；本次已按用户授权清除客户端自身的测试数据，完成全新安装与重启验证。
- 这是原版网页界面的桌面入口，尚未开发交易能力。不要在验证中发送模型请求。
- 普通关闭窗口或退出会清理后端；强制终止整个操作系统、断电等情况无法执行完整的退出回调。

## 验证记录（2026-11-20）

- 构建出 Apple 芯片 `.app` 和 `.dmg`；官方 Node 的 SHA-256 校验及 PTY 原生模块运行检查通过。
- 删除的唯一应用数据目录为 `~/Library/Application Support/com.wenruiwei.tradingagent.deepseek/`，没有删除旧部署或 Documents 下的内容。
- 全新启动时，在发出验证 HTTP 请求之前，真实工作区存储及官方默认标记就已指向应用数据目录下的 `workspace/`；重启后路径和工作区 ID 保持不变。
- 测试 PATH 不含系统 Node，启动描述确认使用 App 资源内的 Node `v24.12.0`。额外的测试文件系统约束只允许写应用数据目录，并禁止读取 Documents；后端启动及 HTTP 页面检查通过。
- 通过 macOS 标准入口以同样不含系统 Node 的 PATH 启动，原生窗口和通用设置页正常；字号 14 改为 15 后重启仍为 15，验证后恢复为 14。
- 第二实例正常退出，不另起后端。主窗口正常退出后，App、自带 Node 和随机端口均已清理，仓库源码校验值未变。
- 按用户授权，对 Documents 目标目录及两个直接子项的元数据做前后比较：没有新增或移除直接项，mtime、ctime、大小和模式均未变化。未打开文件内容、未递归检查，目录元数据不能证明更深层文件的内容未变。
- 旧部署此前的 start/status/stop 回归已通过；本轮没有再次启动会加载外部插件的旧部署，也没有修改其文件或配置。
- 没有填写、读取模型凭据，没有发送模型请求或执行交易。
