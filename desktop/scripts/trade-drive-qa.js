((action)=>{
 const mockLive=/*QA_LIVE*/false
 const multi=/*QA_MULTI*/false
 const venues=['binance','okx','hyperliquid']
 const done=document.querySelectorAll('#pref-交易 main .dot15.on').length
 if(multi&&action===2&&document.documentElement.dataset.gateDone!=='2')document.documentElement.dataset.target=venues[done]
 if(multi&&action===10&&document.documentElement.dataset.gateDone!=='10'){
  const i=Number(document.documentElement.dataset.openIndex||0)
  document.documentElement.dataset.target=venues[i]
 }
 const venue=multi?(action>=20&&action<=22?venues[22-action]:action===37?'binance':document.documentElement.dataset.target||'binance'):/*QA_VENUE*/"binance"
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
   if(document.documentElement.dataset.gateChat===String(action)){report(all('[contenteditable=true], textarea').some(e=>(e.value??e.textContent).includes('模拟验收'))?51:52);return}
   report(40)
   if(['继续','我知道了','开始使用','稍后配置','Continue','Configure later'].some(s=>click(s))){report(41);return}
   if(document.documentElement.dataset.gateStarted!==String(action)&&click('新建会话')){document.documentElement.dataset.gateStarted=action;report(42);return}
   const opt=all('button[role=menuitemradio]').find(x=>/deepseek.v4.pro/i.test(x.title+' '+x.textContent))
   if(opt){opt.click();report(43);return}
   if(get('请选择模型')){
    const pointer=target=>{
      const b=target.getBoundingClientRect()
      const pos={bubbles:true,cancelable:true,button:0,clientX:b.x+b.width/2,clientY:b.y+b.height/2,view:window}
      for(const type of ['pointerdown','mousedown','pointerup','mouseup','click'])target.dispatchEvent(type.startsWith('pointer')?new PointerEvent(type,{...pos,pointerType:'mouse'}):new MouseEvent(type,pos))
    }
    if(!document.documentElement.dataset.openedModel){pointer(get('请选择模型'));document.documentElement.dataset.openedModel=true;report(44);return}
    const item=all('button').find(x=>/deepseek.v4.pro/i.test(x.title))
    if(item){pointer(item);report(45);return}
    report(all('[role=option],[role=menuitem]').length?60:document.body.innerText.match(/deepseek.v4.pro/i)?61:document.body.innerText.includes('添加模型')?62:46);return
   }
   const e=all('[contenteditable=true], textarea')[0];if(!e){report(47);return}
   const programs={
    29:'中性网格，本金 300，范围 2400 到 2600，6 格，上方止损 2700，下方止损 2300',
    23:'定投每次 35，每隔 2 小时一次，共 4 次，止损 2300',
    24:'做多网格，本金 300，范围 2400 到 2600，10 格，下方止损 2300',
    25:'做多补仓，首笔 35，每跌 1% 补仓 35，最多加 2 次，止盈 5%，止损 2300',
    26:'分批做多，5 分钟分批，总金额 200，止损 2300',
    27:'已经持仓，按 2% 回撤移动止损',
    28:'条件开多，ETH 价格高于 2400，金额 40，最多 3 次，止损 2300'
   }
   const text=funds?'模拟验收'+action+(action===20?' 申购 000001 共15元':' 赎回 000001 共15份'):programs[action]?'模拟验收'+action+' '+name+(spot?' ETH 现货，':' ETH 永续，1 倍，')+programs[action]+(venue==='hyperliquid'?' USDC':' USDT'):'模拟验收'+action+' '+name+(spot?' ETH 现货，用 35 USDT 买入，':' ETH 永续，用 35 USDT 本金，1 倍杠杆做多，').replace('USDT',venue==='hyperliquid'?'USDC':'USDT')+(action===20&&!multi?'挂限价 2450':'现在市价买入，止盈 2600')+'，止损 2400。'
   e.focus()
   if(e.nodeName==='TEXTAREA'){Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,text);e.dispatchEvent(new Event('input',{bubbles:true}))}
   else{document.execCommand('selectAll',false);document.execCommand('insertText',false,text)}
   document.documentElement.dataset.gateChat=action
   setTimeout(()=>{const send=get('发送')||get('发送消息')||all('button[type=submit]')[0]
    if(send)send.click();else e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true,cancelable:true}))},250)
   return
 }
 if(document.documentElement.dataset.gateDone===String(action))return
 const go=p=>{
    if(!all('.tc-rail button').length)return false
    const title={settings:'设置',agent:'Agent',strategies:'策略',events:'记录'}[p]
    const nav=all('.tc-rail button').find(x=>x.getAttribute('aria-label')===title)
    if(nav&&nav.getAttribute('aria-current')==='page')return true
    if(nav)nav.click()
    return false
 }
 const cards=all('#platform-orders [data-strategy]')
 const msg=all('.trade15-card').map(c=>c.textContent).join('')
 const t=document.querySelector('#platform-orders')?.textContent||''
 const selectedRow=cards.find(c=>c.getAttribute('aria-pressed')==='true')
 const details=document.querySelector('#platform-orders [data-current]')
 const active=selectedRow?.textContent.includes('运行中')&&details?.dataset.current===selectedRow.dataset.strategy?{textContent:selectedRow.textContent+details.textContent}:null
 const has=(s)=>t.includes(s)
 const decision=(s,input,scope='#platform-orders')=>{
  const modal=all('dialog.decision33[open]')[0]
  if(!modal){click(s,scope);return false}
  if(input){
   const field=modal.querySelector('input[aria-label="新止损价"]')
   if(!field)return false
   if(field.value!==input){
    field.focus();field.select()
    document.execCommand('insertText',false,input)
    return false
   }
  }
  const submit=modal.querySelector('button[data-decision="accept"]')
  if(!submit||submit.disabled)return false
  if(['停止','停止并平仓'].includes(s)){
   const selected=modal.querySelector('[aria-pressed=true] b')
   if(selected?.textContent!==(s==='停止'?'停止并保留持仓':'停止并平仓'))return false
  }
  submit.click()
  return true
 }
 const run=()=>{
  if(/*QA_EXPIRE*/false){
   if(action===8)return click('留在后台','dialog.decision33[open]')
   const press=()=>{const button=all('#protect button').find(x=>x.textContent.includes('模拟平仓'));if(button)button.click();return !!button}
   if(action===1)return go('settings')
   if(action===2)return click('授权','.preferences74 .stn')
   if(action===3)return click('立即核对','#pref-授权')
   if(action===4||action===6)return !all('.decision33[open]').length&&press()
   if(action===5||action===7)return click(action===5?'取消':'确认平仓','dialog.decision33[open]')
   return false
  }
  if(funds&&action>=11&&action<=14){
   const card=all('aside[aria-label="基金确认卡"]')[0]
   if(action===14)return !card
   if(!card)return false
   if(action===13)return click('放弃草稿','aside[aria-label="基金确认卡"]')
   const buy=action===11
   const confirm=Array.from(card.querySelectorAll('button')).find(b=>b.textContent===(buy?'同意协议并申购':'确认赎回'))
   return confirm?.disabled && card.querySelector('h3')?.textContent===(buy?'申购 000001':'赎回 000001')
    &&card.querySelector('.ik .co span')?.textContent===(buy?'申购金额':'赎回份额')
    &&card.querySelector('.ik .co b')?.textContent===(buy?'15.00':'15')
    &&card.querySelector('.ik .rt b')?.textContent===(buy?'CNY':'份')
    &&!!get('核对基金资料','aside[aria-label="基金确认卡"]')
    &&card.textContent.includes('未取得')&&card.textContent.includes('预计确认日')
    &&card.textContent.includes('完成代码复查后开放')&&card.textContent.includes('未提交')
  }
  switch(action){
   case 49:return click('授权','.preferences74 .stn')
   case 50:return click('立即核对','#pref-授权')
   case 51:return document.documentElement.dataset.winddown==='platform'&&all('nav.tc-rail button').find(x=>x.getAttribute('aria-label')==='Agent')?.disabled&&go('strategies')&&!!cards.length
   case 52:return has('等待成交')&&click('撤单','#platform-orders')
   case 53:return !!all('dialog.decision33[open]')[0]&&decision('撤单')
   case 54:return !document.documentElement.dataset.winddown&&!!all('[data-field=note]').length
   case 55:return click('关于','.preferences74 .stn')
   case 56:return click('复制诊断记录','#pref-关于')
   case 57:return all('#pref-关于 small').some(q=>q.textContent.includes('已复制诊断记录'))&&click('导出诊断记录','#pref-关于')
   case 58:return all('#pref-关于 small').some(q=>q.textContent.includes('如未出现下载'))
   case 1:return go('settings')
   case 2:return click('开通',selected)
   case 3:return mockLive?click('实盘，使用真实资金','dialog'):!!get('实盘，使用真实资金','dialog')&&all('dialog').some(d=>d.textContent.includes('默认平台模拟'))&&click('平台模拟','dialog')
   case 4:return click('打开系统安全窗口')
   case 5:return click('检查权限和账户模式')
   case 6:return click('保存限额')
   case 7:return mockLive?click('查看实盘试单'):click('试挂最小限价单并撤销')
   case 8:return msg.includes(mockLive?'实盘，使用真实资金':'平台模拟')&&click('确认下单')
   case 9:return !!get('管理',selected)
   case 10:return go('agent')
   case 11:
    if(get('平台模拟','.channel')?.getAttribute('aria-pressed')==='false'){click('平台模拟','.channel');return false}
    if(mockLive){
      if(all('dialog.decision33[open]').length){decision('切换至实盘');return false}
      if(!all('.trade15-card .band15.live').length){click('切换至实盘','.trade15-card');return false}
    }
    return msg.includes(name)&&!!get('确认下单','.trade15-card')
   case 12:if(multi&&!msg.includes(name))return false
    if(multi&&get('确认下单','.trade15-card')&&msg.includes(mockLive?'实盘，使用真实资金':'平台模拟')&&msg.includes('止损')&&msg.includes('极端'))document.documentElement.dataset.openIndex=String(venues.indexOf(venue)+1)
    return (!spot||msg.includes(local?'本机监控':'现货最新成交价触发'))&&msg.includes(mockLive?'实盘，使用真实资金':'平台模拟')&&msg.includes('止损')&&msg.includes('极端')&&click('确认下单','.trade15-card')
   case 13:
    if(!go('strategies'))return false
    if(!mockLive)return true
    if(all('dialog.decision33[open]').length){decision('切换至实盘');return false}
    if(!all('#platform-orders .band15.live').length){click('实盘','.tc-segments');return false}
    return true
   case 14:return active&&has('等待成交')&&decision('撤单')
   case 45:if(all('#pref-交易').length)return decision('删除平台模拟凭证',null,'#pref-交易');return cards[0]?.textContent.includes('被强平')&&cards[0].textContent.includes('已结束')
   case 46:if(all('#pref-交易').length)return click('继续开通',selected);return cards[0]?.textContent.includes('在平台上平仓')&&cards[0].textContent.includes('已结束')
   case 30:return !spot?cards[0]?.textContent.includes('持仓不一致')&&!!get('以平台为准') :local&&active&&active.textContent.includes('止损 2420')&&has('本机监控')
   case 15:return active&&(!local||active.textContent.includes('本机监控'))&&has('手续费')&&has('已成交')&&has('止损')
   case 16:return decision('改止损','2420')
   case 17:return go('events')
   case 18:return has('订单记录')&&has('手续费')&&has('已结束')&&has('2419.9')&&(!spot||has('未卖出的零头'))
   case 19:return decision('停止并平仓')
   case 31:return decision('全部暂停')
   case 32:return decision('允许新开仓')
   case 33:return has('已撤销')&&has('已结束')
   case 34:return !active&&cards.length>=3&&has('已结束')
   case 35:
    if(!all('#pref-交易').length){click('交易','.preferences74 .stn');return false}
    return click('管理',selected)
   case 36:return decision(mockLive?'停用实盘，使用真实资金':'停用平台模拟',null,'#pref-交易')
   case 48:return decision('停用全部交易',null,'#pref-交易')
   case 38:return active&&active.textContent.includes('已处理')&&decision('暂停策略')
   case 39:return has('已暂停')&&decision('继续策略')
   case 40:return active&&decision('停止')
   case 41:return has('已停止')&&decision('停止并平仓')
   case 42:return !active&&!has('已停止')&&!has('已暂停')&&has('已结束')
   case 43:return msg.includes('平台模拟')&&msg.includes('止损')&&msg.includes('本机跟踪')&&click('确认下单','.trade15-card')
   case 44:return active&&active.textContent.includes('移动止损')&&active.textContent.includes('止损 2450')
   case 47:if(!all('#pref-交易').length)return all('.ma-watch .entry15[aria-pressed=true]').some(x=>x.textContent.includes('ETH'))&&!!document.querySelector('button[aria-label="通知，未读 1"]')
    return !!get('检查权限和账户模式')&&click('取消','#pref-交易 dialog')
   case 37:return !!get('开通',selected)&&!all('dialog').length&&(!multi||all('#pref-交易 main .dot15.on').length===0&&all('#pref-交易 [role=status]').filter(e=>e.textContent.includes('已停用')).length===3)
  }
 }
 const diagnose=code=>window.__TAURI_INTERNALS__.invoke('trading',{request:{portal:'gateStatus',step:code}})
 if(action===2){
   const pref=document.getElementById('pref-交易')
   if(!pref)go('settings')
   if(pref&&!pref.getClientRects().length)click('交易','.preferences74 .stn')
   diagnose(!pref?1:!pref.getClientRects().length?2:pref.querySelector('[role=alert]')?3:pref.querySelectorAll('main button').length?4:5)
 }else if([36,45,48].includes(action)){
   diagnose(all('dialog.decision33[open]').length?19:get('停用平台模拟')?20:get('删除平台模拟凭证')?21:all('#pref-交易 [role=alert]').length?22:all('.onboard15').length?23:24)
 }else if([11,12].includes(action)){
   const note=all('.trade15-card [role=status]').map(e=>e.textContent).join(' ')
   const causes=['限额','不足','最低','止损','报价','行情','金额','超出','不支持','草稿','参数','确认','网格','超时','平台','重试','失败','交易','无效','拒绝']
   const cause=causes.findIndex(s=>note.includes(s))
   diagnose(!all('.trade15-card').length?6:msg.includes('止损')?7:!all('.trade15-card .band15.live').length?8:cause>=0?30+cause:note.trim()?50:51)
 }else if([40,41,42].includes(action)){
   const modal=all('dialog.decision33[open]')[0]
   const pick=modal?.querySelector('[aria-pressed=true] b')?.textContent
   diagnose(!selectedRow?34:!details?35:selectedRow.dataset.strategy!==details.dataset.current?36:
    selectedRow.textContent.includes('已暂停')?37:selectedRow.textContent.includes('已停止')?38:
    !active?39:!modal?get('停止','#platform-orders')?40:41:modal.querySelector('[data-decision=accept]')?.disabled?42:!pick?43:pick==='停止并保留持仓'?44:45)
 }else if(action>2)diagnose(all('.trade15 [role=alert]').length?9:10)
 if(run()){
  document.documentElement.dataset.gateDone=action
  window.__TAURI_INTERNALS__.invoke('trading',{request:{portal:'gateProgress',step:action}})
 }
})
