import {isolatedRun} from '../../../trading-core/scripts/deepseek-run.mjs';
import {createRequire} from 'node:module';
import http from 'node:http';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {Socket} from 'node:net';
import {createInterface} from 'node:readline';
import {setTimeout as sleep} from 'node:timers/promises';
import {readFileSync,existsSync,unlinkSync} from 'node:fs';
import {join} from 'node:path';
import {strict as assert} from 'node:assert';
const {chromium}=createRequire(new URL('../../../trading-core/package.json',import.meta.url))('@playwright/test');
const root=isolatedRun(false,true),app=isolatedRun(true,true);
const [mode,port]=process.argv.slice(2);
const pipe=new Socket({fd:Number(process.env.DSH_TEST_PIPE),readable:true,writable:true});
const reader=createInterface({input:pipe})[Symbol.asyncIterator]();
const control=async command=>{pipe.write(command+'\n');return JSON.parse((await reader.next()).value)};
const agent='http://127.0.0.1:'+port;
const roster=JSON.parse(readFileSync(new URL('../.build/resources/web/entrances.json',import.meta.url)));
const base='http://127.0.0.1:3190';
const file=name=>join(app,'runtime',name);
const counts=(name='refresh-count')=>existsSync(file(name))?readFileSync(file(name),'utf8').trim().split('\n').map(Number):[];
let step='startup',browser,page,issued=[],token,leak=false,cookies=false,quit=false;
function stage(label){console.log('A2',label);step=label;}
async function until(fn,max=8000){
  const end=Date.now()+max;
  do{const v=await fn();if(v)return v;await sleep(100)}while(Date.now()<end);
  throw Error('deadline');
}
async function native(name){
  const path=file(name+'.json');if(existsSync(path))unlinkSync(path);
  await control(name);await until(()=>existsSync(path),3000);
  return JSON.parse(readFileSync(path,'utf8'));
}
async function open(){
  browser=await chromium.launch({channel:'chrome',chromiumSandbox:true,headless:true,
    args:['--use-mock-keychain','--no-proxy-server','--disable-background-networking','--disable-sync','--disable-component-update','--lang=zh-CN']});
  const ctx=await browser.newContext({locale:'zh-CN',viewport:{width:1240,height:820},serviceWorkers:'block'});
  await ctx.route('**/*',async route=>{
    const u=new URL(route.request().url());
    if(![base,agent].includes(u.origin))return route.abort();
    if(u.origin===agent){
      const req=route.request();
      const sample=JSON.stringify([u.href,await req.allHeaders(),req.postData()]);
      if([...issued,token].some(v=>v&&sample.includes(v)))leak=true;
    }
    return route.continue();
  });
  page=await ctx.newPage();
  page.setDefaultTimeout(8000);
  page.on('response',r=>{if(r.url().startsWith(base+'/') && r.headersArray)void r.headersArray().then(arr=>{if(arr.some(h=>h.name.toLowerCase()==='set-cookie'))cookies=true})});
  await page.goto(base+'/');await page.getByText('请从客户端打开网页版').waitFor();
  assert.equal(await page.title(),'MoneyAgent');
  if(mode==='all')await page.screenshot({path:join(root,'snap-login.png')});
  const code=await control('issue');issued.push(code);
  await page.goto('about:blank');await page.goto(base+'/#'+code);
  await page.locator('.tc-rail').waitFor();
  token=await page.evaluate(()=>localStorage.getItem('moneyagent-session'));
  assert.ok(token && page.url()===base+'/');
  await until(()=>page.frames().find(f=>f.url().startsWith(agent+'/')));
  const frame=page.frames().find(f=>f.url().startsWith(agent+'/'));
  await frame.locator('button').first().waitFor();
  return frame;
}
async function save(){
  stage('handoff');
  if(!page){await control('exchanges');await sleep(500);await control('connect')}
  else{
  await page.locator('.tc-rail [aria-label="交易所"]').click();
  await page.locator('.tc-empty button').click();}
  stage('handoff: dialog');
  await until(async()=>(await native('inspect')).shell[3].includes('连接账户'));
  if(page)assert.equal(await page.locator('.tc-dialog').count(),0);
  for(const hint of ['创建 Key','打开安全输入面板','保存到钥匙串']){
    await control('next');await sleep(350);
    stage('handoff: '+hint);
    try{await until(async()=>(await native('inspect')).shell[3].includes(hint))}
    catch(e){
      const {shell}=await native('inspect');
      console.log('wizard flags', ['创建 Key','打开安全输入面板','保存到钥匙串','拒绝','失败','无法','取消','超时','无效','请核对','网络'].map(k=>shell[3].includes(k)));throw e;
    }
  }
  stage('handoff: save');const at=Date.now();await control('next');
  if(!page){await until(async()=>(await native('inspect')).shell[2].includes('新连接'));return}
  await page.locator('.tc-links').getByText('新连接',{exact:true}).waitFor({timeout:5000});
  const elapsed=Date.now()-at;console.log('保存同步 ms',elapsed);assert.ok(elapsed<=5000);
}
async function check(){
  await until(async()=>{const s=await control('status');return s.ready && s.portal!=='starting'},90000);
  const status=await control('status');console.log('shell',status);
  if(mode==='busy'){
    assert.equal(status.portal,'busy');assert.equal(status.menu,'网页入口不可用：端口被占用');
    await control('settings');await sleep(500);
    assert.ok((await native('inspect')).shell[2].includes(status.menu));
    assert.equal(await control('issue'),null);
    await control('agent');await sleep(400);assert.ok((await native('inspect')).shown);
    return;
  }
  assert.equal(status.portal,'ready');
  await sleep(1200);await control('welcome');
  if(mode==='clock'){
    await save();
    await control('clock');
    const loads=status.shellLoads;
    assert.ok(loads>0);
    let lastInvalid='';
    async function eligible(){
      const sample=await native('inspect');
      assert.deepEqual(sample.shell.slice(0,2),[960,640]);
      assert.equal((await control('status')).shellLoads,loads,'shell unexpectedly reloaded');
      if(sample.shell[4]!=='visible'||sample.shown||!sample.shell[2].includes('新连接')){
        const {ordered,onSpace,uncovered,shown}=sample;
        const flags=JSON.stringify({ordered,onSpace,uncovered,shown,
          visibility:sample.shell[4],fixture:sample.shell[2].includes('新连接')});
        if(flags!==lastInvalid)console.log('invalid window',flags);
        lastInvalid=flags;
      }else lastInvalid='';
      return !sample.shown && sample.shell[4]==='visible' && sample.shell[2].includes('新连接')
        && (!page || (await page.evaluate(()=>document.visibilityState)==='visible' &&
          await page.locator('.tc-links').getByText('新连接',{exact:true}).isVisible()));
    }
    async function select(){
      await control('exchanges');
      if(page)await page.locator('.tc-rail [aria-label="交易所"]').click();
      await sleep(600);
    }
    async function measure(name){
      stage(name);const deadline=Date.now()+900000;await select();
      let tick=(await control('status')).ticks;
      await until(async()=>(await control('status')).ticks>tick,45000);
      await sleep(5000);tick=(await control('status')).ticks;
      let broker=counts().length,account=counts('account-count').length;
      const received=[];
      for(let valid=0;valid<10;){
        let ok=await eligible();
        let current=tick;
        while(current===tick){
          assert.ok(Date.now()<deadline,'15 minute limit');
          await sleep(1000);ok=(await eligible())&&ok;
          current=(await control('status')).ticks;
        }
        assert.equal(current,tick+1,'missing host signal');tick=current;
        await sleep(5000);ok=(await eligible())&&ok;
        assert.ok(Date.now()<=deadline);
        const hits=counts('account-count'),calls=counts();
        console.log(name,'signal',tick,'shell loads',loads,ok?'valid':'discarded','requests',hits.length-account,'broker',calls.length-broker);
        if(ok){
          assert.equal(hits.length-account,1);assert.equal(calls.length-broker,1);
          received.push(hits.at(-1));valid++;
        }else await select();
        account=hits.length;broker=calls.length;
      }
      assert.ok(received.every((t,i)=>i===0||t-received[i-1]>=25000));
      return received.length;
    }
    const single=await measure('single');
    await open();
    const dual=await measure('dual');
    assert.equal(single,10);assert.equal(single,dual);
    console.log('valid signals',single,dual);
    await browser.close();browser=null;page=null;
    await control('close');await until(async()=>!(await control('status')).visible);
    const before=counts('account-count').length;
    await sleep(240000);
    console.log('background 240s',counts('account-count').length-before,'shell loads',(await control('status')).shellLoads);
    return;
  }
  stage('chrome');
  const frame=await open();

  const sandbox=await page.locator('iframe').getAttribute('sandbox');
  for(const permission of ['allow-popups','allow-popups-to-escape-sandbox'])assert.ok(sandbox.split(' ').includes(permission));
  assert.equal(await page.locator('iframe').getAttribute('allow'),'clipboard-write');
  await page.reload();await page.locator('.tc-rail').waitFor();
  const tab=await page.context().newPage();
  await tab.goto(base+'/');await tab.locator('.tc-rail').waitFor();
  for(const t of [page,tab]){
    await t.locator('.tc-rail [aria-label="资产"]').click();
    await t.getByText('还没有可查看的资产').waitFor();
    await t.locator('.tc-rail [aria-label="Agent"]').click();
  }
  await tab.close();
  const active=await until(()=>page.frames().find(f=>f.url().startsWith(agent+'/')));
  await active.locator('button').first().waitFor();
  console.log('reload and two tabs OK');
  await exercise(active); // After a full refresh, use the new iframe.
}
function ask(path,body,headers={}){
  const options={headers:{...(body?{Origin:base,'Content-Type':'application/json'}:{}),...headers},method:body?'POST':'GET',agent:false};
  for(const key in options.headers)if(options.headers[key]===null)delete options.headers[key];
  return new Promise((resolve,reject)=>{
    const q=http.request(base+path,options,r=>{
      const h=r.headers;
      if(h['set-cookie']||Object.keys(h).some(k=>k.startsWith('access-control-'))||h['referrer-policy']!=='no-referrer')return reject(Error('response'));
      const csp=h['content-security-policy']??'';
      if(!csp.includes("frame-ancestors 'none'")||!csp.includes('frame-src '+agent+';')||!csp.includes("font-src 'self';")||!csp.includes("style-src 'self';"))return reject(Error('policy'));
      r.resume();r.once('end',()=>resolve(r.statusCode));
    });
    q.once('error',reject);q.end(body&&JSON.stringify(body));
  });
}
async function reject(name,status,path,body,headers){
  step=name;
  const actual=await ask(path,body,headers);
  console.log('拒绝',name,actual);assert.equal(actual,status);
}
async function security(frame){
  stage('security');
  const auth={Authorization:'Bearer '+token};
  const data={method:'view',args:[]};
  await reject('strategy-no-login',401,'/api/action',{name:'strategy',input:{op:'list'}});
  await reject('strategy-privilege',403,'/api/action',{name:'strategy',input:{op:'start'}},auth);
  await reject('strategy-frame',403,'/api/action',{name:'strategy',input:{op:'list'}},{...auth,Origin:agent});
  await reject('replay',401,'/api/login',{code:issued[0]});
  await reject('forged',401,'/api/login',{code:'0'.repeat(64)});
  await reject('host',403,'/api/bootstrap',null,{...auth,Host:'invalid.example:3190'});
  await reject('static-host',403,'/',null,{Host:'invalid.example:3190'});
  await reject('origin',403,'/api/trading',data,{...auth,Origin:agent});
  await reject('origin-missing',403,'/api/trading',data,{...auth,Origin:null});
  await reject('origin-null',403,'/api/trading',data,{...auth,Origin:'null'});
  await reject('no-token',401,'/api/bootstrap');
  await reject('no-stream-token',401,'/api/events');
  await reject('wrong-token',401,'/api/trading',data,{Authorization:'Bearer '+'b'.repeat(64)});
  await reject('cookie-only',401,'/api/trading',data,{Cookie:'session='+token});
  await reject('oversize',413,'/api/trading',{...data,dummy:'q'.repeat(16385)},auth);
  for(const [method,scope] of Object.entries(roster.methods))
    if(scope==='desktop')await reject(method,403,'/api/trading',{method,args:[]},auth);
  for(const method of ['appearance','other','constructor'])await reject(method,403,'/api/trading',{method,args:[]},auth);
  await reject('bad-action',403,'/api/action',{name:'connect',entry:{venue:'other',environment:'test'}},auth);
  await reject('bad-id',403,'/api/trading',{method:'disconnect',args:['../../test']},auth);
  assert.equal(await ask('/api/bootstrap',null,auth),200);
  step='iframe';
  const fence=await frame.evaluate(async root=>{
    let dom=false,api=false;
    try{void parent.document.body;dom=true}catch{}
    try{await fetch(root+'/api/bootstrap',{credentials:'include'});api=true}catch{}
    return {dom,api};
  },base);
  assert.deepEqual(fence,{dom:false,api:false});
  console.log('iframe DOM / API blocked');
  step='sandbox';
  const node=fileURLToPath(new URL('../target/ui-review/aarch64-apple-darwin/debug/bundle/macos/MoneyAgent Test.app/Contents/Resources/runtime/node/bin/node',import.meta.url));
  const cwd=join(node,'../../../harness');
  for(const kind of ['socket','web_fetch']){
    const script=kind==='socket'?
      "import net from 'node:net';net.connect(3190,'127.0.0.1').on('connect',()=>process.exit(1)).on('error',e=>process.exit(e.code==='EPERM'?0:2))":
      "import {HttpFetchProvider} from '@deepseek-ai/dsh-web-fetch-http';import {channel} from 'node:diagnostics_channel';let denied=false;channel('undici:client:connectError').subscribe(({error})=>{if(error.code==='EPERM')denied=true});const p=new HttpFetchProvider({maxResponseBytes:100000,maxBodyChars:5000,timeoutMs:5000,maxRedirects:0,userAgent:'probe'});try{await p.fetch({url:'http://127.0.0.1:3190/'});process.exit(1)}catch{process.exit(denied?0:2)}";
    const result=spawnSync('/usr/bin/sandbox-exec',['-f',file('probe.sb'),node,'--input-type=module','-e',script],{cwd,timeout:10000,env:{PATH:'/usr/bin:/bin',TMPDIR:join(app,'tmp')}});
    console.log('sandbox',kind,result.status===0?'EPERM':'unexpected '+result.status);
    assert.equal(result.status,0);
  }
}
async function snapshot(key,title){
  stage('screenshot-'+key);
  await control('show');
  await control(key);
  await page.locator('.tc-rail [aria-label="'+title+'"]').click();
  await page.evaluate(()=>document.fonts.ready);
  await sleep(700);
  const info=await native('inspect');
  const [width,height,mac]=info.shell;
  assert.deepEqual([width,height],[1240,820]);
  if(key==='agent'){
    const box=await page.locator('iframe').boundingBox();
    const rect=[box.x,box.y,box.x+box.width,box.y+box.height];
    console.log('agent rect mac/web',info.bounds,rect);
    assert.ok(info.shown&&rect.every((p,i)=>Math.abs(p-info.bounds[i])<=1));
  }else{
    assert.ok(!info.shown);
    const web=await page.locator('#trading-shell > .tc-shell').innerText();
    if(key==='settings'){
      console.log('settings fixture',info.shell[4],mac.includes('同花顺'),mac.includes('正常'));
      assert.ok(mac.includes('同花顺')&&mac.includes('正常')&&!mac.includes('SYNTHETIC_'));
      assert.equal(await page.locator('#pref-数据源 input').count(),0);
      assert.ok(web.includes('同花顺')&&web.includes('正常')&&!web.includes('SYNTHETIC_'));
    }
    const fields=key==='assets'?['新连接','USDT','余额','持仓','挂单']:key==='exchanges'?['新连接','最近检查','管理']:['在浏览器中打开','网页','刷新','模型'];
    console.log('missing field indices',fields.map((t,i)=>[i,mac.includes(t),web.includes(t)]).filter(([,a,b])=>!a||!b));
    assert.ok(fields.every(text=>mac.includes(text)&&web.includes(text)));
    if(key==='assets'||key==='exchanges'){
      const cells=await page.locator('tbody td:not(:has(time))').allInnerTexts();
      const flat=s=>s.replace(/\s/g,'');
      const missing=cells.map((value,i)=>flat(mac).includes(flat(value))?-1:i).filter(i=>i>=0);
      console.log('table fields',cells.length,'differences',missing);
      assert.ok(cells.length>0 && !missing.length);
    }
  }
  const name='snap-'+key;
  await control(name);await until(()=>existsSync(file(name+'.png')));
  await page.screenshot({path:join(root,name+'.png')});
}
async function chat(frame){
  stage('synthetic-dialog');
  for(let i=0;i<5;i++){
    const guide=frame.getByRole('button',{name:/^(继续|我知道了|开始使用|稍后配置|Continue|Configure later)$/}).first();
    if(await guide.isVisible()){await guide.click();await sleep(500)}else break;
  }
  await frame.getByRole('button',{name:'新建会话',exact:true}).first().click();
  await sleep(500);
  const field=frame.locator('[contenteditable=true]:visible, textarea:visible').first();
  if(await frame.getByRole('button',{name:'请选择模型'}).count()){
    await frame.getByRole('button',{name:'请选择模型'}).first().click();
    await sleep(300);
    const model=frame.getByText(/deepseek.v4.pro/i).first();
    console.log('model option',await model.count());
    await model.click();
  }
  await field.click();await field.fill('双端同步验收');await field.press('Enter');
  step='model-response';
  await until(()=>existsSync(file('roster.json')),15000);
  const tools=JSON.parse(readFileSync(file('roster.json')));
  assert.deepEqual(tools,roster.tools);console.log('tools',tools);
  await frame.getByText('双端同步验收通过',{exact:true}).first().waitFor();
  await until(()=>existsSync(file('market-reply.json')));
  assert.deepEqual(JSON.parse(readFileSync(file('market-reply.json'))),{price:true,source:true,units:true,zoned:true});
  stage('session-observer');
  await until(async()=>(await native('find')).found,12000);
  assert.equal((await control('status')).loads,2);
  console.log('Mac found new session without reload');
  stage('chat link mac');
  await control('show');
  await until(async()=>(await native('inspect')).shell[4]==='visible');
  const target='https://1.1.1.1/portal-link-test';
  await control('link');
  try{
    await until(()=>existsSync(file('public-link')));
    assert.equal(readFileSync(file('public-link'),'utf8'),target);
    console.log('Mac external link intercepted');
    for(const [cmd,expected] of [['link-denied','blocked'],['link-failure','failed']]){
      await sleep(200);
      await control(cmd);
      await until(async()=> (await native('link-notice'))[expected]===true,3500);
      console.log('link notice visible',expected);
    }
  }catch(err){console.log('FAILED chat link mac',err.name);process.exitCode=1;}
  stage('chat link web');
  let destination='';
  await page.context().route(target,route=>{destination=route.request().url();return route.abort()});
  await frame.evaluate(href=>{
    const a=document.createElement('a');a.href=href;a.target='_blank';a.id='public-link-probe';
    a.textContent='合成链接';a.style='position:fixed;left:25px;top:20px;z-index:2147483647';
    document.body.append(a);
  },target);
  const popup=page.waitForEvent('popup');
  await frame.locator('#public-link-probe').click();const tab=await popup;
  await until(()=>destination===target);await tab.close();
  await frame.locator('#public-link-probe').evaluate(e=>e.remove());
  console.log('web external link intercepted');
  stage('Mac quote');
  await control('macquote');await until(()=>existsSync(file('desktop-reply.json')),16000);
  assert.deepEqual(JSON.parse(readFileSync(file('desktop-reply.json'))),{price:true,source:true,units:true,zoned:true});
  const brokers=readFileSync(file('public-instance'),'utf8').trim().split('\n');
  assert.equal(new Set(brokers).size,1);
  console.log('Mac ETH / web BTC returned by one public process');
}
async function exercise(frame){
  const stale=await control('issue');issued.push(stale);
  const time=Date.now();
  await security(frame);
  await chat(frame);
  await until(async()=>await page.locator('.ma-switch button').count()===2&&(await native('inspect')).shell[2].includes('待确认'),15000);
  await snapshot('agent','Agent');
  const [macAudit,webAudit]=['mac','web'].map(end=>JSON.parse(readFileSync(file('audit-'+end+'.json'))));
  for(const audit of [macAudit,webAudit])assert.ok(audit.declared&&audit.clean&&audit.framework);
  assert.equal(macAudit.tools,webAudit.tools);
  console.log('fingerprints',JSON.stringify({desktop:macAudit,web:webAudit}));
  assert.equal(macAudit.system,webAudit.system);
  console.log('contract match',macAudit.chars,'chars; same framework system',macAudit.system===webAudit.system);
  for(const end of ['mac','web'])assert.deepEqual(JSON.parse(readFileSync(file('ths-'+end+'.json'))),{source:true,price:true,pct:true});
  await page.locator('.ma-cards .tc-primary').click();
  await until(async()=>await page.locator('.ma-cards').innerText().then(t=>t.includes('运行中'))&&(await native('inspect')).shell[2].includes('运行中'),15000);
  console.log('two synthetic drafts, browser confirmation, native sync passed');
  stage('sidebar-search');
  const search=frame.locator('button[aria-label="搜索会话"]:visible').first();
  if(!await search.count())await frame.locator('[data-sidebar-toggle]:visible').first().click();
  await search.click({timeout:6000});
  const input=frame.locator('input[placeholder="搜索会话"]:visible').first();
  await input.fill('双端同步验收通过',{timeout:6000});
  const hits=frame.locator('[role="tree"][aria-label="搜索结果"]:visible');
  await until(async()=>await hits.count()===1&&(await hits.innerText()).includes('双端同步验收通过'),14000);
  await input.fill('nevermatchsynthetic0427');
  await until(async()=>await hits.count()===0||!(await hits.innerText()).includes('双端同步验收通过'),9000);
  await frame.locator('button[aria-label="清除搜索"]:visible').first().click({timeout:5000});
  console.log('sidebar search content and miss passed');
  await save();await snapshot('exchanges','交易所');await snapshot('assets','资产');await snapshot('settings','设置');
  stage('replace');
  await page.locator('.tc-rail [aria-label="交易所"]').click();
  await page.getByText('管理',{exact:true}).click();
  await page.getByText('更换 Key',{exact:true}).click();
  await until(async()=>(await native('inspect')).shell[3].includes('更换 Key'));
  assert.equal(await page.locator('.tc-dialog').count(),0);
  await control('cancelReplace');
  await until(async()=>!(await native('inspect')).shell[3]);
  await control('exchanges');await sleep(300);
  stage('manual');
  const n=counts().length;
  for(let i=1;i<=2;i++){
    await page.getByRole('button',{name:'刷新',exact:true}).click();await until(()=>counts().length>=n+i,3000);
  }
  stage('disconnect');
  await page.locator('.tc-manage .tc-danger').click();
  const start=Date.now();await page.locator('.tc-dialog .tc-danger').click();
  await until(async()=>(await native('inspect')).shell[2].includes('连接你的第一个交易所'),5000);
  const elapsed=Date.now()-start;console.log('disconnect sync ms',elapsed);assert.ok(elapsed<=5000);
  stage('expired');
  await sleep(Math.max(0,time+61000-Date.now()));
  await reject('expired',401,'/api/login',{code:stale});
  assert.ok(!cookies&&!leak);
  console.log('no portal credentials to Harness, no Set-Cookie');
  stage('hide');
  await control('close');await until(async()=>!(await control('status')).visible);
  assert.equal(await ask('/api/bootstrap',null,{Authorization:'Bearer '+token}),200);
  await page.getByRole('button',{name:'刷新',exact:true}).click();
  await control('show');await until(async()=>(await control('status')).visible);
}
try{
  await check();assert.ok(!cookies&&!leak);stage('quit');await control('quit');quit=true;
  if(page){
    await page.getByText('服务已停止，请打开客户端').waitFor({timeout:14000});
    assert.equal(await page.locator('.tc-shell:not(#notice), iframe').count(),0);
    assert.equal(await page.evaluate(()=>localStorage.getItem('moneyagent-session')),null);
    if(mode==='all')await page.screenshot({path:join(root,'snap-stopped.png')});
  }
  stage('complete');
}catch(err){
  console.log('FAILED',step,err.name,err.code??'',err.stack?.match(/portal-flow\.mjs:\d+/)?.[0]??'');
  process.exitCode=1;
}finally{
  if(!quit)await control('quit').catch(()=>{});
  await browser?.close();pipe.destroy();
}
