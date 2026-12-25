# DeepSeek 产品路线图

## [DeepSeek V1.1 归档](https://github.com/meiyaobuyao123-hash/trading-agent/blob/main/docs/specs/README.md)

旧 3080 保留为同花顺试验台。第 1A 步从桌面版升级与回归开始。

更新日期：2026-12-08。

## Mac 客户端空白页修复（2026-12-08）

- 原窗口是11月23日更新前的旧进程；重启仍失败后，在全新无Key目录复现：官方依赖扫描发现父目录根部署的libreoffice-kit-wasm，文件白名单拒绝其manifest读取。仅在桌面profile增加白名单外node_modules的file-test-existence拒绝，避免跨安装发现；未放宽任何文件/网络权限，未改Harness源码/配置/版本、HOME、旧Web部署或共享SHA。见[ADR0009](decisions/0009-bundled-dependency-discovery.md)。
- Rust默认6通过/5显式忽略；新增合成依赖发现测试、profile导出及Node/PTY单独通过。两产品12项网络探针全通过（仅自建服务与example.com），回环/映射回环/IPv6仍被拒，IPv4公网正常。
- 生产App已重建，原版页面、通用设置（显示rc.1）及新会话草稿入口实际可见；未发送消息。正常退出后包内进程全部消失、本次端口释放。DMG重生成与hdiutil verify通过，DMG588.18 MiB（Tauri报告App921.13 MiB）。
- M1自动化首跑漏用既有tauri.test.conf.json，automation能力被正确拒绝，2项失败；补齐测试配置后串行重测1 spec/2测试通过，Harness就绪/嵌入及App/Harness/Broker退出、端口释放通过。正式App不包含测试配置或m1-test，测试后已恢复前端生产模式。既有全套跨目录金丝雀和合成Keychain测试本轮未重跑，不读取真实钥匙串。
- 没有读取正式日志、Key/凭据值或历史会话文件，没删除或重置正式/旧诊断数据，没发模型/私有接口请求。最初合成启动探针路径替换不完整导致uv_cwd拒绝，修正后才复现真实故障；初步HTTP探针未保持认证Cookie收到401，不计就绪通过；以生产App真实页面验证为准。Key有效性、持久模型会话和真实联网由用户自行验收。

## 跨session持久化审查（2026-12-07，仅第1/2项）

- 用户中途明确取消关闭插件/只读改造及A/B测试，后续“继续”仅继续审查。插件、profile补丁、harness.py、依赖和工作区0755权限均未变，未调用模型。临时停止/审查后已恢复原Web运行，HTTP健康，未恢复整份数据覆盖当前状态。
- 实际rc.5官方运行inventory确认：SQLite全文索引openAt=never/path=:memory:，四个preset无session-query工具；存在工作区登记、按session分开的投影缓存、附件、图片上传映射、设置/凭据、临时输出、宿主日志和备份等共享持久化，不能等同自动用户画像。
- standard/ptc/cordis会读共享AGENTS/CLAUDE与Skill；session-reference显式引用、subagent_fork继承父上下文，文件/Shell仍可主动读可访问旧数据。未发现官方启用项自动把所有历史摘要加入全新会话；外部deepbyte-brand源码未直接审，不能替全部插件保证无记忆。
- 完整路径/写入模块/生效状态/源码证据/边界见[审查报告](audits/2026-12-07-session-persistence.md)。没有A/B通过结论，没有删除用户数据、读取密钥/旧会话正文或改其他产品。

## 本机 Web 升级 rc.5（2026-12-07）

- 用户已明确选择 A，仅把根 npm 部署从0.2.2-rc.1升级到精确0.2.2-rc.5；它仍是预发布，不是正式稳定版。本机Node24.12.0保留，Mac App/desktop全部不变，Claude/trading-core及共享SHA不变。
- 升级前确认3080无监听、没有该部署的进程记录；完整备份.dsh、workspace、.runtime/agents与部署清单/锁文件/启动脚本至`.runtime/backups/dsh-2026-12-07-041308/`，清单元数据一致，不跟随外部链接、不查看凭据内容。
- 官方精确版本npm安装成功，无EBADENGINE；CLI版本检查通过，原harness.py start成功、HTTP健康、仅127.0.0.1:3080监听，保持运行。8个原有会话文件及凭据文件元数据未变；49个原有非依赖数据文件中48个元数据未变，只有官方prepareProfile会重写的cordis.yml生成根发生变化，原副本保留。
- Computer Use四个官方组件已随rc.5安装，未启用、未请求系统权限。GUI插件页验收未完成：浏览器策略拒绝file登录入口，普通HTTP入口要求认证；没有绕过限制。需用户自行打开本机完整认证链接检查“插件→更多→实验性→Computer use”，PTC、辅助功能/屏幕录制及应用授权按官方说明设置。
- 未发送模型请求、未验证Key有效性/付费功能、未操作外部工作区、未直接访问品牌插件外部目录，未删除用户数据或清空npx缓存。完整记录见[ADR0008](decisions/0008-local-web-harness-rc5-upgrade.md)。

## 官方联网保持默认与系统回环隔离（2026-11-23）

- 已完成：仅Harness/后代profile增加显式ip4回环与全部ip6出站拒绝，保留文件白名单与所有既有拒绝；未改Harness包、desktop-entry或提供方。用户已接受IPv6-only网站不可用，非回环IPv4内网仍有残余风险。修复前发行版官方http默认可访问本机回环。
- 新建无Key诊断dump确认前后配置相同：deepseek-official/http，preset search/fetch均开启，查询上限4、结果8，搜索60秒/抓取30秒。默认workspace-write/approval ask下普通Bash不逐命令审批，ask用于升级请求；没有改这些设置。
- 最终验证：cargo 6通过/4默认忽略；profile导出、Node/node-pty分别单跑通过；两profile共12项网络探针通过；原M1串行回归1 spec/2测试通过，包含真实HTTP就绪、Harness嵌入、进程与端口清理。原版设置、新会话草稿入口和正常退出另行GUI核实通过，未发送消息，不声称持久模型会话通过。
- 初次将测试数据放仓库内导致Node解析到旧部署祖先node_modules并被现有文件限制拒绝；改用全新App数据子目录后通过，不放宽白名单、不读改正式数据。测试专用m1-test-data参数仅m1-test构建生效。规则失败尝试、默认配置、审批依据与命令见[ADR0007](decisions/0007-web-loopback-isolation.md)。
- 共享运行SHA仍锁定b668a43d38181d4d791d9c48292b912fedb88490，trading-core未改。未访问3080或既有本机服务、不读填Key、不发模型/私有交易请求、不删用户数据。真实搜索/网页、持久模型会话、完整GUI写入审计留待用户验收。

- 最终生产App（无m1-test）及DMG已用缓存离线重建并校验，逻辑文件大小918.40/581.91 MiB；未在正式数据上启动新发行App。

## Agent 交易 Key审核修订与分阶段实施（2026-11-23，仅文档）

本产品进入C阶段；A/B期间保留现有代码/功能配置。白名单收紧历史结果见下节，不等同C已完成。

本产品阶段决定见[ADR0006](decisions/0006-agent-trading-stage-c.md)，不与共享仓库的同号ADR混淆。

- 同日审核修订已同步四仓AGENTS、trading-core ADR0006/业务第11节/技术第13节：testnet/demo允许独立保存/注入，显著提示“测试网无法校验权限（无真实资金）”；prod首次保存/启用仍须新鲜apiRestrictions无提现与所需权限证据，环境不可直接切换。
- 两级复核：临时429/超时/断网/过期仅限制新增风险，Agent不停止，允许纯撤单/可证明减仓；有效证据恢复后接受新请求，不补发旧单。明确提现true/Key失效/认证失败才自动完整停用、回收全后代并无Key重启，用户修复并明确启用才恢复。两级均不自动改变远端挂单/持仓。
- 第一版受控CLI建议默认**100 USDT单笔新增风险名义额、3倍U本位杠杆、20次/UTC日新增风险下单**，数值及减风险豁免待用户确认；设置可改、CLI超限实际拒绝、计数重启不清零。持Key自编请求仍可绕过，不是全局硬风控或跨App统一限额。
- **A：core+Claude，仅testnet/demo。** 实现环境例外、注入/Skill/受控CLI、限额、两级复核、审计/停用；完成合成测试与用户自行的非实盘端到端清单，A不开放prod、不改DeepSeek实现。
- **B：Claude开放实盘。** 前置A验收，补齐prod保存/注入/出口与SAPI严格校验、IP警告、两级恢复/限额/生命周期验收；真实资金仅用户自行验收，不用A通过代替实盘通过。
- **C：DeepSeek。** 前置A/B门槛以及DeepSeek沙箱收紧任务完成、核对ADR0005与对应提交/验收；现有白名单已有历史记录，但新增Skill/CLI资源、环境转发、PTY/退出和原M1仍须重新回归，不扩整个HOME、不改Harness包源码。
- 本轮阶段状态均为**未实施**：只改文档，不升级产品共享SHA，不读填Key，不运行Skill/受控CLI、模型或私有接口，不下单/删除数据。既有M1只读连接/Broker和数据源Key边界不变。历史默认测试/逐笔确认不覆盖上述新自动交易路径，以下历史测试不算本功能验收。

## Harness 白名单安全收紧（2026-11-23）

- 已完成：仅桌面 Harness 子进程由黑名单改为用户存储读白名单与全局写白名单；动态解析 bundle Node/Harness 路径，保留钥匙串服务、task port、Apple Events 和 trading 显式拒绝；不改旧部署或 Harness 包。
- 验证：改前 cargo 2 通过/1 忽略，改后 6 通过/3 默认忽略；两个新增集成测试单独运行通过（14 个合成文件场景、自带 Node/PTY）；旧钥匙串项测试未运行。M1 串行回归改前/后均 1 spec 通过，含真实 Harness 就绪与嵌入。
- 无 Key 发行 App：原版设置、新会话草稿入口、zsh 合成输出及退出后本次进程树/端口回收通过；没有发送首条消息，持久会话和真实模型未测。系统拒绝只记录操作与路径，未读日志原文；宿主 zsh 配置/历史被拒，历史锁警告不影响此次终端使用。
- 失败尝试与修复、逐项白名单、范围限制见 [ADR 0005](decisions/0005-harness-filesystem-allowlist.md)。完整 GUI 写入审计仍未完成，不以本次子进程验证替代；未扩大到宿主配置或外部工作区。
- 共享运行依赖仍锁定 `b668a43d38181d4d791d9c48292b912fedb88490`，trading-core 未修改。后续真实会话仍由使用者验收。

## 已完成

- 官方 DeepSeek Harness `@deepseek-ai/dsh@0.2.2-rc.1` 本地部署，Cordis 插件架构。
- 2026-11-18 整理原目录，保留运行数据，修复搬家失效的 npm 缓存路径及原品牌插件符号链接；未改变插件或外部工作区目标。
- Tauri 2 Mac 客户端第一版：原版界面，自带官方 Node 24.12.0，应用内独立默认工作区、随机回环端口、单实例及退出清理。
- 全新安装、无宿主 Node、设置保留及退出清理验证通过；无交易/模型调用测试。
- 2026-11-20 完整备份到 `~/Desktop/deepseek-agent_backup_2026-11-20`，保留链接不复制外部目标，47171 条清单核验通过。
- 用 subtree 提取两次提交历史，建立私有 `trading-agent-deepseek`，本地位置不变；完善独立忽略规则、协作规则和文档。
- 本轮原有文件清单核对通过；旧部署 start/status/stop、端口释放通过，没有缺失外部依赖警告；桌面构建脚本路径检查通过。
- 最终核对：启动回归自行轮换了一份 npm 旧日志和一个 dsh-spill 临时目录，并新增本次对应条目；未手工删除或恢复，旧条目在完整备份中。源码与功能配置未变。

## 下一步与已知问题

- 决定旧部署外部 `deepbyte-brand` 插件和外部工作区的处理方式；本次保持现状。
- Mac App 约 839 MiB，后续裁剪依赖；签名、公证、其他架构支持留待后续。
- 与 Claude 产品如何共用数据、执行、风控、回测等核心库尚未决定；不能让 Agent 绕过风控执行。

## 待定

交易市场、交易风格和频率；共享核心库的接口、语言与仓库位置。默认仅模拟盘，真实资金接入须人工确认。本次不开发交易功能。

## M1只读客户端（本轮）

- 已实现：独立交易所/资产/外观导航、三所只读适配器、原生凭据输入与钥匙串、环境隔离、USDT估算、Agent外的Broker。
- 核心33项测试与98.77%行覆盖率、21项公开契约、原生合成Keychain往返、两个Agent系统级钥匙串拒绝检查通过。
- 构建、界面/会话回归、最终安全扫描的准确结论见trading-core/docs/test-report-m1.md。
- 下一步：用户按人工清单验证真实测试网Key和模型会话；M2仍仅方案，不增加交易调用。
