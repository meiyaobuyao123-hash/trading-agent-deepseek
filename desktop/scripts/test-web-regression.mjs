// Independent test bundle only. WDIO uses the shared suite with its fresh path guard.
import {readFile,writeFile,mkdir,readdir,lstat} from 'node:fs/promises';
import {execFileSync,spawn} from 'node:child_process';
import path from 'node:path';
import {createServer} from 'node:net';
import {once} from 'node:events';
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
 let state;
 await browser.waitUntil(async()=>{
   state=await browser.execute(async()=>await window.__TAURI_INTERNALS__.invoke('test_agent_status'));
   return state.ready;
 },{timeout:90000,interval:500,timeoutMsg:'Harness readiness before PID and port capture'});
 if(!state.ready||[0,3080,3090].includes(state.port)||!state.harnessPid||!state.brokerPid)throw new Error('Invalid test runtime metadata');
 fs.writeFileSync(${JSON.stringify(path.join(root, 'runtime-status.json'))},JSON.stringify({
   appPid:state.appPid,harnessPid:state.harnessPid,brokerPid:state.brokerPid,port:state.port
 }));
});});
`);
// A manual preview can own the default WDIO port. Never send it test commands.
const reservation = createServer();
reservation.listen(0,'127.0.0.1');
await once(reservation,'listening');
const embeddedPort=reservation.address().port;
if([3080,3090,4445].includes(embeddedPort))throw Error('reserved port');
const config = path.join(root, 'wdio.conf.mjs');
await writeFile(config, `import fs from 'node:fs';
import {config as original} from ${JSON.stringify(pathToFileURL(path.join(shared, 'scripts/wdio.conf.mjs')).href)};
const [service,settings]=original.services[0];
const services=[[service,{...settings,embeddedPort:${embeddedPort},appArgs:[...settings.appArgs,'-AppleInterfaceStyle','Dark']}]];
export const config={...original,services,specs:[${JSON.stringify(spec)}]};
`);
await new Promise(resolve=>reservation.close(resolve));
const child = spawn(process.execPath, [path.join(shared, 'node_modules/@wdio/cli/bin/wdio.js'), 'run', config], {
  cwd: root,
  env: { DSH_UI_REVIEW:process.env.DSH_UI_REVIEW, DSH_UI_SEPARATE_TARGET:process.env.DSH_UI_SEPARATE_TARGET, DSH_TEST_OWNER:process.env.DSH_TEST_OWNER, DSH_TEST_APP_RUN:process.env.DSH_TEST_APP_RUN, DSH_TEST_RUN:process.env.DSH_TEST_RUN, PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8', TMPDIR: process.env.TMPDIR ?? '/tmp' },
  stdio: 'inherit',
});
child.once('exit', async code => {
  if (code !== 0) process.exitCode = code ?? 1;
  try {
    const app = isolatedRun(true,true);
    let state;
    try {
      state = JSON.parse(await readFile(path.join(root, 'runtime-status.json'), 'utf8'));
    } catch (error) {
      if(error.code!=='ENOENT')throw error;
      // A driver failure can prevent the metadata test itself from running.
      // Never guess a PID or touch another process. Check the owned workspace too.
      const runtime=path.join(app,'runtime');
      if(!(await lstat(runtime)).isDirectory())throw Error('invalid runtime directory');
      const launches=(await readdir(runtime)).filter(name=>/^launch-\d+-\d+\.json$/.test(name));
      if(launches.length!==1)throw Error('缺少本轮进程信息，无法验证回收');
      const file=path.join(runtime,launches[0]);
      if(!(await lstat(file)).isFile())throw Error('invalid launch descriptor');
      const {pid,port}=JSON.parse(await readFile(file,'utf8'));
      state={appPid:Number(launches[0].split('-')[1]),harnessPid:pid,port};
    }
    const pids=[state.appPid,state.harnessPid];
    if(state.brokerPid!==undefined)pids.push(state.brokerPid);
    if(!pids.every(pid=>Number.isSafeInteger(pid)&&pid>1)||!Number.isInteger(state.port)||
       state.port<=0||state.port>65535||[3080,3090].includes(state.port))throw Error('无效的回收检查参数');
    const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };
    for (let count = 0; count < 40 && pids.some(alive); count++) await new Promise(resolve => setTimeout(resolve, 250));
    const exited=!pids.some(alive);
    let listening = false;
    try { listening = !!execFileSync('/usr/sbin/lsof', ['-nP', `-iTCP:${state.port}`, '-sTCP:LISTEN'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); } catch (error) { if (error.status !== 1) throw error; }
    let occupied=false;
    try { occupied=!!execFileSync('/usr/sbin/lsof',['-nP','-t','+D',app],{encoding:'utf8',stdio:['ignore','pipe','ignore']}).trim(); }
    catch(error){if(error.status!==1)throw error;}
    console.log('cleanup check',state.appPid,state.harnessPid,state.brokerPid??'workspace check',state.port,{exited,listening,occupied});
    if(!exited||listening||occupied)throw Error('本次进程、目录或端口未释放');
    if(!state.brokerPid)throw Error('已核查本轮目录、进程和端口，但缺少 Broker PID');
    const appearance=JSON.parse(await readFile(path.join(isolatedRun(true,true),'trading','connections.json'),'utf8')).settings.appearance;
    if(appearance!=='dark')throw Error('已保存的测试外观发生变化');
    console.log('dark setting persisted after exit passed');
    const report = { appExited: true, harnessExited: true, brokerExited: true, portReleased: true, noKey: true };
    await writeFile(path.join(root, 'cleanup.json'), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report));
  } catch (error) { console.error(error.message); process.exitCode = 1; }
});
