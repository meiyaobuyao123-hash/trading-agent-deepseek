((action)=>{
 const venue=/*QA_VENUE*/"binance"
 const name=venue==='binance'?'币安':venue==='hyperliquid'?'Hyperliquid':'OKX'
 const selected='#pref-交易 main[data-trade-platform="'+venue+'"]'
 const spot=/*QA_SPOT*/false
 const funds=/*QA_FUNDS*/false
 const local=spot&&venue==='hyperliquid'
 const all=(q)=>Array.from(document.querySelectorAll(q)).filter(e=>e.getClientRects().length)
 const get=(s,scope='')=>all(scope+' button').find(x=>!x.disabled&&[x.textContent.trim(),x.getAttribute('aria-label')].includes(s))
 const click=(s,scope)=>{const el=get(s,scope);if(el){el.click();return true}return false}
 if(action>=20&&action<30){
   const report=n=>{document.title="qa-step-"+n}
   if(window.gateChat===action){report(all('[contenteditable=true], textarea').some(e=>(e.value??e.textContent).includes('模拟验收'))?51:52);return}
   report(40)
   if(['继续','我知道了','开始使用','稍后配置','Continue','Configure later'].some(s=>click(s))){report(41);return}
   if(window.gateStarted!==action&&click('新建会话')){window.gateStarted=action;report(42);return}
   const opt=all('button[role=menuitemradio]').find(x=>/deepseek.v4.pro/i.test(x.title+' '+x.textContent))
   if(opt){opt.click();report(43);return}
   if(get('请选择模型')){
    const pointer=target=>{
      const b=target.getBoundingClientRect()
      const pos={bubbles:true,cancelable:true,button:0,clientX:b.x+b.width/2,clientY:b.y+b.height/2,view:window}
      for(const type of ['pointerdown','mousedown','pointerup','mouseup','click'])target.dispatchEvent(type.startsWith('pointer')?new PointerEvent(type,{...pos,pointerType:'mouse'}):new MouseEvent(type,pos))
    }
    if(!window.openedModel){pointer(get('请选择模型'));window.openedModel=true;report(44);return}
    const item=all('button').find(x=>/deepseek.v4.pro/i.test(x.title))
    if(item){pointer(item);report(45);return}
    report(all('[role=option],[role=menuitem]').length?60:document.body.innerText.match(/deepseek.v4.pro/i)?61:document.body.innerText.includes('添加模型')?62:46);return
   }
   const e=all('[contenteditable=true], textarea')[0];if(!e){report(47);return}
   const programs={
    23:'定投每次 35，每隔 2 小时一次，共 4 次',
    24:'做多网格，本金 300，范围 2400 到 2600，10 格，下方止损 2300',
    25:'做多补仓，首笔 35，每跌 1% 补仓 35，最多加 2 次，止盈 5%，止损 2300',
    26:'分批做多，5 分钟分批，总金额 200，止损 2300',
    27:'已经持仓，按 2% 回撤移动止损',
    28:'条件开多，ETH 价格高于 2400，金额 40，最多 3 次，止损 2300'
   }
   const text=funds?'模拟验收'+action+(action===20?' 申购 000001 共15元':' 赎回 000001 共15份'):programs[action]?'模拟验收'+action+' '+name+' ETH 永续，1 倍，'+programs[action]+(venue==='hyperliquid'?' USDC':' USDT'):'模拟验收'+action+' '+name+(spot?' ETH 现货，用 35 USDT 买入，':' ETH 永续，用 35 USDT 本金，1 倍杠杆做多，').replace('USDT',venue==='hyperliquid'?'USDC':'USDT')+(action===20?'挂限价 2450':'现在市价买入，止盈 2600')+'，止损 2400。'
   e.focus()
   if(e.nodeName==='TEXTAREA'){Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,text);e.dispatchEvent(new Event('input',{bubbles:true}))}
   else{document.execCommand('selectAll',false);document.execCommand('insertText',false,text)}
   window.gateChat=action
   setTimeout(()=>{const send=get('发送')||get('发送消息')||all('button[type=submit]')[0]
    if(send)send.click();else e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true,cancelable:true}))},250)
   return
 }
 if(window.gateDone===action)return
 const go=p=>{
    if(!all('.tc-rail button').length)return false
    const title={settings:'设置',agent:'Agent',strategies:'策略',events:'记录'}[p]
    const nav=all('.tc-rail button').find(x=>x.getAttribute('aria-label')===title)
    if(nav&&nav.getAttribute('aria-current')==='page')return true
    if(nav)nav.click()
    else window.dispatchEvent(new CustomEvent('trading:navigate',{detail:p}))
    return !nav
 }
 const cards=all('#platform-orders details')
 const msg=all('.trade15-card').map(c=>c.textContent).join('')
 const t=document.querySelector('#platform-orders')?.textContent||''
 const active=cards.find(c=>c.textContent.includes('运行中'))
 const has=(s)=>t.includes(s)
 const native=(s,prompt)=>{
  if(!get(s,'#platform-orders'))return false
  // Synchronous responses only to the synthetic QA shell's confirmation dialog.
  const a=window.confirm,b=window.prompt
  try{window.confirm=()=>true;window.prompt=()=>prompt
      return click(s,'#platform-orders')}
  finally{window.confirm=a;window.prompt=b}
 }
 const run=()=>{
  if(funds&&action>=11&&action<=14){
   const card=all('aside[aria-label="基金确认卡"]')[0]
   if(action===14)return !card
   if(!card)return false
   if(action===13)return click('放弃草稿','aside[aria-label="基金确认卡"]')
   const buy=action===11
   const confirm=Array.from(card.querySelectorAll('button')).find(b=>b.textContent===(buy?'同意协议并申购':'确认赎回'))
   return confirm?.disabled && card.querySelector('h3')?.textContent===(buy?'申购 000001':'赎回 000001')
    &&card.querySelector('dd')?.textContent===(buy?'15 人民币元':'15 份')
    &&card.textContent.includes('完成代码复查后开放')&&card.textContent.includes('未提交')
  }
  switch(action){
   case 1:return go('settings')
   case 2:return click('开通',selected)
   case 3:return all('dialog button').some(b=>b.disabled&&b.textContent.includes('复查后开放'))&&click('平台模拟','dialog')
   case 4:return click('打开系统安全窗口')
   case 5:return click('检查权限和账户模式')
   case 6:return click('保存限额')
   case 7:return click('试挂最小限价单并撤销')
   case 8:return msg.includes('平台模拟')&&click('确认下单')
   case 9:return !!get('管理',selected)
   case 10:return go('agent')
   case 11:return click('核对平台模拟单')
   case 12:return (!spot||msg.includes(local?'本机监控':'现货最新成交价触发'))&&msg.includes('平台模拟')&&msg.includes('止损')&&msg.includes('极端')&&click('确认在'+name+'模拟下单')
   case 13:return go('strategies')
   case 14:return active&&has('等待成交')&&native('撤单')
   case 30:return local&&active&&active.textContent.includes('止损 2420')&&has('本机监控')
   case 15:return active&&(!local||active.textContent.includes('本机监控'))&&has('手续费')&&has('已成交')&&has('止损')
   case 16:return native('改止损','2420')
   case 17:return go('events')
   case 18:return has('订单记录')&&has('手续费')&&has('已结束')&&has('2419.9')&&(!spot||has('未卖出的零头'))
   case 19:return native('停止并平仓')
   case 31:return native('暂停全部')
   case 32:return native('允许新开仓')
   case 33:return has('已撤销')&&has('已结束')
   case 34:return !active&&cards.length>=3&&has('已结束')
   case 35:return click('管理',selected)
   case 36:{const a=window.confirm;window.confirm=()=>true;try{return click('停用平台模拟')}finally{window.confirm=a}}
   case 38:return active&&active.textContent.includes('已处理')&&native('暂停策略')
   case 39:return has('已暂停')&&native('继续策略')
   case 40:return active&&native('停止')
   case 41:return has('已停止')&&native('停止并平仓')
   case 42:return !active&&!has('已停止')&&!has('已暂停')&&has('已结束')
   case 43:return msg.includes('平台模拟')&&msg.includes('止损')&&msg.includes('本机跟踪')&&click('确认在'+name+'模拟下单')
   case 44:return active&&active.textContent.includes('移动止损')&&active.textContent.includes('止损 2450')
   case 47:return all('.ma-watch .entry15[aria-pressed=true]').some(x=>x.textContent.includes('ETH'))&&!!document.querySelector('.v73-bell[aria-label="通知，未读 1"]')
   case 37:return !!get('开通',selected)&&!all('dialog').length
  }
 }
 const diagnose=code=>window.__TAURI_INTERNALS__.invoke('trading',{request:{portal:'gateStatus',step:code}})
 if(action===2){
   const pref=document.getElementById('pref-交易')
   if(!pref)go('settings')
   if(pref&&!pref.getClientRects().length)click('交易','.tc-preferences aside')
   diagnose(!pref?1:!pref.getClientRects().length?2:pref.querySelector('[role=alert]')?3:pref.querySelectorAll('main button').length?4:5)
 }else if([11,12].includes(action)){
   diagnose(!all('.trade15-card').length?6:msg.includes('止损')?7:8)
 }else if(action>2)diagnose(all('.trade15 [role=alert]').length?9:10)
 if(run()){
  window.gateDone=action
  window.__TAURI_INTERNALS__.invoke('trading',{request:{portal:'gateProgress',step:action}})
 }
})
