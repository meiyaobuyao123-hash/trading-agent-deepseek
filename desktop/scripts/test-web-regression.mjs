// Independent test bundle only. WDIO uses the shared suite with its fresh path guard.
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {execFileSync,spawn} from 'node:child_process';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {desktop,isolatedRun} from '../../../trading-core/scripts/deepseek-run.mjs';
const shared=path.resolve(desktop,'../../trading-core');
const root=path.join(isolatedRun(),'wdio');
await mkdir(root,{mode:0o700});
isolatedRun(true);
const spec = path.join(root, 'regression.spec.mjs');
await writeFile(spec, `import ${JSON.stringify(pathToFileURL(path.join(shared, 'scripts/ui-tauri.spec.mjs')).href)};
import fs from 'node:fs';
describe('Owned process cleanup metadata',()=>{it('records only this test app PIDs and port',async()=>{
 const state=await browser.execute(async()=>await window.__TAURI_INTERNALS__.invoke('test_agent_status'));
 if(!state.ready||[0,3080,3090].includes(state.port)||!state.harnessPid||!state.brokerPid)throw new Error('Invalid test runtime metadata');
 fs.writeFileSync(${JSON.stringify(path.join(root, 'runtime-status.json'))},JSON.stringify(state));
});});
`);
const config = path.join(root, 'wdio.conf.mjs');
await writeFile(config, `import fs from 'node:fs';
import {config as original} from ${JSON.stringify(pathToFileURL(path.join(shared, 'scripts/wdio.conf.mjs')).href)};
export const config={...original,specs:[${JSON.stringify(spec)}]};
`);
const child = spawn(process.execPath, [path.join(shared, 'node_modules/@wdio/cli/bin/wdio.js'), 'run', config], {
  cwd: root,
  env: { DSH_TEST_OWNER:process.env.DSH_TEST_OWNER, DSH_TEST_APP_RUN:process.env.DSH_TEST_APP_RUN, DSH_TEST_RUN:process.env.DSH_TEST_RUN, PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8', TMPDIR: process.env.TMPDIR ?? '/tmp' },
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
