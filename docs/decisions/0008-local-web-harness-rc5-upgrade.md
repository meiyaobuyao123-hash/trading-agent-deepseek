# ADR 0008：仅升级本机 Web Harness 至 0.2.2-rc.5

> **部署定位已更新**。旧 3080 仅作同花顺试验台，按[开发计划 V1.1](https://github.com/meiyaobuyao123-hash/trading-agent/blob/main/docs/specs/交易Agent开发计划_V1.1_20261224.md)待 2B 完成且用户同意后才能停用。

日期：2026-12-07。决定人：项目用户本人，回复“选A”。状态：npm升级与Web启动已验证；插件页GUI认证验收未完成。

## 背景与决定

本机部署是根package.json的官方npm依赖，由harness.py以npx --no-install运行，不是上游源码构建或全局安装。当前0.2.2-rc.1，Node v24.12.0。只读查询[官方npm元数据](https://registry.npmjs.org/@deepseek-ai%2Fdsh)与[Releases](https://github.com/deepseek-ai/deepseek-harness/releases)：latest/next=0.2.2-rc.5，alpha=0.2.3-alpha.4；尚无不带预发布后缀的npm版本，GitHub45个Release均为prerelease。用户明确选rc.5、不升级Node；0.2.3-alpha.2起所需的Node升级不在本次范围。

只更新根package.json/package-lock.json与本机node_modules；desktop/独立Mac App继续使用0.2.2-rc.1及其内置Node24.12.0，不重建App、不改原外层隔离/审批、不动Claude、trading-core或共享依赖SHA。不改harness.py、.npmrc、用户补丁、外部插件/工作区登记。不把本机Web升级说成Mac App更新。

## 备份与执行

升级前3080无监听，部署没有进程记录，无须停止其他服务。完整复制.dsh、workspace、.runtime/agents和package.json、package-lock.json、.npmrc、harness.py到：

`.runtime/backups/dsh-2026-12-07-041308/`

备份根权限0700，位于已忽略的.runtime；.dsh含101条子项，复制后清单、普通文件大小/mtime/模式和链接目标核对一致。复制保留符号链接，不跟随或复制外部目标；外部工作区本体不属于此备份，未访问。凭据只由文件复制保留，助手不查看值，不将备份/日志/网页访问令牌提交Git。

在原harness.local_environment构造的项目内缓存/配置环境下执行：

```sh
npm install --save-exact @deepseek-ai/dsh@0.2.2-rc.5 --ignore-scripts --no-audit --no-fund
npx --no-install @deepseek-ai/dsh --version
python3 -B harness.py start
```

沿用原ignore-scripts策略，没有执行依赖安装脚本，没有清空npx缓存或修改系统Node。CLI版本已确认rc.5，npm没有EBADENGINE警告。启动输出中的网页认证链接只在内存中处理，不打印、写文档或提交；认证始终保留。

## 验证结果与真实边界

| 验证 | 结果 |
| --- | --- |
| 根实际安装与CLI版本 | 0.2.2-rc.5，通过 |
| 当前Node | v24.12.0，满足rc.5的>=24.9.0，未升级 |
| 原harness.py start / HTTP健康 | 退出0，通过；监听仅127.0.0.1:3080，保持运行 |
| 原会话 | 8个会话文件均存在且大小/mtime不变；未打开会话内容 |
| 原模型凭据文件 | 存在，大小/mtime不变，未读取值或验证API有效性 |
| 其他原有非node_modules数据 | 49文件中48个元数据不变；profiles/web/cordis.yml被官方启动流程重写 |
| Computer Use npm组件 | dsh-computer-use、dsh-cua、dsh-cua-bundle、dsh-experimental-cua-macos均为rc.5 |
| 已认证插件页GUI | 未完成，不能标通过；普通HTTP入口显示需认证 |
| Computer Use启用/系统权限/真实模型 | 未执行，留用户手动操作；不发模型或交易请求 |
| Mac App/Claude/共享库 | 未改动，不以本次Web验证替代这些产品的回归 |

生成配置变化的依据：已安装官方dsh的profile-boot模块，prepareProfile/composeProfile会将固定PROFILE_ROOT_CONFIG（注释及空列表）写入profiles/web/cordis.yml。用户应编辑cordis.patch.yml而非此生成文件；本次没有手工更改配置，也没有把这个文件变化描述成模型Key变化。原文件副本保留于备份。

## GUI验证阻塞与人工步骤

为不在工具记录暴露网页认证令牌，曾创建仅本用户可读的临时本地跳转HTML。浏览器策略拒绝file协议；没有将其改成HTTP服务器、切换浏览器或使用其他方式绕过。该本次新建临时文件已清理，用户数据未删。改为直接检查正常HTTP入口，结果是401认证页面，不修改认证或访问控制。没有在已认证的插件页看到开关，不能仅凭包存在宣称GUI验收完成。

用户自行在本机运行python3 harness.py status，打开自己终端输出的完整本机链接；勿分享链接或日志。按[rc.5官方说明](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.2-rc.5/packages/experimental/cua-bundle/README.md)，在“插件→更多→实验性”检查Computer use；macOS的可选组件默认关闭，适用于PTC会话。开启后需用户手动授予DSH Computer Use.app辅助功能和屏幕录制权限，并批准目标应用访问。本次不安装第三方插件，不启用电脑操作或代授系统权限。

## 后果与回退

得到rc.5修复及官方组件，保留数据与旧版回退材料；仍属于开发者预览，需要继续兼容性验收。原品牌插件及外部工作区未迁移，不能宣称所有插件或旧模型会话已运行通过；无真实Key/模型/电脑操作实测。

需要回退时，先正常停止本机Web，按备份锁文件恢复原依赖版本。恢复.dsh会覆盖升级后的新数据，必须先再备份当时数据并由用户确认；不要直接删除或覆盖当前会话、工作区或凭据。备份里的锁文件不是要求自动回退的指令。本次没有执行回退。
