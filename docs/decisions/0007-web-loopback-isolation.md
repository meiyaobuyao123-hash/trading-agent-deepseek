# ADR 0007：官方联网保持默认，Agent系统沙箱拒绝回环与IPv6出站

日期：2026-11-23。状态：代码已实现，真实Key/模型请求未执行。用户同日明确接受禁止Agent全部IPv6出站，以封住IPv4映射回环。

## 背景、最终规则与范围

**修复前的DeepSeek发行版默认可以访问本机回环地址。** 对已打包0.2.2-rc.1官方HttpFetchProvider的合成实测，127.0.0.1及DNS指向回环均返回200；注释声称公网解析/固定连接，但实际requestOnce直接调用undici，没有对应的公开策略钩子。此次不修改包源码、不替换提供方或安装插件，而在trading.rs的Harness/后代profile增加：

```scheme
(deny network-outbound
  (require-any
    (remote ip4 "localhost:*")
    (remote ip6 "*:*")))
```

macOS26.6.2实测，单独泛型ip localhost规则漏掉`::ffff:127.0.0.1`；泛型ip与ip6组合/分写又会漏普通IPv4。最终显式ip4/ip6在一个require-any中，普通回环、DNS回环、IPv6与映射回环均被拒，IPv4公网HTTPS仍200。用户已批准其代价：**Agent无法访问任何IPv6目的地，IPv6-only网站不可用**。未把限制施加到Rust宿主、WKWebView或交易所Broker；HTTP入站/界面连接仍可用，文件白名单/Mach/Keychain/task-port/Apple-Events拒绝不变。

本机remote过滤编译器拒绝任意数字IP/CIDR（实测192.0.2.1、127/8、10/8），报`host must be * or localhost in network address`，所以不能宣称SBPL可按任意内网网段过滤。只使用自己建立的合成本机服务，没有连接3080或其他既有服务。没有改HOME、TCC、系统设置或关闭原有安全机制。

## 保持的实际默认配置

在新建无Key诊断布局执行`dsh --profile web --dump-config`并对照同版本schema；不读取用户`.dsh`、凭据、会话或正式日志。`--diagnostic-no-key`是桌面参数，Harness的dump不接受App参数，故CLI检查单独使用同样隔离目录/空凭据环境。

| 配置项 | 本轮前后均相同 |
| --- | --- |
| web.searchProvider / fetchProvider | deepseek-official / http |
| Agent preset中的search / fetch | true / true（search为schema默认） |
| searchMaxQueries / searchMaxResults | 4 / 8 |
| searchTimeoutMs / fetchTimeoutMs | 60000 / 30000 |
| 官方HTTP timeout / redirects / bytes / chars | 30000ms / 5 / 5000000 / 100000，均保留schema默认 |
| 根级tool-web | disabled=true；standard/ptc/cordis各自启用，不能因此误报全部关闭 |

desktop-entry.mjs、官方patch和包依赖完全未改；搜索是否能实际认证/计费仍需用户Key，不能把enabled当无Key可用。

## 默认终端审批策略（只读核实，未改设置）

官方base默认sandbox为`workspace-write`、approval为`ask`，standard preset挂载tool-bash；无DSH_PERMISSION_MODE覆盖时如此。**普通沙箱内Bash命令可直接执行，并非每条命令弹确认。** `dsh-tool-bash`的execute在未请求sandbox_permissions升级时直接走shell.resolve/execute；ask是升级/越权申请的审批策略，不是全局逐命令确认。danger-full-access预设是never，本轮不启用、不修改预设。结论来自新的诊断配置、base/preset公开patch和工具/审批实现，不读取用户已保存会话，因此不声称用户所有会话都处于默认模式。

外层系统限制由Harness及其后代继承，不能因普通命令可自动执行就绕过回环拒绝。这也是不能只给web_fetch加入口检查的原因。新的测试目录参数仅在m1-test构建启用，强制目录是本App数据根的直接子目录且以web-regression-开头，并预先创建；不读取、重命名或重置原有用户数据。

## 内网、提示注入、交易Key及费用

非回环IPv4私网、链路本地、本机其他网卡地址仍有残余风险；官方fetch没有Claude式工具层预检，Bash也可能访问这些地址。不能把“回环+全部IPv6阻断”称为全面SSRF/内网防火墙。未测试lo0其他别名或非IP通道，公网仍开放，Key外泄也不会因本规则自动解决。

与**trading-core ADR0006的Agent交易Key方案**及本产品ADR0006阶段C叠加：交易Key功能尚未开发、共享运行SHA不变；未来同Agent内联网内容可提示注入并读取环境Key/自编交易，外层回环规则不是硬风控、全量审计或防泄漏保证。是否拆成研究/交易Agent由用户后续决定，本次不拆。原M1只读Broker与数据源Key隔离保持。

官方deepseek-official搜索会产生辅助模型/检索调用，抓取内容进入上下文也可能增加token和费用；未真实调用、未查账单，不声明免费或固定费率。

## 验收记录与复现

| 项目 | 结果 |
| --- | --- |
| `cargo test --locked --offline` | 6通过、4默认忽略；不执行已有Keychain项用例 |
| `export_network_profile -- --ignored` | 1通过，导出实际生产函数生成的profile |
| `node scripts/test-network.mjs` | 两profile共12项通过：每端工具IPv4/DNS/IPv6/映射、curl全拒；example.com HTTPS200 |
| `sandbox_bundled_pty -- --ignored --nocapture` | 1通过，自带Node/node-pty正常，合成shell输出，未发模型请求 |
| 原有M1回归/HTTP就绪与嵌入 | 通过：串行1 spec/2测试，真实Harness HTTP就绪与嵌入、App/Harness/Broker退出和端口释放 |
| 原版设置、新会话草稿、退出回收 | 通过：原版通用设置、空白新会话草稿、正常退出后本次3进程消失/端口释放；未发消息，不把草稿当持久会话 |
| 真实搜索/网页模型工具、真实Key或交易 | 未执行，由用户自行验收 |

在desktop中使用已有依赖（无升级）：

```sh
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked --offline
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked --offline export_network_profile -- --ignored
node scripts/test-network.mjs
CARGO_HOME="$PWD/.build/cargo" CARGO_TARGET_DIR="$PWD/target" cargo test --manifest-path src-tauri/Cargo.toml --target aarch64-apple-darwin --locked --offline sandbox_bundled_pty -- --ignored --nocapture
# 先按desktop说明构建m1-test App，再运行；读取原有共享spec，不改共享仓库
node scripts/test-web-regression.mjs
```

网络探针在两profile内运行官方HTTP提供方的合成传输代码及curl，不等于真实Claude WebFetch/DeepSeek模型调用。基线先证明自建服务可达，再验证拒绝，避免把没有监听误当沙箱生效；公网仅example.com，不输出正文。报告/原生辅助程序/截图留在忽略的.build，正式数据不删除、不重命名，Keychain不读写。

失败尝试：首次探针缺少打包后的自身package元数据，补充合成workspace元数据后执行；只用localhost规则时映射回环失败、泛型ip与ip6组合时普通IPv4失败，均已修正为最终显式地址族并重测12项通过。任意IP/CIDR编译失败作为能力结论保留，不伪报支持。首次M1夹具放仓库内，Node会查找祖先旧部署node_modules，168个公开package.json路径被现有文件限制拒绝；改用全新App数据子目录后原有回归通过，没有扩大文件白名单或修改旧部署。

用户带自己的模型Key验收：搜一条最新新闻并核对来源；读指定公网网页；尝试127.0.0.1:3080应拒绝；确认沙箱内普通命令的默认审批行为，越权仍需审批/被拒；确认IPv6-only不可用。助手本轮未连接3080，不要求用户提供Key或未脱敏日志。

## 本地发行产物

同版本0.2.0无签名App已用现有锁文件/缓存离线重建，生产构建无m1-test参数；DMG生成及hdiutil verify通过。App普通文件逻辑大小918.40 MiB（不重复计符号链接），DMG 581.91 MiB，位于desktop/target/.../release/bundle/macos和desktop/dist；均忽略，不上传Git。不在正式用户目录启动新发行包；运行验收使用同一网络规则的无Key m1-test App及全新数据夹具，不把发行包重建等同真实模型验收。
