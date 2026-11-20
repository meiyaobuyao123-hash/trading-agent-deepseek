# 决策 0002：独立打包原版 Harness 的 Mac 客户端

日期：2026-11-20。

## 背景

现有本地部署已可运行，但依赖本机 Node、项目数据和品牌插件。本次只提供独立 Mac 客户端，不更改现有部署，不接交易数据或开发交易功能。

## 决定

在 `deepseek-agent/desktop/` 使用 Tauri 2。App 资源携带官方 arm64 Node `24.12.0` 及按锁文件安装的 `@deepseek-ai/dsh@0.2.2-rc.1`。应用名称和 bundle id 集中在 `src-tauri/tauri.conf.json`。不使用现有 `.dsh/`，不打包 `deepbyte-brand`。

Rust 管理 Node 子进程和窗口。Node 通过 Harness 导出的 profile 生命周期启动默认 Web profile，使用 `127.0.0.1` 和端口 `0`；取得运行上下文中的真实端口和官方认证链接后写入应用私有启动描述文件。Rust 轮询官方 HTTP 认证入口，成功后打开网页，不解析日志。

应用管理的数据、工作区、日志和缓存统一放在 `~/Library/Application Support/<bundle id>/`。WebView 使用非持久化浏览器存储，持久化设置仍由 Harness 管理。沿用官方沙箱和访问控制；不向远程网页开放 Tauri 命令权限。

用操作系统文件锁实现单实例。退出时先正常终止自有进程组和子进程，超时后清理仍存活的自有进程。`.app` 由 Tauri 构建，`.dmg` 用 `hdiutil` 从本项目内的暂存目录生成，避免额外依赖安装脚本。

## 后果

运行时不需要用户安装 Node 或联网下载依赖，现有部署保持独立。代价是安装包较大，升级 Harness 或 Node 需要重新构建并验证原生模块兼容性。第一版仅 Apple 芯片，不做 Developer ID 签名或公证；系统拦截需由使用者自行允许。

应用数据含凭据、会话和网页访问令牌，不进入版本控制。原部署的配置与数据不会自动迁入客户端。交易相关共享层及两个 Agent 的既有分工保持不变。
