// 使用官方 web profile，在最后一层加载产品预设。权限和沙箱由宿主管理。
import { loadLayeredEnv } from '@deepseek-ai/dsh-app-boot';
import { runProfile } from '@deepseek-ai/dsh/profile-boot';
import { writeFile, rename, unlink } from 'node:fs/promises';
import { resolve } from 'node:path';

const descriptor = process.env.DSH_DESKTOP_DESCRIPTOR;
const launchId = process.env.DSH_DESKTOP_LAUNCH_ID;
if (!descriptor || !launchId || !/^[a-z0-9-]+$/i.test(launchId) || !process.env.DSH_HOME) {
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
  const root=new URL('./trading/',import.meta.url);
  const {readFile}=await import('node:fs/promises');
  const patch=resolve(descriptor,'..','trading-'+launchId+'.yml');
  const template=await readFile(new URL('trading.patch.yml',root),'utf8');
  const rendered=template.replace("'__MARKET_PLUGIN_URL__'",JSON.stringify(new URL('trading-tools.mjs',root).href))
    .replace('./brand/lib/index.js',JSON.stringify(new URL('brand/lib/index.js',root).href));
  await writeFile(patch,rendered,{flag:'wx',mode:0o600});
  lifecycle = await runProfile({
    environment: loadLayeredEnv('dsh'),
    profile: 'web',
    patchFiles: [patch],
    args: ['--host', '127.0.0.1', '--port', '0', '--no-open'],
  });
  await lifecycle.ctx.get('loader')?.await();
  const {ctx} = lifecycle;
  const presets = ctx.get('agentPresets');
  if (!presets) throw new Error('未加载预设服务');
  const available = await presets.list();
  if (available.length !== 1 || available[0].id !== 'trading' || available[0].broken) {
    throw new Error('交易研究预设异常，已停止启动');
  }
  if (presets.defaultId !== 'trading') {
    // 只更新默认选择，不改旧会话绑定及其他用户设置。
    await ctx.get('settings').update('agent-preset-registry', {selectedDefault: 'trading'});
    if (presets.defaultId !== 'trading') throw new Error('无法应用交易研究预设');
  }
  // 官方 Workspace registry 的首次初始化接口。必须在发布启动描述、
  // 允许 WebView 连接之前完成，防止 Web controller 的 Documents 默认策略先执行。
  const registry = lifecycle.ctx.get('workspaceRegistry');
  const workspaceDirectory = resolve(process.env.DSH_HOME, '..', 'workspace');
  if (!registry || resolve(process.cwd()) !== workspaceDirectory) {
    throw new Error('应用工作区或官方工作区服务不符合预期');
  }
  const workspace = await registry.initializeDefault(async () => workspaceDirectory);
  const mainDirectory = workspace?.defaultEnvironmentId &&
    await registry.environments.mainDirectory(workspace.defaultEnvironmentId);
  if (!mainDirectory || resolve(mainDirectory) !== workspaceDirectory) {
    // 不自动访问、迁移或覆盖旧登记的目录；异常数据必须人工处理。
    throw new Error('默认工作区不是应用数据目录下的 workspace，请先处理客户端自身的旧测试数据');
  }
  const server = lifecycle.ctx.get('webServer');
  if (!server) throw new Error('Harness 的 Web 服务未就绪');
  const origin = server.getOrigin();
  const url = new URL(origin);
  if (url.hostname !== '127.0.0.1' || url.protocol !== 'http:') {
    throw new Error('Harness 未绑定预期的本机地址');
  }
  const entries = [];
  ctx.emit(server, 'webserver/entry-url', origin, entries);
  const local = entries.filter(entry => entry.open === true);
  if (local.length !== 1 || typeof local[0].url !== 'string') {
    throw new Error('Harness 未提供唯一的本机入口');
  }
  const page = new URL(local[0].url);
  if (page.origin !== url.origin || page.username || page.password || page.pathname !== '/' ||
      page.searchParams.getAll('token').length !== 1 || !page.searchParams.get('token')) {
    throw new Error('Harness 入口与本机服务不符');
  }
  const payload = {
    launchId,
    pid: process.pid,
    port: Number(url.port),
    origin,
    launchUrl: page.href,
    node: process.execPath,
    nodeVersion: process.version,
    workspace: mainDirectory,
    defaultWorkspaceId: workspace.id,
  };
  const temporary = descriptor + '.tmp';
  await writeFile(temporary, JSON.stringify(payload), { mode: 0o600 });
  await rename(temporary, descriptor);
} catch (error) {
  // Only consult official inactive-entry metadata. Never dump the document, cause or startup logs.
  const failures = error instanceof AggregateError ? error.errors : [error];
  const credentialsFailed = failures.some(failure => Array.isArray(failure?.entries) &&
    failure.entries.some(entry => entry.id === 'credentials' && entry.required === true));
  // 上游异常可能含临时地址，拒绝输出整段异常或调用栈。
  if (credentialsFailed) console.error('本机凭据服务启动失败，请检查文件格式和权限');
  else console.error('桌面 Harness 启动失败', error instanceof Error &&
    /^(?:Harness |默认工作区|未加载预设|交易研究预设|无法应用交易|应用工作区)/.test(error.message)
    && !/[:/?=&\r\n]/.test(error.message) ? error.message : '请检查内置组件及预设');
  await unlink(resolve(descriptor,'..','trading-'+launchId+'.yml')).catch(()=>{});
  await unlink(descriptor).catch(() => {});
  if (lifecycle) await lifecycle.shutdown.shutdown(1);
  process.exitCode = credentialsFailed ? 78 : 1;
}
