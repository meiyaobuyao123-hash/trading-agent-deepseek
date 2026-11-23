// Read the existing shared M1 spec; keep artifacts here and data in a fresh
// app-owned test subdirectory, never the user's existing runtime directories.
// No shared source changes, Keychain access, vendor calls or user-data reset.
import { build } from 'esbuild';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { execFileSync, spawn } from 'node:child_process';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { randomUUID } from 'node:crypto';
import os from 'node:os';
const desktop = process.cwd(); const shared = path.resolve('../../trading-core');
const id = randomUUID();
const root = path.join(desktop, '.build/web-regression', id);
await mkdir(root, { recursive: true });
// Keep Harness profiles outside the source tree: otherwise Node's resolver
// discovers the unchanged legacy deployment's ancestor node_modules.
const data = path.join(os.homedir(), 'Library/Application Support/com.wenruiwei.tradingagent.deepseek', 'web-regression-' + id);
await mkdir(path.dirname(data), { recursive: true });
await mkdir(data, { recursive: false });
const helper = path.join(root, 'exchange-helper');
const original = await readFile(path.join(shared, 'native/exchange-helper.swift'), 'utf8');
const marker = 'panel.center(); panel.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)';
if (!original.includes(marker)) throw new Error('原有合成helper插入点变化，未运行回归');
const fixture = original.replace(marker, marker + `
 DispatchQueue.main.asyncAfter(deadline:.now()+0.2){
  self.fields["apiKey"]?.stringValue="SYNTHETIC_NOT_A_REAL_KEY"
  self.fields["secret"]?.stringValue="SYNTHETIC_NOT_A_REAL_SECRET"
  self.fields["passphrase"]?.stringValue="SYNTHETIC_PASSPHRASE"
  self.submit()
 }`);
const swift = path.join(root, 'exchange-helper.swift'); await writeFile(swift, fixture);
execFileSync('/usr/bin/xcrun', ['swiftc', '-module-cache-path', path.join(desktop, '.build/clang'), swift, '-o', helper, '-Xlinker', '-sectcreate', '-Xlinker', '__TEXT', '-Xlinker', '__info_plist', '-Xlinker', path.join(desktop, '.build/exchange-info.plist')], { stdio: 'inherit' });
const broker = path.join(root, 'test-broker.mjs');
await build({ entryPoints: [path.join(shared, 'packages/core/test/broker-fixture.ts')], outfile: broker, bundle: true, platform: 'node', format: 'esm', target: 'node24', packages: 'external', plugins: [{ name: 'synthetic-helper', setup(builder) {
  builder.onLoad({ filter: /broker-fixture\.ts$/ }, async args => ({ contents: (await readFile(args.path, 'utf8')).replace('__TEST_HELPER__', helper), loader: 'ts' }));
} }] });
const binary = path.join(desktop, 'target/aarch64-apple-darwin/debug/bundle/macos/DeepSeek Trading Agent.app/Contents/MacOS/deepseek-harness-desktop');
const spec = path.join(root, 'regression.spec.mjs');
await writeFile(spec, `import ${JSON.stringify(pathToFileURL(path.join(shared, 'scripts/ui-tauri.spec.mjs')).href)};
import fs from 'node:fs';
describe('Owned process cleanup metadata',()=>{it('records only this test app PIDs and port',async()=>{
 const state=await browser.execute(async()=>await window.__TAURI_INTERNALS__.invoke('test_agent_status'));
 if(!state.ready||state.port===3080||!state.harnessPid||!state.brokerPid)throw new Error('Invalid test runtime metadata');
 fs.writeFileSync(${JSON.stringify(path.join(root, 'runtime-status.json'))},JSON.stringify(state));
});});
`);
const config = path.join(root, 'wdio.conf.mjs');
await writeFile(config, `import fs from 'node:fs';
import {config as original} from ${JSON.stringify(pathToFileURL(path.join(shared, 'scripts/wdio.conf.mjs')).href)};
const binary=${JSON.stringify(binary)};
export const config={...original,onPrepare(){},specs:[${JSON.stringify(spec)}],services:[['@wdio/tauri-service',{appBinaryPath:binary,driverProvider:'embedded',appArgs:[${JSON.stringify('--m1-test-broker=' + broker)},${JSON.stringify('--m1-test-data=' + data)}],captureBackendLogs:false,captureFrontendLogs:false}]],capabilities:[{browserName:'tauri','tauri:options':{application:binary}}]};
`);
await writeFile(path.join(desktop, '.build/web-regression/latest.json'), JSON.stringify({ root, data, config }, null, 2));
if (process.argv.includes('--interactive')) {
  const app = spawn(binary, ['--m1-test-broker=' + broker, '--m1-test-data=' + data, '--diagnostic-no-key'], {
    env: { PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8', TMPDIR: process.env.TMPDIR ?? '/tmp' },
    stdio: 'ignore', detached: true,
  });
  app.unref();
  await writeFile(path.join(root, 'interactive.json'), JSON.stringify({ appPid: app.pid, data }, null, 2));
  console.log(JSON.stringify({ appPid: app.pid, data, interactive: true, realKeyUsed: false }));
  process.exit(0);
}
const child = spawn(process.execPath, [path.join(shared, 'node_modules/@wdio/cli/bin/wdio.js'), 'run', config], {
  cwd: root,
  env: { PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8', TMPDIR: process.env.TMPDIR ?? '/tmp' },
  stdio: 'inherit',
});
child.once('exit', async code => {
  if (code !== 0) { process.exitCode = code ?? 1; return; }
  try {
    const state = JSON.parse(await readFile(path.join(root, 'runtime-status.json'), 'utf8'));
    const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };
    for (let count = 0; count < 40 && [state.appPid, state.harnessPid, state.brokerPid].some(alive); count++) await new Promise(resolve => setTimeout(resolve, 250));
    if ([state.appPid, state.harnessPid, state.brokerPid].some(alive)) throw new Error('本次测试进程仍然存活');
    let listening = false;
    try { listening = !!execFileSync('/usr/sbin/lsof', ['-nP', `-iTCP:${state.port}`, '-sTCP:LISTEN'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); } catch (error) { if (error.status !== 1) throw error; }
    if (listening) throw new Error('本次Harness端口仍在监听');
    const report = { appExited: true, harnessExited: true, brokerExited: true, portReleased: true, noKey: true };
    await writeFile(path.join(root, 'cleanup.json'), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report));
  } catch (error) { console.error(error.message); process.exitCode = 1; }
});
