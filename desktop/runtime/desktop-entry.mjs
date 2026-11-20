// 只适配进程生命周期；仍运行官方 web profile，不覆盖权限或沙箱设置。
import { loadLayeredEnv } from '@deepseek-ai/dsh-app-boot';
import { runProfile } from '@deepseek-ai/dsh/profile-boot';
import { writeFile, rename, unlink } from 'node:fs/promises';
import { resolve } from 'node:path';

const descriptor = process.env.DSH_DESKTOP_DESCRIPTOR;
const launchId = process.env.DSH_DESKTOP_LAUNCH_ID;
if (!descriptor || !launchId || !process.env.DSH_HOME) {
  throw new Error('缺少桌面启动参数');
}
if (!resolve(descriptor).startsWith(resolve(process.env.DSH_HOME, '..') + '/')) {
  throw new Error('启动描述文件必须位于应用数据目录');
}

// 父进程意外退出时也请求官方生命周期释放服务。
const parent = process.ppid;
let lifecycle;
const orphanWatch = setInterval(() => {
  if (process.ppid !== parent) {
    lifecycle?.shutdown.interrupt(0);
  }
}, 1000);
orphanWatch.unref();

try {
  lifecycle = await runProfile({
    environment: loadLayeredEnv('dsh'),
    profile: 'web',
    patchFiles: [],
    args: ['--host', '127.0.0.1', '--port', '0', '--no-open'],
  });
  await lifecycle.ctx.get('loader')?.await();
  // 官方 Workspace registry 的首次初始化接口。必须在发布启动描述、
  // 允许 WebView 连接之前完成，防止 Web controller 的 Documents 默认策略先执行。
  const registry = lifecycle.ctx.get('workspaceRegistry');
  const workspaceDirectory = resolve(process.env.DSH_HOME, '..', 'workspace');
  if (!registry || resolve(process.cwd()) !== workspaceDirectory) {
    throw new Error('应用工作区或官方工作区服务不符合预期');
  }
  const workspace = await registry.initializeDefault(async () => workspaceDirectory);
  if (!workspace || resolve(workspace.path) !== workspaceDirectory) {
    // 不自动访问、迁移或覆盖旧登记的目录；异常数据必须人工处理。
    throw new Error('默认工作区不是应用数据目录下的 workspace，请先处理客户端自身的旧测试数据');
  }
  const server = lifecycle.ctx.get('webServer');
  const connection = lifecycle.ctx.get('connection');
  if (!server || !connection) throw new Error('Harness 的 Web 服务未就绪');
  const origin = server.getOrigin();
  const url = new URL(origin);
  if (url.hostname !== '127.0.0.1' || url.protocol !== 'http:') {
    throw new Error('Harness 未绑定预期的本机地址');
  }
  const payload = {
    launchId,
    pid: process.pid,
    port: Number(url.port),
    origin,
    launchUrl: connection.authenticatedUrl(origin),
    node: process.execPath,
    nodeVersion: process.version,
    workspace: workspace.path,
    defaultWorkspaceId: workspace.id,
  };
  const temporary = descriptor + '.tmp';
  await writeFile(temporary, JSON.stringify(payload), { mode: 0o600 });
  await rename(temporary, descriptor);
} catch (error) {
  console.error('桌面 Harness 启动失败：', error);
  await unlink(descriptor).catch(() => {});
  if (lifecycle) await lifecycle.shutdown.shutdown(1);
  process.exitCode = 1;
}
