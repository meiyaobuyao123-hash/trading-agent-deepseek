# 本机 Web Harness 跨 session 持久化与上下文审查

日期：2026-12-07。版本：实际安装及运行的官方@deepseek-ai/dsh@0.2.2-rc.5。

## 范围和结论

用户中途明确改为“只做1、2，不做3、4；若已做则回滚”，随后“继续”仍只继续本审查。本报告仅回答持久化位置及上下文读取机制，不改变隔离策略。

本机Web部署根路径为`/Users/wenruiwei/Desktop/deepseekBUSHU/deepseek-agent`，以下路径均相对这个根；DSH_HOME=.dsh，DSH_AGENTS_HOME=.runtime/agents，XDG目录和TMPDIR由harness.py固定在.runtime。独立Mac App是另一套rc.1运行时，本次不审查或修改。

**确有session日志以外的共享持久化位置。共享保存不等于自动跨session记忆。已核实的官方生效配置中，没有发现自动将所有旧会话摘要或用户画像加入每个新会话的功能；不能据此保证任意工具/外部插件无法读到旧信息。** 没有进行A/B模型测试，也没有“B一定不知道做空”的实测结论。

## 1. 持久化位置、写入者与用途

| 路径 | 写入模块/责任方 | 本次发现及与模型记忆的关系 |
| --- | --- | --- |
| `.dsh/storages/workspace.json` | dsh-workspace通过dsh-storage-domain/dsh-storage-json | 已存在；保存工作区、会话归属/排序等跨session登记，不是用户偏好向量库 |
| `.dsh/storages/session_projcache/sessions/session-*.json` | dsh-session-projection-cache，通过storage-domain/json | 已存在；每个session一条投影检查点，可能有标题、队列、派生状态等文本。恢复时核对session生命周期identity、版本和seq；不是所有会话混成一份个人摘要 |
| `.dsh/attachments/v1/objects/<前缀>/<sha256>` | dsh-attachment-local | 已存在；共享、按内容寻址的附件字节。引用经当前消息/会话进入请求，不会仅因文件存在就自动读进所有新会话 |
| `.dsh/attachments/v1/file-objects/…`、`.dsh/cache/attachments/…` | dsh-attachment-local，dshCachePath | 官方实现可创建的文件对象/转换缓存路径；本次目录清单未见，不能写成已有内容 |
| `.dsh/llm-deepseek/files-v3.json` | dsh-llm-deepseek的DeepSeekUploadIndex | 已存在；endpoint/凭据命名空间与图片变体到远端file id、到期时间等映射，源码明确为同DSH_HOME所有DeepSeek会话共享。不是会话语义检索/用户画像；未读取实际记录 |
| `.dsh/.credentials.yaml` | dsh-credentials-local | 已存在；共享凭据记录，由原生provider管理。本次不读取值，不属于记忆检索 |
| `.dsh/profiles/web/cordis.patch.yml`、`package.json` | dsh-settings/dsh-config-editor、插件管理器与用户 | 已存在；全profile设置/插件选择/default model等可保存于此，属于全局行为配置。生成`cordis.yml`由profile boot写，不能误当用户画像 |
| `AGENTS.md`（当前根）、候选`CLAUDE.md`/`.local.md` | 用户/编程助手/可写文件工具；dsh-agent-instructions只是读者 | 当前根AGENTS.md存在，其余上述根候选未发现。它会在多个session复用；若某次把偏好写进去，之后会话可能通过指令加载读到。不是“每次聊天自动写AGENTS” |
| `.dsh/AGENTS.md`、`.runtime/agents/AGENTS.md` | 同上；读取者dsh-agent-instructions | 本次未发现这两个全局文件，但默认加载机制支持它们。实际会话若选择项目外工作区，其祖先/目录指令文件本次未直接审查 |
| `.dsh/skills/`、`.runtime/agents/skills/`、项目`.agents/skills/`、项目`.dsh/skills/`及配置的customSkillDirs | 用户/插件安装/文件工具写入，dsh-skill-filesystem读取 | 属于跨session复用Skill的候选根，不是session日志。发现/列表和正文加载可给模型提供共享内容；不能将它描述成纯临时变量。本次不读取用户Skill正文 |
| `.runtime/tmp/dsh-spill-*` | dsh-spill-local | 已存在；超长工具输出/截断的会话引用可能落盘，内部按session哈希子目录分开。知道路径且有文件读取能力时仍可读；没有自动全局偏好索引 |
| `.runtime/tmp/dsh-subprocess-*`、可能的dsh-workspace-changes-* | dsh-subprocess-local、dsh-workspace-changes | subprocess临时目录存在；workspace-changes会用tmpdir保存每session工作树快照/捕获，源代码与历史状态可留下文件，不等于自动跨会话对话记忆 |
| `.runtime/tmp/node-compile-cache/`、`.runtime/cache/pnpm/`、`.runtime/data/pnpm/store/`、`.runtime/state/pnpm/`、`.npm-cache/` | Node、pnpm/npm；由harness.py的环境定位 | 已存在；代码/依赖/包管理器状态缓存，未发现embedding索引。不能仅因叫cache就认定是语义记忆 |
| `.runtime/tmp/playwright_chromiumdev_profile-*`、playwright-artifacts-* | Playwright创建的临时用户目录/产物；具体历史调用者未确认 | 目录存在；未发现其中的常见History/Cookies/Web Data/SQLite文件名。当前生效inventory无browser/Playwright/inspector模块，不能把历史目录归因给当前某个插件 |
| `.dsh/.anonymous-user-id` | dsh-anonymous-user-id，供DeepSeek/telemetry使用 | 已存在；跨session匿名标识，不读取值，不是对话偏好文档 |
| `.runtime/harness.log` | harness.py重定向Harness及插件stdout/stderr | 跨启动/会话的宿主日志；未读取原文。没有证据显示它会被自动加入模型上下文 |
| `.runtime/backups/dsh-2026-12-07-041308/`、`.runtime/backups/session-isolation-2026-12-07-044026/` | 本项目升级/本次审查的备份脚本 | 完整配置/会话副本，保留敏感数据，不进Git、不自动被Harness当记忆加载；但文件工具可读性是另一回事 |
| `workspace/`及选定工作区里的普通文件、Git内容 | 用户、Agent文件/Shell工具、Git相关工具 | 文件本来就跨session持久存在，后来session可能主动读取；不应把文件共享和对话隔离混为一谈 |

当前根AGENTS.md包含此前由用户/编程助手整理并持久保存的项目规则和批准决定。会话cwd位于本仓库或其子目录时，指令发现机制可把这些既有内容加入新会话；这属于真实的跨任务共享上下文，不应因没有memory插件就忽略。若某次Agent把聊天偏好写进共享文件或Skill，后来会话也可能读到，但本次没有检查旧会话是否曾执行这类写入。

默认MEMORY.md不在dsh-agent-instructions的候选清单（默认是AGENTS.md、CLAUDE.md及.local变体）。本次在项目内所检查的部署/数据/工作区路径未发现MEMORY.md、全局数据库文件或向量索引；排除了依赖、构建、备份等副本目录，没有扫描用户整台电脑或读取外部工作区。

**SQLite的准确状态：** 已安装并启用的是`dsh-session-query-sqlite`服务，实际运行配置`path: :memory:`、`openAt: never`。它的全文检索在打开数据库前即拒绝，不会建立当前全局SQLite全文索引；精确读取/过滤/lineage服务仍可用。不能把“模块安装/服务挂载”当成“已建立全局记忆数据库”，也不能把never误说成禁止所有历史读取。[官方说明](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.2-rc.5/packages/session-query/session-query-sqlite/README.md)

## 2. 其他session/共享内容如何进入上下文

| 机制 | 实际状态 | 结论 |
| --- | --- | --- |
| 普通新建会话的消息与compaction-basic | 当前会话surface及其自己的压缩检查点 | 没发现它自动汇总所有旧会话作为用户画像；同一个旧会话恢复/压缩不等于新会话 |
| dsh-agent-instructions | standard、ptc、cordis预设启用；minimal未挂载 | 自动读共享AGENTS/CLAUDE类文件，能把之前写进共享文件的事实带给新会话，但不自动从其他会话日志学习偏好 |
| dsh-skill-filesystem | standard、ptc、cordis启用 | 发现共享Skill描述/按需读正文，内容可跨session复用；不同于直接检索旧会话 |
| dsh-session-reference | host启用 | 用户明确引用另一session时，截取其投影，生成additionalContext；超长转存spill。源码`inputs.length===0`直接返回原content，没有“没引用也自动注入所有历史”行为 |
| dsh-tool-session-query / experimental-session-search | 包已安装；四个实际预设均未挂载历史检索工具，可选bundle未选择 | 支持的能力是显式搜索/读取旧会话，当前不能宣称已启用；不能因包在node_modules就判定在偷读历史 |
| subagent_fork / dsh-subagent-fork-in-process | standard/ptc/cordis的fork工具启用 | fork子会话明确继承父会话已完成轮次前缀。手动fork/继续旧会话不适合验证“全新B” |
| Shell/文件工具 | standard等可用；当前workspace-write默认 | 可以主动读取可访问的旧日志、备份或共享文件。就算默认不自动注入，仍不能承诺完全跨session隔离 |
| personalized-recommendations | 官方包已安装，但不在当前生效host/preset集合 | 包名有personalized不等于已运行用户画像；本次不把其未启用代码归为当前自动记忆 |
| @local/deepbyte-brand | 唯一活跃的外部自定义模块，runtime phase=active | 源码通过项目内链接指向项目外，受原路径范围限制未直接读源。不能排除其自行注册上下文/存储逻辑，也不能给“所有插件均无自动记忆”的绝对保证 |

外部插件链接：`.dsh/profiles/web/node_modules/@local/deepbyte-brand`，目标`/Users/wenruiwei/Documents/deepseek-harness/default-workspace/deepbyte-brand`。只查看了项目内链接元数据，不直接访问外部目录。运行时inventory核实使用官方Harness正常启动路径；其读取既有依赖的授权沿用，未由审查脚本直接打开外部源码。

## 3/4取消后的恢复及验证

- 未关闭、卸载任何插件，未编辑profile package.json/cordis.patch.yml，未改harness.py或依赖版本。
- 未chmod工作区、未改只读模式；工作区仍0755，审查前实际sandbox/default permission均为workspace-write。只读本来仅限制写入，不限制其他可读文件。
- 未发起A/B模型请求或其他模型请求，不存在隔离通过结论。之前询问的“隔离聊天模式”选项已撤销，无须作答。
- 审查中曾正常停止Web、创建私有备份并以临时端口加载官方上下文读inventory；没有执行Agent任务。一个审查脚本服务名错误已修正后成功，没有产品代码改动。
- 用户取消3/4后，对照本次备份，以cmp静默核对harness.py、根package.json/lock、profile package.json及用户cordis.patch.yml一致；没有恢复整份.dsh覆盖当前数据。已重新启动原Web，进程管理识别且HTTP健康；仅本机127.0.0.1:3080。
- 官方boot会重写生成的cordis.yml并写运行日志/缓存；这些正常运行写入与备份保留，不假称没有任何文件时间变化。本报告与路线图是唯一新增的版本控制内容。
- 没读Key值、凭据原文、旧会话正文、原始宿主日志或connections.json，没访问Keychain、没改Mac App/Claude/trading-core。

## 证据入口（均为安装的rc.5公开代码）

- `node_modules/@deepseek-ai/dsh-base/cordis.patch.yml`：138—200行的持久化/缓存/SQLite默认，239—308行权限与指令加载；Web patch及presets进一步覆盖。
- `node_modules/@deepseek-ai/dsh-session-projection-cache/lib/index.js`：per-record结构、identity检查、init/write路径。
- `node_modules/@deepseek-ai/dsh-agent-instructions/lib/index.js`：默认候选、user-global/agents-global、baseline加载。
- `node_modules/@deepseek-ai/dsh-session-reference/lib/index.js`：prepare的显式inputs判断、additionalContext与spill。
- `node_modules/@deepseek-ai/dsh-subagent-fork-in-process/lib/index.js`：completedTurnPrefix与seed。
- `node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js`：DeepSeekUploadIndex的默认files-v3.json、跨会话原子读写。
- `node_modules/@deepseek-ai/dsh-skill-filesystem/lib/index.js`：roots/list/get。
- `node_modules/@deepseek-ai/dsh-sandbox-local/lib/index.js`、`dsh-fs-sandbox/lib/index.js`：默认允许读取，read-only禁止变更。

审查脚本的过滤后inventory及元数据记录保留在忽略的`.runtime/session-isolation/`，不把运行记录、会话ID或用户配置值提交Git。本次没有检查云端数据保留、浏览器用户目录或其他进程的存储，不能把本地审查解释为这些范围也无记忆。
