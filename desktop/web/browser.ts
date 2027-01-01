import {mount,navigateAgent} from '../frontend/shared';
const storage='moneyagent-session';
const portalLoginCode=location.hash.slice(1);
history.replaceState(null,'','/');
const portalNotice=document.getElementById('notice')!;
const retry=portalNotice.querySelector('button')!;
retry.onclick=()=>location.reload();
let unmount:(()=>void)|undefined;
let stopped=false;
function endBrowserSession(offline:boolean){
  if(stopped)return;
  stopped=true;
  unmount?.();
  localStorage.removeItem(storage);
  portalNotice.querySelector('h2')!.textContent=offline?'服务已停止，请打开客户端':'请从客户端打开网页版';
  portalNotice.querySelector('p')!.textContent=offline?'重新打开客户端后，请从菜单再次打开网页版。':'在客户端菜单里点“在浏览器中打开”。客户端重启后，需要再点一次。';
  retry.hidden=!offline;portalNotice.hidden=false;
}
async function requestPortal(route:string, data?:unknown){
  if(stopped)throw Error('服务已停止');
  const headers=new Headers();
  if(route!=='login')headers.set('Authorization','Bearer '+(localStorage.getItem(storage)??''));
  if(data)headers.set('Content-Type','application/json');
  const r=await fetch('/api/'+route,{method:data?'POST':'GET',headers,
    credentials:'omit',cache:'no-store',redirect:'error',body:data?JSON.stringify(data):undefined});
  if(r.status===401){endBrowserSession(false);throw Error('请从客户端重新打开');}
  if(!r.ok)throw Error('请求被拒绝');
  return r;
}
async function rpc(route:string,data:unknown){
  const response=await (await requestPortal(route,data)).json();
  if(response.error)throw Error(response.error);
  return response.result;
}
async function watch(){
  let retries=0;
  while(!stopped){
   try{
    const stream=(await requestPortal('events')).body!.pipeThrough(new TextDecoderStream()).getReader();
    let pending='';
    for(;;){
      const {done,value}=await stream.read();if(done)break;
      const lines=(pending+value).split('\n');pending=lines.pop()!;
      for(const line of lines){
        if(line==='alive')retries=0;
        if(line==='update')window.dispatchEvent(new Event('trading:updated'));
        if(line==='foreground'||line==='background')window.dispatchEvent(new CustomEvent('trading:tick',{detail:line}));
      }
    }
   }catch{ /* requestPortal() handles 401 synchronously */ }
   if(stopped)return;
   if(retries++>=5)return endBrowserSession(true);
   await new Promise(resolve=>setTimeout(resolve,1000));
  }
}
async function boot(){
  if(portalLoginCode){
    localStorage.removeItem(storage);
    const {token}=await (await requestPortal('login',{code:portalLoginCode})).json();
    localStorage.setItem(storage,token);
  }
  if(!localStorage.getItem(storage))return endBrowserSession(false);
  const {agent}=await (await requestPortal('bootstrap')).json();
  const frame=document.createElement('iframe');
  frame.title='Agent';frame.referrerPolicy='no-referrer';
  frame.setAttribute('sandbox','allow-same-origin allow-scripts allow-forms allow-downloads allow-popups allow-popups-to-escape-sandbox');
  frame.allow='clipboard-write';
  frame.src=agent;
  unmount=mount(req=>rpc('trading',req),{
    status:async()=>'ready',
    open:async()=>{await rpc('action',{name:'openBrowser'})},
    sources:input=>rpc('action',{name:'sources',input}),
    strategy:input=>rpc('action',{name:'strategy',input}),
    ths:name=>rpc('action',{name}),
    handoff:async entry=>{await rpc('action',{name:entry.replace?'replace':'connect',entry})}
  },{authorization:async op=>{if(op!=='status')throw Error('请在客户端核对');return (await (await requestPortal('bootstrap')).json()).license},agentPane:frame,openAgentSettings:navigateAgent,openGuide:url=>window.open(url,'_blank','noopener,noreferrer')});
  await watch();
}
void boot().catch(()=>endBrowserSession(true));
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
