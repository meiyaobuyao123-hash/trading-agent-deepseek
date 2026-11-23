# 0005：Harness 子进程采用文件白名单

日期：2026-11-23。状态：已实施；仅修改桌面客户端启动器，不修改官方 Harness 包、旧部署或共享层版本。

## 背景与决定

原 profile 只拒绝本 App 的 `trading/` 和用户 Keychains 文件，其他用户文件仍可访问。现在对 `/Users`、`/Volumes`、`/private/tmp`、`/private/var/folders`、`/private/var/root` 下的 `file-read-data` 默认拒绝，只例外允许下表；所有位置的 `file-write*` 默认拒绝，只例外允许数据子目录与三个 PTY 设备规则。保留 security/secd/SecurityServer/taskgated 的 Mach 查找拒绝、task port 和 Apple Events 拒绝，以及 `trading/`、Keychains 的显式拒绝。

这不是全系统读取白名单：系统运行时所在的 `/System`、`/usr`、`/Library` 等位置仍可读。profile 只约束 Harness 及其后代，不套在 Rust 主程序、交易所 Broker 或 WKWebView 上；没有关闭系统或 Webview 内置安全机制，没有修改 HOME。

## 最终白名单及依据

数据基址由 App 当前运行模式决定：正式版为 `~/Library/Application Support/com.wenruiwei.tradingagent.deepseek/`，无 Key 诊断及 M1 验证使用其各自子目录。只允许逐项子目录，**不允许整个数据基址**。

| 相对数据目录 | 权限 | 用途与依据 |
| --- | --- | --- |
| `harness/` | 读写 | `DSH_HOME`；Harness profile、会话及配置的自身存储。全新基线启动观测到创建条目。包含敏感数据，不进入 Git。 |
| `agents/` | 读写 | 现有启动器分配的 `DSH_AGENTS_HOME`，用于共享 Agent 定义。基线为空，按已有目录契约保留，未宣称此次观测到实际写入。 |
| `config/` | 读写 | `XDG_CONFIG_HOME`，隔离进程配置；基线为空，按已有目录契约保留。 |
| `cache/` | 读写 | `XDG_CACHE_HOME`、`COREPACK_HOME=cache/corepack`、`npm_config_cache=cache/npm`；基线为空，按已有缓存契约保留。 |
| `data/` | 读写 | `XDG_DATA_HOME`，隔离进程数据；基线为空，按已有目录契约保留。 |
| `state/` | 读写 | `XDG_STATE_HOME`，隔离进程状态；基线为空，按已有目录契约保留。 |
| `tmp/` | 读写 | `TMPDIR`，临时输出和运行文件；基线启动观测到创建条目，替代系统临时目录。 |
| `workspace/` | 读写 | 官方默认工作区接口和子进程 cwd、终端 cwd；金丝雀读写与真实终端验证。 |
| `runtime/` | 读写 | 现有 `DSH_DESKTOP_DESCRIPTOR` 对应的启动描述文件；基线观测到条目。内容可能含网页令牌，不读取或提交。 |
| `logs/` | 读写 | 应用分配的运行日志目录，启动器预先打开继承的日志句柄；基线观测到条目与打开句柄，不读取日志原文。 |

| 其他路径 | 权限 | 用途与边界 |
| --- | --- | --- |
| 实际 bundle 的 `Contents/Resources/runtime/node/bin/node` | 仅此文件可读 | 自带 Node；用 `canonicalize()` 的实际位置，不假设 App 装在 `/Applications`。 |
| 实际 bundle 的 `Contents/Resources/runtime/harness/` | 只读子树 | 官方 Harness、依赖、原生 PTY 模块及桌面入口。桌面上的发行 App 实测可用；不开放整个 Resources，也不开放 `runtime/trading/`。 |
| `/dev/null` | 可写 | 标准空设备。 |
| `/dev/ptmx` | 可写 | PTY 分配。 |
| 正则 `^/dev/ttys[0-9A-Za-z]+$` | 可写 | 仅 PTY 从设备名；自带 Node/node-pty 实测设备 `/dev/ttys001`，GUI zsh 实测可交互。 |

`trading/` 不在任何例外中，且有显式读写拒绝；同级 `webview/`、其他 App、Documents、Desktop、系统临时目录均没有写入例外。路径以 JSON 字符串转义后生成 SBPL，覆盖空格、引号、反斜线和控制字符。用户可访问的旧外部工作区、宿主 shell 配置和历史记录均未加入白名单。

## 验收记录

本轮只读取源代码、自己生成的测试元数据和合成文件；未读取真实 Documents、`.ssh`、`.dsh/`、Claude 应用数据、Keychain、日志原文或 `connections.json`。Keychains 中的探针是普通自建文件，不是钥匙串项。未填写凭据、调用模型或交易所私有接口。

| 项目 | 修改前 | 修改后 |
| --- | --- | --- |
| 默认 `cargo test --locked` | 2 通过、1 忽略 | 6 通过、3 忽略；新增 4 项 profile 单元测试 |
| 原有 M1 WDIO（串行） | 1 spec 通过，23.1 秒 | 1 spec 通过，16.7 秒；含真实 Harness HTTP 就绪、嵌入、回环地址和网页 IPC 隔离检查 |
| `sandbox_canary_access` 单独运行 | 不适用 | 14 个读写场景全部符合预期；禁止项均为 EPERM，非文件不存在 |
| `sandbox_bundled_pty` 单独运行 | 不适用 | 自带 Node/node-pty + `/bin/sh` 合成输出成功，退出码 0 |
| 无 Key 发行版 GUI | 不适用 | HTTP 就绪；原版设置打开；新会话草稿页可进入；zsh 终端输出合成标记；正常退出后本次诊断 App、Broker、Harness、shell 全部回收，端口释放 |
| 真实模型会话 / 持久会话创建 | 未执行 | 未执行；没有发送首条消息。新会话草稿入口可用不等于已验证持久会话 |
| 旧 Keychain 项读取集成测试 | 默认忽略 | 保持忽略，遵守本轮不操作钥匙串项的限制；两个新集成测试默认忽略后按名称分别显式运行通过 |

执行命令（在 `desktop/`，使用现有本地依赖，无升级）：

```sh
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked
# 以下两项分别显式运行，不能用 --ignored 无筛选运行旧钥匙串测试
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked sandbox_canary_access -- --ignored --nocapture
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked sandbox_bundled_pty -- --ignored --nocapture
```

M1 按现有说明准备 `m1-test` 构建后，从共享仓库串行运行 `node node_modules/@wdio/cli/bin/wdio.js run scripts/wdio.conf.mjs`。仅使用本次新建的隔离测试数据和合成接口响应；共享仓库源码与依赖 SHA 没有更改。测试前的诊断和 M1 数据只做不透明目录重命名备存，测试后已恢复；没有删除正式数据。合成金丝雀由测试创建并自行删除。

失败尝试如实记录：PTY 集成测试最初把 cargo 的工作目录当作 desktop 根目录而找不到资源，改用 `CARGO_MANIFEST_DIR` 后通过；一次受限执行环境的默认 cargo 测试因无法枚举进程导致原进程清理断言失败，在普通用户环境重跑后 6 项通过。未修改该原有测试或放宽生产规则。

## 系统拒绝记录与影响

仅筛选本轮诊断进程 PID 的系统沙箱事件，即时提取操作类型与路径；没有保存或输出日志原文。查询成功，得到以下去重记录，另有 2 条非文件或不能提取路径的记录未保留原文：

| 操作 | 路径 |
| --- | --- |
| `file-read-data` | `/Users/wenruiwei/.CFUserTextEncoding` |
| `file-read-data` | `/Users/wenruiwei/.zshrc` |
| `file-read-data` | `/Users/wenruiwei/.zsh_history` |
| `file-write-create` | `/Users/wenruiwei/.zsh_history.LOCK` |
| `file-write-data` | `/dev/dtracehelper` |

这些路径均保持拒绝。宿主 zsh 历史锁出现不可用提示，但基础 Web、设置及终端合成命令仍可用；没有发现所测功能必须访问白名单外用户目录的阻塞。终端不再加载宿主 `.zshrc` 或读写宿主历史，依赖宿主插件/配置的工具不在本次验证范围。若以后确有必需外部依赖，应先停止并提交新决定，不能自动扩大白名单。

## 后果与未覆盖范围

Agent/终端读取任意用户文件的能力被收紧，直接打开外部工作区不再受支持。应用数据中的 Harness 自有配置仍由 Harness 正常管理；本轮没有查看其凭据。原版 Harness 的内部安全设置保持不变，新增的是外层子进程文件权限限制。

本次未执行真实 Key、模型请求、交易所私有请求、正式 reset 删除、钥匙串项读写或完整内核 GUI 写入审计。系统拒绝日志是本次观察记录，不是全系统审计的替代品；未签名/未公证和同用户恶意程序等已有限制不在本次解决范围。
