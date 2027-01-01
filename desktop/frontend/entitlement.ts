import {invoke} from '@tauri-apps/api/core';
type Status={state:string;recoverable?:boolean;deadline:number|null;notice?:string;online:boolean;offlineUntil:number;versions?:string[]};
const message:Record<string,string>={
 ACTIVE:'授权正常',STORAGE_UNAVAILABLE:'暂时无法读取本机授权',DAMAGED:'程序校验失败，请使用可信安装包。',UNACTIVATED:'激活 MoneyAgent',OTHER_MAC:'已绑定其他设备，请在原设备使用。',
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
  const locked=!['ACTIVE','UNSAFE','STALE','CLOCK'].includes(s.state);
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
  last=s.state;
 }
 showKey();
 const sync=async()=>{if(!checking)try{await render(await open('status'))}catch{pane.hidden=false;label.textContent='授权服务未启动。'}};
 window.addEventListener('license-change',sync);
 window.addEventListener('focus',()=>{if(last.includes('WINDDOWN')||last==='EXPIRED')void run('check')});
 void sync();setInterval(sync,15000);
}
