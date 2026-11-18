# DeepSeek Agent 部署说明

框架为 **DeepSeek Harness（`@deepseek-ai/dsh@0.2.2-rc.1`，Cordis 插件架构）**。本目录保存既有的本地部署，尚未开发交易功能。`harness.py` 是 Python 进程管理脚本，实际服务由 Node.js 中的官方 Harness 包提供。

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
