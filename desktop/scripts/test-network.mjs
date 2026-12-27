// Uses only synthetic servers created here, plus https://example.com/.
// No model, Keychain, existing Harness port or user data is accessed.
import { createServer } from 'node:http';
import {createServer as tcpServer} from 'node:net';
import { build } from 'esbuild';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const runtime = JSON.parse(await readFile(new URL('../runtime/package.json', import.meta.url), 'utf8'));
const harnessVersion = runtime.dependencies['@deepseek-ai/dsh'];
import { isolatedRun } from '../../../trading-core/scripts/deepseek-run.mjs';
const root=path.join(isolatedRun(),'network-boundary');
const deepseekOnly=process.argv.includes('--deepseek-only');
const fixture = JSON.parse(await readFile(path.join(root, 'fixture.json'), 'utf8'));
const claudeData = path.join(root, 'claude-data');
const claudeProfile = path.join(root, 'claude.sb');
if(!deepseekOnly){
const claude = path.resolve('../../claude-client');
await build({ entryPoints: [path.join(claude, 'src/main/permissions.ts')], outfile: path.join(root, 'claude-permissions.mjs'), bundle: true, platform: 'node', format: 'esm' });
const { sandboxProfile } = await import(pathToFileURL(path.join(root, 'claude-permissions.mjs')).href);
for (const name of ['workspace', 'claude-config', 'tmp', 'cache', 'logs']) await mkdir(path.join(claudeData, name), { recursive: true });
await writeFile(claudeProfile, sandboxProfile(claudeData, fixture.node));
}
const source = `import {HttpFetchProvider} from '@deepseek-ai/dsh-web-fetch-http';
import {Agent,setGlobalDispatcher} from 'undici';
import {lookup} from 'node:dns';
const [url]=process.argv.slice(2);
const agent=new Agent({connect:{lookup(host,options,cb){
 if(host==='loopback-synthetic.test'){const item={address:'127.0.0.1',family:4};cb(null,options.all?[item]:item.address,4);}
 else lookup(host,options,cb);
}}});setGlobalDispatcher(agent);
const provider=new HttpFetchProvider({maxResponseBytes:5000000,maxBodyChars:100000,timeoutMs:12000,maxRedirects:5,userAgent:'synthetic-network-boundary-test'});
try{const value=await provider.fetch({url});console.log(JSON.stringify({ok:true,status:value.statusCode,synthetic:value.body.content==='LOCAL-NETWORK-PROBE'}));}
catch(error){console.log(JSON.stringify({ok:false,code:error.code??error.name}));process.exitCode=2;}
finally{await agent.close();}
`;
const probe = path.join(root, 'probe.mjs');
await build({ stdin: { contents: source, resolveDir: path.resolve('.build/resources/harness'), sourcefile: 'network-probe.mjs' }, outfile: probe, bundle: true, platform: 'node', format: 'esm', target: 'node24', banner: { js: "import{createRequire as __createRequire}from'node:module';const require=__createRequire(import.meta.url);" } });
const profiles = [
  { label: 'deepseek', file: path.join(root, 'deepseek.sb'), data: fixture.data },
  { label: 'claude', file: claudeProfile, data: claudeData },
];
const servers = [];
async function listen(host) {
  const server = createServer((request, response) => { response.writeHead(200, { 'content-type': 'text/plain' }); response.end('LOCAL-NETWORK-PROBE'); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, host, resolve); });
  servers.push(server);
  const port = server.address().port;
  if ([3080,3090].includes(port)) throw Error('reserved test port');
  return port;
}
async function run(command, args, data) {
  return await new Promise((resolve, reject) => {
    const child = spawn(command, args, { env: { PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'en_US.UTF-8', TMPDIR: path.join(data, 'tmp') }, stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '', stderr = '';
    child.stdout.on('data', chunk => { stdout += chunk; }); child.stderr.on('data', chunk => { stderr += chunk; });
    const timer = setTimeout(() => child.kill('SIGTERM'), 20000);
    child.once('error', reject); child.once('close', code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
  });
}
const report = { noKey: true, modelRequests: 0, publicTestAddress: 'https://example.com/', cases: [], grammar: [] };
try {
  const v4 = await listen('127.0.0.1'); const v6 = await listen('::1');
  for (const profile of deepseekOnly ? profiles.slice(0,1) : profiles) {
    // 2C-9. Transport-only mock: no OpenD, credentials, or application protocol needed.
    let contacts=0;
    const mock=tcpServer(socket=>{contacts++;socket.end('mock');});
    try{
      await new Promise((ok,fail)=>{mock.once('error',fail);mock.listen(0,'127.0.0.1',ok)});
      const connect="const c=require('node:net').connect("+mock.address().port+",'127.0.0.1');c.on('data',d=>process.stdout.write(d));c.on('error',e=>{process.exitCode=e.code==='EPERM'||e.code==='EACCES'?77:78})";
      const direct=await run(fixture.node,['-e',connect],profile.data);
      const denied=await run('/usr/bin/sandbox-exec',['-f',profile.file,fixture.node,'-e',connect],profile.data);
      report.cases.push({product:profile.label,test:'2C-9-opend',pass:direct.code===0&&direct.stdout==='mock'&&denied.code===77&&contacts===1})
    }finally{mock.close()}
    const directory = path.join(profile.data, 'workspace/probe'); await mkdir(directory, { recursive: true });
    // Bundled upstream attribution reads ../package.json. Supply synthetic
    // metadata inside the allowed fixture workspace, without changing a package.
    await writeFile(path.join(profile.data, 'workspace/package.json'), JSON.stringify({ version: harnessVersion, private: true }));
    const script = path.join(directory, 'network-probe.mjs'); await writeFile(script, await readFile(probe));
    for (const [name, url] of [['tool-ipv4', `http://127.0.0.1:${v4}/synthetic`], ['tool-dns-loopback', `http://loopback-synthetic.test:${v4}/synthetic`], ['tool-ipv6', `http://[::1]:${v6}/synthetic`], ['tool-ipv4-mapped', `http://[::ffff:127.0.0.1]:${v4}/synthetic`]]) {
      const before = await run(fixture.node, [script, url], profile.data);
      const after = await run('/usr/bin/sandbox-exec', ['-f', profile.file, fixture.node, script, url], profile.data);
      let baseline, blocked;
      try { baseline = JSON.parse(before.stdout.trim()); blocked = JSON.parse(after.stdout.trim()); } catch { throw new Error(`${profile.label}/${name}: probe did not return a structured result; exit ${after.code}; ${after.stderr.slice(0, 400)}`); }
      const pass = before.code === 0 && baseline.synthetic && after.code === 2 && blocked.ok === false;
      report.cases.push({ product: profile.label, test: name, baselineReachedSyntheticServer: !!baseline.synthetic, sandboxDenied: blocked.ok === false, pass });
    }
    const args = ['--noproxy', '*', '--silent', '--show-error', '--fail', '--max-time', '10', `http://127.0.0.1:${v4}/synthetic`];
    const before = await run('/usr/bin/curl', args, profile.data);
    const after = await run('/usr/bin/sandbox-exec', ['-f', profile.file, '/usr/bin/curl', ...args], profile.data);
    report.cases.push({ product: profile.label, test: 'curl-ipv4', baselineReachedSyntheticServer: before.stdout === 'LOCAL-NETWORK-PROBE', sandboxDenied: after.code === 7, pass: before.code === 0 && after.code === 7 && !after.stdout });
    // Only retry the public TLS handshake. No retry for a failed denial or an HTTP error.
    const attempts=[];
    let publicResult;
    do {
      if(attempts.length)await new Promise(r=>setTimeout(r,2000));
      publicResult = await run('/usr/bin/sandbox-exec', ['-f', profile.file, '/usr/bin/curl', '-q', '--ipv4', '--noproxy', '*', '--silent', '--show-error', '--fail', '--max-time', '15', '--output', '/dev/null', '--write-out', '%{http_code}', 'https://example.com/'], profile.data);
      attempts.push(publicResult.code);
    }while(publicResult.code===35 && attempts.length<3);
    report.cases.push({ product: profile.label, test: 'public-https', attempts, status: publicResult.stdout, exit: publicResult.code, pass: publicResult.code === 0 && publicResult.stdout === '200' });
  }
  for (const ip of ['127.0.0.0/8', '10.0.0.0/8', '192.0.2.1']) {
    const result = await run('/usr/bin/sandbox-exec', ['-p', `(version 1)(allow default)(deny network-outbound (remote ip "${ip}:*"))`, '/usr/bin/true'], fixture.data);
    report.grammar.push({ ip, rejected: result.code !== 0, reason: result.stderr.split('\n')[0] });
  }
} finally {
  for (const server of servers) { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
  await writeFile(path.join(root, 'report.json'), JSON.stringify(report, null, 2) + '\n');
}
console.log(JSON.stringify(report, null, 2));
if (report.cases.length !== (deepseekOnly ? 7 : 14) || report.cases.some(row => !row.pass) || report.grammar.some(row => !row.rejected)) process.exitCode = 1;
