((action)=>{
 const visible=q=>Array.from(document.querySelectorAll(q)).filter(b=>b.getClientRects().length)
 const d=visible('dialog[open]')[0],text=d?.textContent||''
 const click=(name,scope=d||document)=>{const el=Array.from(scope.querySelectorAll('button')).find(b=>b.getClientRects().length&&!b.disabled&&[b.textContent.trim(),b.getAttribute('aria-label')].includes(name));if(!el)return false;el.click();return true}
 const input=(name,v)=>{
  const el=Array.from(d?.querySelectorAll('label')||[]).find(x=>x.textContent.startsWith(name))?.querySelector('input')
  if(!el)return false
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v)
  el.dispatchEvent(new Event('input',{bubbles:true}))
  return true
 }
 const gate=(name,n)=>window.__TAURI_INTERNALS__.invoke('trading',{request:{portal:name,step:n}})
 const enter=venue=>{
  const row=document.querySelector('[data-trade-platform="'+venue+'"]')
  if(!row){const s=visible('.tc-rail button').find(b=>b.getAttribute('aria-label')==='设置');if(s)s.click();return false}
  return click('开通',row)||click('管理',row)
 }
 if(document.documentElement.dataset.gateDone===String(action))return
 function run(){
  switch(action){
   case 1:return enter('futu')
   case 2:return input('本机端口','__PORT__')
   case 3:return click('重新检查')
   case 4:return click('模拟 · US · 尾号 123')
   case 5:return click('查看试单')
   case 6:return click('确认试挂并撤单')
   case 7:return input('限价','100')&&input('止损','95')
   case 8:return click('核对买入单')
   case 9:return text.includes('止损 95')&&click('确认下单')
   case 10:return text.includes('已成交')&&click('关闭')
   case 11:return !!getComputedStyle(d||document.documentElement)&&text.includes('平台模拟 · 本机止损')
   case 12:return click('停用')
   case 13:return click('确认停用')
   case 14:return text.includes('重新检查')&&click('关闭')
   case 15:return enter('fund')
   case 16:return click('核对权限并开通')
   case 17:return text.includes('已开通')&&click('关闭')
   case 18:return text.includes('已确认')&&text.includes('确认份额')&&click('关闭')
   case 19:return text.includes('已撤销')&&click('关闭')
   case 35:{
    const nav=visible('.tc-rail button').find(b=>b.getAttribute('aria-label')==='Agent')
    if(nav?.getAttribute('aria-current')==='page')return true
    nav?.click();return false
   }
   case 36:return click('核对基金交易')
   case 37:return click('核对 000001 的申购资料')
   case 38:return d?.querySelectorAll('a').length===4&&text.includes('预计确认日')&&click('同意协议并申购')
   case 39:return click('核对 000001 的赎回资料')
   case 40:return text.includes('预计到账日')&&click('确认赎回')
   case 41:return !!visible('aside[aria-label="基金确认卡"]')[0]&&click('放弃草稿',visible('aside[aria-label="基金确认卡"]')[0])
   case 42:return !visible('aside[aria-label="基金确认卡"]').length
   case 30:return text.includes('平台模拟 · 本机止损')&&click('关闭')
   case 43:return click('查看最近核对')
   case 31:return text.includes('已受理')&&click('关闭')
   case 32:return text.includes('已受理')&&click('撤销委托')
   case 33:return click('确认撤销委托')
   case 34:return text.includes('结果不明')&&click('关闭')
  }
  return false
 }
 if(run()){
  document.documentElement.dataset.gateDone=String(action);gate('gateProgress',action)
 }else gate('gateStatus',!d?1:d.querySelector('[role=alert]')?2:text.includes('试挂')?3:text.includes('连接')?4:text.includes('开通')?5:6)
})
