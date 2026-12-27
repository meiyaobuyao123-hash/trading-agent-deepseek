# MoneyAgent 0.10.0

本分支为待审候选包。保留已安装版本，审查通过且用户明确要求安装后才能执行换版操作。0.9.0 不再单独安装。

## 兼容性与回退

客户端与本机网页使用同一套 Harness。新框架变更工作区存储和会话格式，切勿用旧应用直接打开新数据。安装前 `scripts/deployment.py` 校验安装盘指纹和应用版本，正常退出后在相邻目录完整备份数据，并逐项核对。退回时使用脚本输出的编号保留新版数据、恢复备份与旧应用。升级后产生的会话不会自动合入旧版。请参阅 [兼容与退回](../docs/decisions/0017-harness-040.md)。

若提示凭据服务启动失败，请先确认数据有备份，并检查凭据文件的持有人、格式和权限。仅文件所有者可读写。必要时从自己的可信备份恢复，不向他人发送其内容。

## 查询同花顺行情

将 MoneyAgent 放在“应用程序”目录。第一次打开时，本机助手尝试导入已有同花顺配置。验证通过才会保存，旧文件保留不动。请在“设置 → 数据源”看八类自检结果。如果首次导入时断网，联网后重启即可再试。删除后不会自动重新导入。浏览器和客户端共用这份状态，手动录入仅在本机原生窗口内进行。不要把凭据粘贴到聊天或网页。

在聊天中试问“查 600519.SH 最近 20 个交易日的日线和 RSI14，注明最后一根收盘日期”。也可以查询证券代码、实时报价、财务数据、涨停、龙虎榜、新闻和条件选股。日期按北京时间处理。使用范围、额度和凭据隔离见 [ADR 0016](../docs/decisions/0016-ths.md)。

## 查询公开行情

打开 Agent 后可问“BTC 一小时线最近的 RSI 是多少”或“比较币安现货与永续的 ETH 报价”。默认查 Hyperliquid 主市场永续。显式指定币安后支持 BTC、ETH、SOL、BNB、XRP、DOGE、ADA、AVAX、LINK、LTC 的 USDT 现货和标准 U 本位永续。现货用最新成交价，永续用标记价。盘口覆盖不够、尚未收盘、时间缺失、暂不支持或查询失败时应明确说明。无需提供交易所凭据。

网页和客户端共用同一行情进程。公开行情不提供账户、下单、策略、提醒接口。不要用网页搜索数字填补查询失败，也不要用两个计价币的价差推断可执行收益。详见 [ADR 0014](../docs/decisions/0014-public-market.md)。

行情时刻附带 Mac 本机时区偏移，资金费率按 UTC 日期分组。带 Pct 后缀的值已经是百分数，例如 -1.173 表示 -1.173%。币安批量概览最多四个请求同时在途，单个币种失败时会列出未取得的币种。结算周期核对结果保存一小时。

交易会话从预设继承指定的 39 个工具。外链允许域名解析到代理的虚拟 IPv4 地址，直接输入 198.18.0.0/15 中的地址仍被拒绝。被拦截或提交默认浏览器失败时，聊天区会短暂显示原因。详见 [ADR 0015](../docs/decisions/0015-session-tools-and-links.md)。

## 在本机浏览器打开

运行客户端，在“网页版”菜单点“在浏览器中打开”或“用 Safari 打开”，也可以到“设置 → 网页版”点“打开”。首次登录链接只用一次，60 秒有效。请勿复制或分享。浏览器标签为 MoneyAgent。浏览器与客户端共用会话和只读账户，网页请求连接或更换 Key 时请回到客户端完成录入。更换前须确认断开原连接。

关闭窗口只隐藏应用，点击 Dock 图标恢复。⌘Q 会让网页停止显示数据。重启后从菜单重新打开。看到端口占用提示时客户端仍能使用，请勿向占用该端口的其他程序提供数据。正式端口 3090，测试端口 3190，仅监听本机。旧 3080 网页版独立。

## 构建与测试

需在 dist 下保留 0.2.2-task15 的旧名应用和 0.2.3 的 MoneyAgent.app 作为只读基线。缺少对照包或比对失败会阻止打包。已准备好锁定依赖的本机可以执行 `python3 -B scripts/build.py --cached --app-only` 构建并校验应用，省略 `--app-only` 才制作磁盘映像。双入口验证使用独立测试包和全新的合成目录。构建后在 desktop 下运行 `DSH_UI_SEPARATE_TARGET=1 python3 -B scripts/test-portal.py`。运行 `node --test scripts/test-web-units.mjs` 可离线验证网页入口，构建和隔离条件见总仓库 `docs/reports/step-1a-final.md`。

## 运行组件

个人交易研究助手，基于 DeepSeek Harness。应用标识保持 `com.wenruiwei.tradingagent.deepseek`，测试版 `MoneyAgent Test` 沿用独立的 .test 标识。
当前壳层固定浅色。新图标和名称通过打包配置、官方槽位和语言扩展实现。独立部署的 3080 网页未改动。内页浏览器标题和服务就绪检查仍用 DeepSeek Harness。

从本目录执行 `./scripts/build-mac.sh`，生成 `target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app` 及 `dist/MoneyAgent_0.10.0_aarch64.dmg`。保留 0.2.0 和任务 1.5 对照包。构建命令不会自动安装。不要同时启动两个版本，勿删除数据目录或钥匙串。

品牌复核按顺序运行 `python3 -B scripts/check-brand.py`、`python3 -B scripts/test-brand.py --brand`、`python3 -B scripts/test-isolation.py` 和 `python3 -B scripts/test-upgrade.py`。须先构建独立 m1-test 包和合成助手。本轮使用 `DSH_UI_SEPARATE_TARGET=1` 和 `target/ui-review`。旧版 `--baseline` 只能在保留改名前的隔离测试包和相配的合成助手时运行，切勿替换为正式版。

### 改名时的钥匙串兼容检查

`scripts/build.py` 为 exchange-helper 单独保留旧内部名称 DeepSeek Trading Agent，外层产品名称使用 MoneyAgent。构建后先运行 `python3 -B scripts/check-brand.py`，它会检查助手与 0.2.2-task15 对照包的内容逐字节相同。出现差异应暂停交付，不要手动替换文件或变更授权。

先确认没有系统授权对话框占据前台、正式版已退出，再运行 `python3 -B -u scripts/test-upgrade.py quit close`。两条窗口检查通过后，使用同一次编译的合成探针在旧路径创建本轮随机项、新路径禁止交互地读取，再从旧路径清理。三个状态均应为 0，隔离-10 应为“一致”。若读取失败，记录状态并停下。测试从不要求授权访问已有条目。

当前客户端单独使用 Harness 0.4.0-rc.1、Node 24.24.0 和 trading 预设。新会话有澄清问题、搜索、读网页、行情概览、K 线、盘口、资金费率和八个同花顺工具。另有 24 个只读查询、草稿、模拟策略和判断记录等工具。不能真实下单。构建与隔离验收见下文和 [ADR 0010](../docs/decisions/0010-trading-profile.md)。旧 3080 部署保持独立，以下早期版本记录不代表当前验收步骤。

# 0.2.0新增：独立导航和只读资产


## 只读交易所功能（M1）

共享实现来自私有 trading-core 仓库，通过 package.json/package-lock.json 中的完整 Git 提交锁定；不用旁边文件夹的运行时代码。支持币安现货、币安 U 本位、OKX 交易账户和 Hyperliquid 永续观察。没有下单、撤单、划转或提现入口。

导航为 Agent（⌘1）、交易所（⌘2）、资产（⌘3）、设置（⌘,）。设置支持跟随系统、浅色、深色；刷新固定前台30秒/后台120秒。先在交易所创建专用只读凭据，再通过 macOS 原生安全面板粘贴。Hyperliquid只填主钱包公开地址，标注“观察模式（只读）”。

币安测试网明确显示“测试网无法校验权限（测试网无真实资金）”；实盘必须取得完整权限证据、无提现和写权限才保存，未知即拒绝。每个连接的环境不可修改，换环境必须重填重验；两个客户端的连接和钥匙串项彼此独立。

凭据仅保存在本产品 bundle id 加 `.trading` 的 macOS 钥匙串服务中，经匿名管道只供只读 Broker 使用；Agent、模型、Harness 网页、日志和连接缓存拿不到凭据。资产页显示原币余额、持仓、普通挂单、报价币分组及同所公开价格换算的USDT估算；缺价/过期排除并提示，不代表可提现金额。普通挂单不覆盖全部条件/算法订单，OKX满100项会提示列表不完整。

新数据在应用数据目录 `trading/`：`connections.json`（非秘密连接与24小时内资产缓存）、`audit.log`（事件枚举和随机连接编号）。资产和观察地址也是隐私数据，不上传或提交。真实测试网 Key 和真实模型会话由使用者人工验收。

原版Harness位于原生子Webview，交易所页面使用独立本地界面，远端Harness没有Tauri命令权限。备用独立窗口预计需1～2个开发日调整焦点和回归，连接层无需重写。Tauri锁定2.12.7。

---

# DeepSeek Harness Mac 客户端

第一版使用 Tauri 2 包装 DeepSeek Harness 自带的原版网页界面，不包含 `deepbyte-brand`，没有交易数据接口或交易功能。它与上一级目录的现有部署相互独立，不导入原有配置、会话或凭据。

## 构建

需要 Apple 芯片 Mac、Xcode 命令行工具、Rust stable（本次环境为 rustc/cargo 1.100.0）和 Python 3。构建不依赖本机的 Node 或 pnpm：脚本下载并校验官方 Node，再使用这份 Node 自带的 npm 准备依赖。

在本目录运行一条命令：

```sh
bash scripts/build-mac.sh
```

构建时需要网络。脚本依次校验官方 Node `24.24.0 darwin-arm64` 的 SHA-256、按锁文件安装 `@deepseek-ai/dsh@0.4.0-rc.1` 与 Tauri CLI、实际启动 PTY 测试程序检查原生模块兼容性、构建 `.app`，最后使用系统 `hdiutil` 生成压缩 `.dmg`。首次准备后续构建所需的下载和编译缓存均在本目录 `.build/` 与 `target/` 内。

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

关闭主窗口会隐藏它，使用“退出”结束 App。App 会请求 Harness 正常退出，并清理自己创建的进程组及其子进程；超过宽限期仍未结束的自有进程会被强制清理。操作系统文件锁保证只运行一个实例。不要手工删除仍在使用的数据目录。

## 应用身份与数据

App 显示名称和 bundle id 统一配置在 `src-tauri/tauri.conf.json`，代码从该配置获取名称和数据目录。当前名称为 `MoneyAgent`，bundle id 为 `com.wenruiwei.tradingagent.deepseek`。改 bundle id 会使用另一个数据目录，不会自动迁移已有数据。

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
- 此前原版 App 约 839 MiB；本次M1内容约918 MiB、DMG约594 MiB，后续需要瘦身（裁剪依赖等），本次不处理。
- 早期测试版曾沿用 Harness 的 Documents 默认工作区策略。修正后会拒绝继续使用这种异常默认登记，不会自动迁移或清理外部目录；本次已按用户授权清除客户端自身的测试数据，完成全新安装与重启验证。
- 这是原版网页界面的桌面入口，尚未开发交易能力。不要在验证中发送模型请求。
- 正常退出会清理后端，关闭窗口继续提供服务；强制终止整个操作系统、断电等情况无法执行完整的退出回调。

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

## 无密钥发行诊断

固定诊断目录可能已有账户文件。自动测试只允许全新独立测试根和测试标识，禁止启动正式 App 或使用 `--diagnostic-no-key`。

## M1验收记录

共享层运行版本锁定b668a43，两个产品独立凭据。核心33项测试行覆盖率98.77%、两端扩展UI/错误/离线/退出与公开契约通过。完整证据、12张截图、人工清单和GUI全量写入审计限制见trading-core/docs/test-report-m1.md，不声称已经执行真实Key或模型请求。

## 2026-12-08 启动修复与更新检查

正常退出旧实例后再替换/打开新包；单实例机制不会热更新已经运行的工具或网页。App 放在带有另一套 node_modules 的源码目录中时，现通过 `file-test-existence` 隐藏白名单外依赖，避免官方可选依赖扫描借用父目录。原有文件、网络与钥匙串隔离不放宽，内置 Harness 仍为 0.2.2-rc.1，见[ADR0009](../docs/decisions/0009-bundled-dependency-discovery.md)。

## 当前隔离回归

在 desktop 下完成构建并保留旧版 `dist/0.2.0/DeepSeek Trading Agent.app`，退出正式版。以下步骤使用独立测试 App 和已准备的构建缓存。请串行运行，失败先看汇总，避免反复启动。测试包含自建临时钥匙串项、公开 HTTPS 对照、合成 Broker、独立浏览器与本地替身模型。

```sh
set -eu
export CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" CARGO_NET_OFFLINE=true; if ! command -v cargo >/dev/null; then . "$HOME/.cargo/env"; fi
nodebin="$(python3 -B -c 'import sys;sys.path.insert(0,"scripts");from test_paths import NODE;print(NODE)')"
export PATH="$(dirname "$nodebin"):$PATH"
trap '"$nodebin" scripts/frontend.mjs' EXIT
"$nodebin" scripts/prepare-test-fixture.mjs
"$nodebin" scripts/frontend.mjs --m1-test
"$nodebin" node_modules/@tauri-apps/cli/tauri.js build --debug --features m1-test --config src-tauri/tauri.test.conf.json --target aarch64-apple-darwin --bundles app --no-sign --no-binary-patching --ci -- --locked
"$nodebin" scripts/frontend.mjs
trap - EXIT
python3 -B -u scripts/test-isolation.py
python3 -B -u scripts/test-upgrade.py
```

`test-upgrade.py` 也可分别带 `quit`（版本往返及应用切换、退出）和 `close`（设置页及关窗）执行。只在合成目录中测试。不要手动指定已有的数据目录。测试完成后保留失败现场，最多三个目录。
