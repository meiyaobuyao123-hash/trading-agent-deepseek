import {invoke} from '@tauri-apps/api/core';
type Status={state:string;recoverable?:boolean;deadline:number|null;notice?:string;online:boolean;offlineUntil:number;versions?:string[]};
const message:Record<string,string>={
 ACTIVE:'授权正常',STORAGE_UNAVAILABLE:'暂时无法读取本机授权',DAMAGED:'安装包校验失败',UNACTIVATED:'激活 MoneyAgent',OTHER_MAC:'授权码已绑定其他设备',
 CLOCK:'请检查系统时间并立即核对。',STALE:'离线已满 30 天，请联网核对。',UNSAFE:'请先更新软件，暂不能新建策略。',
 EXPIRED:'授权已到期，请续费。',EXPIRED_WINDDOWN:'授权已到期，只能减仓。',WINDDOWN:'授权已停用，只能减仓。',ENDED:'授权已停用，请核对购买记录。'
};
const gateLabel=(s:Status)=>message[s.state]??'未能核对授权';
const gateDate=(v:number|null)=>v?new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+' 北京时间':'永久';
function confirmPaperClose(summary:string){
 return new Promise<boolean>(resolve=>{
  const d=document.createElement('dialog')
  d.className='c7 cf dg decision33'
  const title=document.createElement('h2')
  title.textContent='确认模拟平仓？'
  const p=document.createElement('p')
  p.textContent=summary
  const content=document.createElement('section')
  content.style.padding='22px 22px 0'
  content.append(title,p)
  const buttons=document.createElement('div')
  buttons.className='cff';buttons.style.justifyContent='flex-end'
  for(const [label,css] of [['取消','g'],['确认平仓','d']]){
   const b=document.createElement('button')
   b.className='b7 '+css;b.textContent=label;b.onclick=()=>d.close(css)
   buttons.append(b)
  }
  d.append(content,buttons)
  d.onclose=()=>{d.remove();resolve(d.returnValue==='d')}
  document.body.append(d);d.showModal()
 })
}
export function showLicenseGate(){
 const pane=document.querySelector<HTMLElement>('#license-gate')!;
 const get=<T extends HTMLElement=HTMLElement>(q:string)=>pane.querySelector<T>(q)!;
 const input=get<HTMLInputElement>('#code'),go=get<HTMLButtonElement>('[data-act=go]');
 const label=get('[data-field=msg]'), cells=pane.querySelectorAll<HTMLElement>('.g4 i');
 const open=(op:string)=>invoke<Status>('authorization',{op});
 const control=(input:any)=>invoke<any>('trading',{request:{portal:'strategy',input}});
 const recovery=document.createElement('section')
 recovery.className='recovery34';get('.al .sub').after(recovery)
 const reasons:Record<string,[string,string,string]>={
  DAMAGED:['安装包可能损坏，请保留数据并从官网下载。','去官网下载','download'],
  EXPIRED:['有效期已结束，续费后可以继续使用。','续费','renew'],
  OTHER_MAC:['授权码只能用于首次激活的 Mac，不能更换。请在原设备使用，或为这台 Mac 另购授权码。','购买授权码','purchase'],
  ENDED:['请核对购买记录和设备状态。','查看账户','licenses'],
  WINDDOWN:['请先处理持仓，再核对绑定。','查看账户','licenses'],
  EXPIRED_WINDDOWN:['请先处理持仓或续费。','续费','renew'],
  STORAGE_UNAVAILABLE:['解锁本机钥匙串后再核对，不会重置原授权。','核对授权','check']
 }
 let entering=false
 function turn(visible:boolean){
  for(const q of ['.cw','[data-view=not]'])get(q).style.display=visible?(q==='.cw'?'':'contents'):'none'
  recovery.hidden=visible
 }
 let checking=false,last='',wasLocked=true,storageLocked=false;
 function showKey(){
  let raw=input.value.toUpperCase().replace(/[\s-]/g,'');
  if(raw.startsWith('MA')&&(raw.length>16||input.value.toUpperCase().includes('MA-')))raw=raw.slice(2);
  raw=raw.replace(/O/g,'0').replace(/[IL]/g,'1');
  cells.forEach((cell,i)=>{cell.textContent=raw[i]||'';cell.classList.toggle('cur',i===raw.length)});
  get('[data-field=shown]').textContent='MA-****-****-****-'+(raw.slice(12,16)||'****');
  pane.querySelectorAll('div.lt i').forEach((mark,i)=>{mark.className=i===raw.length*2?'n':i<raw.length*2?'b':''});
  go.disabled=storageLocked||checking||!/^[0-9A-HJKMNP-TV-Z]{16}$/.test(raw);
 }
 input.oninput=showKey;input.onkeydown=e=>{if(e.key==='Enter'&&!go.disabled)go.click()};
 const run=async(op:string)=>{
  if(checking)return;
  checking=true;showKey();label.textContent='正在核对…';
  try{
   const s=op==='activate'?await invoke<Status>('authorization',{op,code:input.value}):await open(op);
   if(op==='activate'){viaLink=false;pane.querySelector('#leave-link')?.remove()}
   label.textContent=s.notice??(s.online?'核对成功':'请检查体验环境是否启动。');input.value='';last='';await render(s);
  }catch(e){label.textContent=String(e)}
  finally{checking=false;showKey()}
 };
 go.onclick=()=>void run('activate');get('[data-check]').onclick=()=>void run('check');
 pane.querySelectorAll<HTMLAnchorElement>('[data-local]').forEach(a=>a.onclick=e=>{e.preventDefault();void open(a.dataset.local!).catch(err=>label.textContent=String(err))});
 get('[data-field=note]').textContent='激活后，授权码将绑定此设备，且不可更换。';
 const actions=get('#protect');
 async function positions(){
  try{
   const data=await control({op:'events'});actions.replaceChildren();
   for(const x of data.items??[]){
    if(!x.paper||!Number(x.paper.qty))continue;
    const b=document.createElement('button');b.textContent='模拟平仓 · '+x.fields.symbol+' '+x.paper.qty;
    b.onclick=async()=>{if(await confirmPaperClose(x.fields.symbol+' · '+x.paper.qty))try{const latest=await control({op:'events'});const current=latest.items.find((v:any)=>v.id===x.id);if(!current||current.paper?.qty!==x.paper.qty){await positions();throw Error()}await control({op:'flatten',id:x.id,rev:current.rev});b.disabled=true;b.textContent='正在平仓'}catch{label.textContent='请核对最新状态。'}};
    actions.append(b);
   }
  }catch{label.textContent='暂时无法核对策略，请保留数据并检查服务。'}
 }
 async function render(s:Status){
  if(viaLink)return;
  let locked=!['ACTIVE','UNSAFE','STALE','CLOCK'].includes(s.state);
  let platform=false,paper=false;
  if(['EXPIRED','ENDED','WINDDOWN','EXPIRED_WINDDOWN'].includes(s.state)){
   const [a,b]=await Promise.allSettled([
    invoke<any>('trading',{request:{portal:'desktopTrade',input:{op:'history',params:{}}}}),
    control({op:'events'})
   ]);
   // On a service interruption keep protection accessible. No permission to start new work.
   platform=a.status==='rejected'||a.value.strategies.some((v:any)=>v.state!=='已结束');
   paper=b.status==='rejected'||b.value.items.some((v:any)=>Number(v.paper?.qty)||v.pending||v.paper?.pending);
   locked=!(platform||paper);
  }
  const state=platform||paper?(platform?'platform':'paper'):'';
  const root=document.documentElement;
  if((root.dataset.winddown||'')!==state){
   root.dataset.winddown=state;
   window.dispatchEvent(new Event('ma:winddown'));
  }
  pane.hidden=!locked;document.getElementById('trading-shell')!.inert=locked;
  if(wasLocked&&!locked)window.dispatchEvent(new Event('resize'));
  wasLocked=locked;
  if(!locked)return;
  const title=pane.querySelector('h1,h2');if(title)title.textContent=gateLabel(s);
  get('[data-field=tag]').textContent=s.state==='UNACTIVATED'?'待激活':'待核对';
  get('[data-field=until]').textContent=s.deadline?gateDate(s.deadline):'自激活起计时';
  storageLocked=s.state==='STORAGE_UNAVAILABLE'||s.recoverable===true;
  input.disabled=storageLocked;
  showKey();
  get('[data-check]').hidden=s.state==='UNACTIVATED'&&!storageLocked;
  get('[data-field=note]').textContent=s.state==='STORAGE_UNAVAILABLE'
    ? '请解锁系统钥匙串后点立即核对。原授权不会被重置。'
    : s.recoverable?'本机已有设备绑定。请先启动本机体验服务，点立即核对，无需重新输入授权码。'
    : '首次激活前，请打开桌面「MoneyAgent体验」中的「启动体验环境」。激活后授权码将绑定此设备。';
  // Narrow windows hide the right-hand summary. Show recovery steps beside the input too.
  get('.al .sub').textContent=storageLocked?get('[data-field=note]').textContent:'输入购买后获得的授权码，支持直接粘贴';
  if(s.state.includes('WINDDOWN'))await positions();else actions.replaceChildren();
  if(s.state!==last)entering=false
  const reason=reasons[s.state]
  turn(!reason||entering)
  if(reason&&!entering){
   get('.al .sub').textContent=reason[0];get('[data-field=note]').textContent=reason[0]
   const action=document.createElement('button')
   action.textContent=reason[1];action.className='bt'
   action.onclick=()=>void (reason[2]==='check'?run('check'):open(reason[2])).catch(()=>label.textContent='未能打开，请检查服务')
   recovery.replaceChildren(action)
   if(!storageLocked&&s.state!=='DAMAGED'){
    const alt=document.createElement('button');alt.textContent='输入其他授权码'
    alt.onclick=()=>{entering=true;turn(true);input.focus()};recovery.append(alt)
   }
   pane.querySelectorAll('div.lt i').forEach((m,i)=>{m.className=i<Math.max(1,Object.keys(reasons).indexOf(s.state)*4)?'b':''})
  }
  last=s.state;
 }
 showKey();
 let viaLink=false;
 const acceptLink=async()=>{
   const v=await invoke<string|null>('authorization',{op:'pendingActivation'}).catch(()=>null)
   if(!v||storageLocked)return
   viaLink=true;entering=true;turn(true);pane.hidden=false;input.value=v;showKey()
   document.getElementById('trading-shell')!.inert=true;
   const cancel=document.createElement('button')
   cancel.className='b7 g';cancel.textContent='返回';cancel.id='leave-link'
   cancel.onclick=()=>{viaLink=false;entering=false;input.value='';cancel.remove();void sync()}
   pane.querySelector('#leave-link')?.remove();go.after(cancel)
   label.textContent='请核对授权码，点击激活后才会提交。'
 }
 window.addEventListener('ma:activation',()=>void acceptLink());
 const sync=async()=>{if(!checking)try{await render(await open('status'))}catch{pane.hidden=false;label.textContent='授权服务未启动。'}};
 window.addEventListener('license-change',sync);
 window.addEventListener('ma:renew',()=>void open('renew').catch(()=>label.textContent='未能打开续费页面'));
 window.addEventListener('ma:verify',()=>void run('check'));
 window.addEventListener('focus',()=>{if(last.includes('WINDDOWN')||last==='EXPIRED')void run('check')});
 void sync().then(acceptLink);setInterval(sync,15000);
}
