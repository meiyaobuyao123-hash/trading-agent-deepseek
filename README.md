# MoneyAgent

基于 DeepSeek Harness 的 Mac 个人交易研究助手。0.10.0 候选包使用 Harness 0.4.0-rc.1、随包 Node 24.24.0。聊天页通过本地品牌插件展示 MoneyAgent，模型和账号服务仍由 DeepSeek 提供。两个入口共用 39 个工具，包括澄清问题、搜索、读网页、[四个公开行情工具](docs/decisions/0014-public-market.md)和[八个同花顺工具](docs/decisions/0016-ths.md)。另有 24 个用于只读数据、策略草稿、模拟盘、提醒及复盘的工具。没有真实交易权限。

- [构建与隔离测试](desktop/README.md) · [路线图](docs/roadmap.md) · [品牌扩展决定](docs/decisions/0012-moneyagent-brand.md)
- 升级兼容性检查保留 exchange-helper 的旧内部名称和二进制内容，合成探针已验证改名后跨路径读取。真实连接仍须由用户自行核对。
- 0.10.0 只供审查。工作区和会话格式有变，禁止让旧框架直接打开新版写过的目录。见 [兼容与退回](docs/decisions/0017-harness-040.md)。
- 从 0.2.4 开始，在设置的“网页版”或菜单中打开同一服务。浏览器标签为 MoneyAgent，关闭窗口后从 Dock 恢复，⌘Q 结束服务。旧 3080 独立运行。见 [本机网页入口](docs/decisions/0013-local-web-entry.md)。

## 历史说明 · 0.2.0 的只读连接与资产

## 客户端启动修复（2026-12-08）

App 放在本项目内时，旧加载器可能发现根 npm 部署的额外可选依赖，随后被文件白名单拒绝。现在额外隐藏白名单外 `node_modules` 的存在性，保持独立打包与原有隔离，不开放项目目录、不升级桌面 Harness。原因和验证边界见 [ADR0009](docs/decisions/0009-bundled-dependency-discovery.md)。

重建或替换 App 前请先正常退出，打开已有实例只会唤起旧进程；重开后检查实际 Harness 页面，不能只看外层窗口是否出现。不要通过删除应用数据、重填 Key 或放宽权限处理空白页。

## 本机 Web 部署升级（2026-12-07）

经用户选择 A，本目录 npm 部署已从 `@deepseek-ai/dsh@0.2.2-rc.1` 升至精确锁定的 `0.2.2-rc.5`（仍为预发布），本机 Node 保持 `v24.12.0`。在本目录运行 `python3 harness.py start/status/stop`；Web 仅监听 `127.0.0.1:3080`，升级验证后保持运行。完整认证链接仅由使用者自行在本机查看，不写入文档。

这次只升级本机 Web：`desktop/` 的 Mac App、内置 Node 和 Harness `0.2.2-rc.1` 均不变。完整 `.dsh`、项目内 workspace、`.runtime/agents` 与部署锁文件已备份到 `.runtime/backups/dsh-2026-12-07-041308/`（不进 Git，不跟随外部链接）。8 个原有会话文件及凭据文件元数据保留，未查看凭据内容或发送模型请求；官方启动流程会重写生成用的 `profiles/web/cordis.yml` 空根配置，其余48个原有数据文件元数据未变。

Computer Use 官方组件已安装但未启用。插件页 GUI 验收未完成：浏览器拒绝本地文件登录入口，普通 HTTP 入口仍要求认证，没有绕过限制或变更访问控制。使用者可自行在本机运行 `python3 harness.py status`，打开输出的完整链接，在“插件 → 更多 → 实验性 → Computer use”检查入口。rc.5 的电脑操作用于 PTC 会话，启用还需手动授予 `DSH Computer Use.app` 辅助功能、屏幕录制及目标应用访问许可；本次不申请这些权限。过程、备份与未测项见 [ADR0008](docs/decisions/0008-local-web-harness-rc5-upgrade.md)。

## 官方联网与回环隔离（2026-11-23）

桌面Harness保持官方deepseek-official搜索/http抓取默认开启；原版界面不变。Agent及其后代在系统层拒绝IPv4回环和全部IPv6出站，覆盖域名及映射回环，HTTP入站仍可用。用户已接受IPv6-only网站不可用；非回环IPv4内网仍有风险。修复前发行版默认可访问本机回环，详见[ADR0007](docs/decisions/0007-web-loopback-isolation.md)的配置、实测、费用与未来交易Key叠加风险。

官方workspace-write/approval ask下，普通沙箱内Bash不逐条审批，ask用于升级申请。原版设置、新会话草稿、PTY、HTTP就绪、M1嵌入及退出清理通过；真实搜索/读网页与持久模型会话由用户带Key验收。助手未发模型请求或连接3080；既有本机部署未改。

## Harness 文件白名单（2026-11-23）

桌面客户端现在对用户存储读取、所有文件写入采用逐项白名单：只允许自身数据目录中的 `harness/`、`agents/`、`config/`、`cache/`、`data/`、`state/`、`tmp/`、`workspace/`、`runtime/`、`logs/`，以及实际 App 内的 Node 文件和 Harness 资源（资源只读）。保留钥匙串服务、task port、Apple Events 和 `trading/` 的拒绝规则；不开放整个 App 数据目录或整个资源目录。仅额外允许 PTY 所需的 `/dev/null`、`/dev/ptmx`、`/dev/ttys*` 写入，系统运行时仍可读。

原版设置、HTTP 就绪、真实终端与 M1 嵌入回归通过，14 个合成文件访问场景通过；未发送模型请求，持久会话创建未验收。宿主 `.zshrc` 和 shell 历史被拒，终端可能显示历史锁警告；不自动开放外部工作区。完整清单、用途、命令、失败尝试与未测范围见 [ADR 0005](docs/decisions/0005-harness-filesystem-allowlist.md)。旧本机部署不受此次桌面启动器修改影响。


## 只读交易所功能（M1）

共享实现来自私有 trading-core 仓库，通过 package.json/package-lock.json 中的完整 Git 提交锁定；不用旁边文件夹的运行时代码。支持币安现货、币安 U 本位、OKX 交易账户和 Hyperliquid 永续观察。没有下单、撤单、划转或提现入口。

导航为 Agent（⌘1）、交易所（⌘2）、资产（⌘3）、设置（⌘,）。设置支持跟随系统、浅色、深色；刷新固定前台30秒/后台120秒。先在交易所创建专用只读凭据，再通过 macOS 原生安全面板粘贴。Hyperliquid只填主钱包公开地址，标注“观察模式（只读）”。

币安测试网明确显示“测试网无法校验权限（测试网无真实资金）”；实盘必须取得完整权限证据、无提现和写权限才保存，未知即拒绝。每个连接的环境不可修改，换环境必须重填重验；两个客户端的连接和钥匙串项彼此独立。

凭据仅保存在本产品 bundle id 加 `.trading` 的 macOS 钥匙串服务中，经匿名管道只供只读 Broker 使用；Agent、模型、Harness 网页、日志和连接缓存拿不到凭据。资产页显示原币余额、持仓、普通挂单、报价币分组及同所公开价格换算的USDT估算；缺价/过期排除并提示，不代表可提现金额。普通挂单不覆盖全部条件/算法订单，OKX满100项会提示列表不完整。

新数据在应用数据目录 `trading/`：`connections.json`（非秘密连接与24小时内资产缓存）、`audit.log`（事件枚举和随机连接编号）。资产和观察地址也是隐私数据，不上传或提交。真实测试网 Key 和真实模型会话由使用者人工验收。

---

## 原部署说明 · DeepSeek Trading Agent

基于 DeepSeek Harness 的交易 Agent Mac 客户端，与 Claude 客户端是两个独立产品。本仓库目前只实现原版 Harness 的独立桌面入口，尚无交易数据接口或交易功能。

- 本产品私有仓库：https://github.com/meiyaobuyao123-hash/trading-agent-deepseek
- 整体方案：https://github.com/meiyaobuyao123-hash/trading-agent
- Claude 产品：https://github.com/meiyaobuyao123-hash/trading-agent-claude

## 独立仓库目录与接手

```text
./
├── harness.py                  # 既有本机部署的进程管理，保持原样
├── package.json / package-lock.json
├── desktop/                    # 独立 Tauri 2 Mac 客户端与构建脚本
├── docs/                       # 本产品路线图、架构及历史决定
├── AGENTS.md                   # AI 编程助手规则
├── .dsh/ / .runtime/            # 本机数据、凭据和日志，不进入 Git
└── workspace/                  # 既有部署本地工作区，不进入 Git
```

先读本文件 → `AGENTS.md` → `docs/roadmap.md` → `docs/decisions/`。在本目录运行 `python3 harness.py start/status/stop` 管理旧部署；在 `desktop/` 运行 `bash scripts/build-mac.sh` 构建独立 `.app` 与 `.dmg`，详细要求见 [桌面客户端说明](desktop/README.md)。独立 App 携带 Node，运行时不依赖宿主 Node。

## 当前状态和限制

旧部署与桌面 App 相互独立。桌面 App 使用原版界面、不包含品牌插件，数据位于 `~/Library/Application Support/com.wenruiwei.tradingagent.deepseek/`。旧部署仍依赖下文列出的外部品牌插件和工作区，未更改配置；不能在其他电脑 clone 后直接运行。

App 约 839 MiB，尚待瘦身；仅 Apple 芯片，未做 Developer ID 签名和公证。交易市场、风格、频率以及与 Claude 客户端如何共用数据、执行、风控、回测等核心库尚未决定。

2026-11-20 从整体仓库通过 `git subtree split` 保留本目录两次提交的历史；没有移动、删除原有文件或修改产品代码/功能配置。拆分前后的文件清单一致（新增 `.git` 元数据及允许的忽略规则和文档除外）。旧部署已完成 start/status/stop 回归并保持停止，桌面构建所需输入及资源路径检查通过，本轮未重新构建 DeepSeek App。

上面的“清单一致”在启动回归之前核对。最终核对发现 Harness/npm 在启动时自行轮换了两个运行时条目：旧 `.npm-cache/_logs/2026-11-06T07_36_51_574Z-debug-0.log` 和 `.runtime/tmp/dsh-spill-4ehVuA` 不再存在，新增本次 npm 日志及另一个 dsh-spill 临时目录。没有读取其内容或手工删除、恢复这些缓存；原条目保留在完整备份中。产品源码、依赖清单、锁文件和 Web profile 功能配置保持不变。

---

以下保留原部署说明。

# DeepSeek Agent 部署说明

框架为 **DeepSeek Harness（本机 Web：`@deepseek-ai/dsh@0.2.2-rc.5`，Cordis 插件架构）**。本目录保存既有的本地部署，尚未开发交易功能。`harness.py` 是 Python 进程管理脚本，实际服务由 Node.js 中的官方 Harness 包提供。

## 管理命令

以下命令均在 `deepseek-agent/` 目录下运行；从仓库根目录先执行 `cd deepseek-agent`：

```sh
python3 harness.py start
python3 harness.py status
python3 harness.py stop
python3 harness.py restart
```

服务只监听 `127.0.0.1:3080`。浏览器使用启动或状态命令打印的完整访问链接，避免将网页访问令牌写入文档或 Git。

## 数据目录与敏感信息

- `.dsh/`：Harness 配置、凭据、会话、附件和工作区登记，含敏感信息，禁止提交。
- `.runtime/`：进程记录、含网页访问令牌的服务日志、临时输出和缓存，禁止提交。
- `.npm-cache/`：npm 下载和执行缓存，禁止提交。
- `workspace/`：供 Agent 使用的本地工作区，可能包含运行数据，禁止提交。
- `node_modules/`：本地安装依赖，禁止提交。

脚本通过 `DSH_HOME` 将 Harness 数据放在本目录的 `.dsh/`，并将共享 Agent 配置、缓存和临时目录放在本目录的 `.runtime/`。凭据通过 Harness 自身的 `.dsh/.credentials.yaml` 管理，不走 `.env`；由使用者自行在网页“设置 → 模型”中配置，不查看或复制凭据内容。

## 已知外部依赖

当前 Web profile 依赖项目外的 `deepbyte-brand` 品牌插件：

```text
/Users/wenruiwei/Documents/deepseek-harness/default-workspace/deepbyte-brand
```

现有工作区登记也仍指向项目外目录：

```text
/Users/wenruiwei/Documents/deepseek-harness/default-workspace
```

这些引用与目标保持不变，外部目录未被复制或修改。另一台电脑 clone 后无法直接运行，外部依赖的处理方式待后续决定。现有工作区登记未改为本目录的 `workspace/`；如需使用仓库内工作区，请在网页中自行选择本目录下的 `workspace/`。

## 本次迁移与验证

2026-11-18 完成目录迁移。只修复 npm 缓存路径、原部署说明中的路径，以及安装目录内的品牌插件符号链接。

插件配置本身使用绝对路径，但 pnpm 创建的符号链接使用相对路径。增加 `deepseek-agent/` 这一层后，链接错误地解析到 `Desktop/Documents/...`；备份中的原链接能解析，搬家前日志没有相同加载警告。已将该符号链接改为指向原目标的绝对路径，未修改 `harness.py`、依赖清单、锁文件或 Web profile 配置，也未重装或升级依赖。

验证结果：启动命令正常返回；状态正常；仅监听 `127.0.0.1:3080`；浏览器成功打开带 DeepByte 品牌界面的页面；随后正常停止，状态为 `Stopped`，3080 端口无监听。未发送模型请求或执行交易。验证时仅由既有 Harness 进程读取上述外部依赖。

## 原有部署说明

以下保留原部署说明，仅将因搬家失效的目录路径更新为新位置。

# 本地 DeepSeek Harness

在本项目内安装官方 npm 包 `@deepseek-ai/dsh@0.2.2-rc.1`，使用 Node.js `v24.12.0`（此包要求 Node.js `>=24.9.0`）。

## 启动、停止与重启

在终端进入项目目录后执行：

```sh
cd /Users/wenruiwei/Desktop/deepseekBUSHU/deepseek-agent
python3 harness.py start     # 后台启动
python3 harness.py stop      # 停止本项目启动的进程组
python3 harness.py restart   # 停止后重新后台启动
python3 harness.py status    # 查看运行状态
```

服务地址：<http://127.0.0.1:3080>。浏览器请打开 `start` 或 `status` 打印的完整 `?token=…` 链接；这是本机网页访问令牌，不是模型 API Key。仅打开基础地址会提示未认证。脚本实际运行：

```sh
npx --no-install @deepseek-ai/dsh web --host 127.0.0.1 --port 3080 --no-open
```

脚本会设置项目内的数据、缓存及临时目录；请通过脚本启动，以保持这些设置。`--no-install` 使用已经安装的本地包，避免启动时另外下载包。进程在后台运行，关闭终端不影响运行；电脑重启后需再次启动。

## 首次使用

1. 在网页中选择工作区：`/Users/wenruiwei/Desktop/deepseekBUSHU/deepseek-agent/workspace`。
2. 自行在网页的 **设置 → 模型** 中填写 API Key。

管理脚本不继承 API Key 环境变量，也不读取或写入模型凭据。

## 本项目中的目录

- `workspace/`：供 Harness Agent 使用的工作区。
- `node_modules/`、`package-lock.json`：本地依赖及锁定版本。
- `.dsh/`：Harness 自己管理的数据（通过 `DSH_HOME` 指定）。
- `.npm-cache/`、`.runtime/`：项目内缓存、临时文件和运行状态。
- `.runtime/harness.log`：服务运行日志；`.runtime/harness-process.json`：后台进程记录。

仅监听 `127.0.0.1:3080`，不提供局域网或公网访问。工作区选择为 `workspace/`，避免将项目根目录作为 Agent 工作区。

官方文档：[DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) · [启动参数](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/cli-help.md)
