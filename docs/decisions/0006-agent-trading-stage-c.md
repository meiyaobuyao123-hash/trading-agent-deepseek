# ADR 0006：DeepSeek Agent交易接入放在阶段C

> **已被取代**。DeepSeek 执行[开发计划 V1.1](https://github.com/meiyaobuyao123-hash/trading-agent/blob/main/docs/specs/交易Agent开发计划_V1.1_20261224.md)。以下为历史记录。

日期：2026-11-23。依据：用户审核决定。状态：仅文档，C未实施，默认限额值待用户确认。

背景：Harness持Key后代的环境转发和打包资源需单独验证，不能在先前黑名单策略上直接开放自动交易。

决定：先A=core+Claude testnet/demo，B=Claude实盘，再C=DeepSeek。C前置A/B门槛及[沙箱收紧任务](0005-harness-filesystem-allowlist.md)完成；开工核对提交/验收记录，现有白名单已有历史提交仍需复验新增Skill/CLI精确资源、Cordis环境转发、PTY/后代清理及原功能，不修改Harness包源码或旧部署。

采用trading-core ADR0006、业务11、技术13修订版与四仓一致AGENTS：测试网/demo允许独立保存/启用并显著提示无法校验权限；prod首次启用仍须SAPI证据。临时复核失败保留Harness实例/env，CLI仅限新增风险并允许可证明减仓/撤单；明确提现true/Key失效/认证失败才自动完整停用整个实例及后代，修复后由用户明确启用。

拟CLI单笔新增风险100 USDT、U本位3倍、20次/UTC日新增风险下单，设置可改、超限拒绝，减风险豁免与数值待确认；不能挡住持Key自编请求。旧挂单/持仓不自动改变，网络可阻止主动收敛。后果是C新增独立验收，不沿用M1或沙箱历史测试冒充交易通过；本轮不改代码/配置/依赖、不读Key、不运行Skill/CLI/交易。
