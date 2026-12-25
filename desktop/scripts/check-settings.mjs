// Chrome drives the original local Harness page through a private debugging pipe.
// No JavaScript injected in the page, persistent profile, external site or API key.
import {brandProbe} from './brand-web.mjs';
import {spawn} from 'node:child_process';
import {readFileSync,realpathSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {setTimeout as sleep} from 'node:timers/promises';
import {once} from 'node:events';
const [file,root]=process.argv.slice(2);
const prefix=/\.deepseek\.test\/run-[a-f0-9]{32}$/;
if(!prefix.test(root)||root!==realpathSync(root)||process.cwd()!==root||file!==realpathSync(file)||
   !/\.deepseek\.test\/run-[a-f0-9]{32}\/runtime\/launch-\d+-\d+\.json$/.test(file))process.exit(65);
const {launchUrl,port}=JSON.parse(readFileSync(file,'utf8'));
const origin='http://127.0.0.1:'+port;
if(new URL(launchUrl).origin!==origin||[0,3080,3090].includes(port))process.exit(65);
const response=await fetch(launchUrl,{redirect:'manual'});
if(![302,303].includes(response.status))process.exit(65);
const cookie=response.headers.get('set-cookie').split(';')[0];
const dir=join(root,'browser');
mkdirSync(dir,{mode:0o700});
const proc=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
  '--headless','--no-first-run','--no-default-browser-check','--user-data-dir='+dir,
  '--use-mock-keychain','--no-proxy-server','--disable-background-networking','--disable-sync',
  '--disable-component-update','--disable-default-apps','--remote-debugging-pipe',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--lang=en-US','about:blank'
],{stdio:['ignore','ignore','ignore','pipe','pipe']});
const end=once(proc,'exit');
let buf='',id=0,sessionId,step='pipe';
const pending=new Map();
const mode=process.argv[4];
const brand=['--baseline','--brand'].includes(mode)?brandProbe({send,query,clickLabel,labels:()=>labels(),root,origin,mode}):null;
proc.stdio[4].setEncoding('utf8').on('data',data=>{
  const msgs=(buf+data).split('\0');buf=msgs.pop();
  for(const part of msgs){
    const m=JSON.parse(part);
    if(m.sessionId===sessionId && m.method)brand?.event(m);
    const cb=pending.get(m.id);
    if(cb){pending.delete(m.id);clearTimeout(cb.timer);m.error?cb.reject(Error(cb.method)):cb.resolve(m.result);}
  }
});
proc.stdio[3].on('error',()=>{});
function send(method,params={},browser=false){
  return new Promise((resolve,reject)=>{
    const n=++id, timer=setTimeout(()=>reject(Error('timeout')),7000);
    pending.set(n,{method,resolve,reject,timer});
    proc.stdio[3].write(JSON.stringify({id:n,method,params,sessionId:browser?undefined:sessionId})+'\0');
  });
}
async function query(selector){
  const {root}=await send('DOM.getDocument',{depth:0});
  return (await send('DOM.querySelectorAll',{nodeId:root.nodeId,selector})).nodeIds;
}
const labels=async()=> (await send('Accessibility.getFullAXTree')).nodes.map(n=>n.name?.value||'').join('\n');
async function clickLabel(re) {
  const el=(await send('Accessibility.getFullAXTree')).nodes.find(n =>
    ['button','menuitem','link'].includes(n.role?.value) && re.test(n.name?.value??''));
  if (!el?.backendDOMNodeId) return false;
  console.log('control',/^Settings|^设置/i.test(el.name.value)?'settings':/menu|菜单|更多|more/i.test(el.name.value)?'account':'onboarding');
  await send('DOM.scrollIntoViewIfNeeded',{backendNodeId:el.backendDOMNodeId});
  const {model:{content:c}}=await send('DOM.getBoxModel',{backendNodeId:el.backendDOMNodeId});
  for(const type of ['mousePressed','mouseReleased'])
    await send('Input.dispatchMouseEvent',{type,x:(c[0]+c[4])/2,y:(c[1]+c[5])/2,button:'left',clickCount:1});
  await sleep(700);
  return true;
}
async function verifyUI(){
  const {browserContextId}=await send('Target.createBrowserContext');
  const {targetId}=await send('Target.createTarget',{browserContextId,url:'about:blank',newWindow:true,width:1280,height:880});
  sessionId=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId;
  step='load';
  await send('Page.bringToFront');
  await send('Emulation.setFocusEmulationEnabled',{enabled:true});
  await send('Network.enable');
  await send('DOM.enable');
  await send('Accessibility.enable');
  await send('Network.setBlockedURLs',{urls:['https://*','wss://*']});
  await brand?.start();
  if(!(await send('Network.setCookie',{url:origin,name:cookie.split('=')[0],value:cookie.slice(cookie.indexOf('=')+1),httpOnly:true})).success)throw Error('cookie');
  await send('Page.navigate',{url:origin+'/'});
  step='welcome';
  for(let count=0;count<60;count++){
    await sleep(350);
    const nodes=await query('button[data-signed-out], [contenteditable=true], textarea');
    if(nodes.length && (await query('button')).length>=3)break;
    if(count===59)throw Error('chat');
  }
  await sleep(900);
  await brand?.welcome();
  for(let i=0;i<5;i++){
    if(await clickLabel(/^(Continue|继续|我知道了|Configure later|稍后配置)$/i))continue;
    if(!(await query('[role=dialog]')).length)break;
    await sleep(420);
  }
  if((await query('[data-action-card],[data-creation-recommendation],[data-plugin-recommendation]')).length)throw Error('cards');
  console.log('chat ready, no action cards');
  step='layout';
  await brand?.home();
  const modal='[data-shortcut-modal="settings"]';
  step='settings';
  async function key(key,code,vk,modifiers=0){
    for(const type of ['rawKeyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,modifiers,code,key,windowsVirtualKeyCode:vk});
    await sleep(480);
  }
  // The signed-out account menu puts Settings first, including a localized shortcut suffix.
  for(let attempt=0;attempt<4;attempt++){
    if((await query(modal)).length)break;
    if(attempt<2){
      if(!(await query('[role=menuitem]')).length){
        const [trigger]=await query('button[data-signed-out]');
        if(trigger){
          await send('DOM.focus',{nodeId:trigger});
          await key('Enter','Enter',13);
        }else await clickLabel(/^(Account menu|账号菜单|更多|More)/i);
      }
      const items=await query('[role=menuitem]');
      console.log('menu count',items.length);
      if(!(await clickLabel(/^(Settings|设置)/i)) && items.length){
        await send('DOM.focus',{nodeId:items[0]});
        await key('Enter','Enter',13);
      }
    }else{
      await key('Escape','Escape',27);
      await key(',','Comma',188,attempt===2?5:4);
    }
  }
  const selector=modal+' nav button';
  const pages=(await query(selector)).length;
  if(pages<2||pages>32){
    const roles=(await send('Accessibility.getFullAXTree')).nodes.filter(n=>!n.ignored);
    console.log('nav',pages,'dialogs',roles.filter(n=>n.role.value==='dialog').length,
                'controls',roles.filter(n=>n.role.value==='button').length);
    throw Error('nav');
  }
  const checks=[
    ['remote',/remote (?:access|connection|login|sign.in|devices?)|远程(?:登录|连接|访问|设备)/i],
    ['cua',/computer use|computer control|电脑操作|操作电脑|计算机操作/i],
    ['connector',/connectors?|连接器|账号连接|账户连接/i],
    ['import',/import (?:deepseek |chat|conversation)|(?:导入.*(?:对话|聊天)|聊天导入)/i],
    ['logs',/upload session log|上传会话日志/i],
    ['recommendations',/action cards?|creation recommendations?|plugin recommendations?|推荐卡片/i],
  ];
  let models=false;
  for(let i=0;i<pages;i++){
    step='section-'+i;
    const nodeId=(await query(selector))[i];
    await send('DOM.scrollIntoViewIfNeeded',{nodeId});
    const {model:{content:b}}=await send('DOM.getBoxModel',{nodeId});
    const xy={x:(b[0]+b[4])/2,y:(b[1]+b[5])/2,button:'left',clickCount:1};
    for(const type of ['mousePressed','mouseReleased'])await send('Input.dispatchMouseEvent',{type,...xy});
    await sleep(450);
    const active=await query(selector+':nth-child('+(i+1)+')[aria-current=true]');
    if(active.length!==1)throw Error('section-not-selected');
    const names=await labels();
    models ||= /models?|模型/i.test(names);
    for(const [name,re] of checks)if(re.test(names)){console.log('entry found',name);process.exitCode=65;return}
  }
  step='language';
  await brand?.finish();
  if(!models)throw Error('model-nav');
  console.log('settings passed, pages',pages);
}
try{await verifyUI()}catch(err){
  console.log('UI probe failed',step,/^[a-zA-Z0-9_.-]{1,48}$/.test(err.message)?err.message:'unknown');
  process.exitCode=1;
}finally{
  await send('Browser.close',{},true).catch(()=>{});
  const timeout=setTimeout(()=>proc.kill('SIGTERM'),4000);
  await end;clearTimeout(timeout);
}
