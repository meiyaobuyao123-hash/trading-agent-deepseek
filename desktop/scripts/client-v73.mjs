const extraWidths=process.argv.includes('--edges')
// Isolated visual fixtures for the bundled UI. The host bridge never leaves this page.
import {createRequire} from 'node:module'
const {chromium}=createRequire(process.env.MA_BROWSER_DEPS+'/package.json')('playwright')
import {build} from 'esbuild'
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
const handoff=process.argv.includes('--handoff')
const cards=process.argv.includes('--cards')
const journey=process.argv.includes('--onboard')
const heavy=process.argv.includes('--stress')
const dir=path.resolve(import.meta.dirname,'..')
const base=dir+'/frontend',pin=process.env.QA_UI_DIR||dir+'/target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime/trading/pinned'
const gate=(await build({entryPoints:[base+'/entitlement.ts'],write:false,format:'iife',globalName:'gate',bundle:true,platform:'browser'})).outputFiles[0].text
const compiled=(await build({entryPoints:[pin+'/ui.js'],bundle:true,format:'esm',write:false,platform:'browser',define:{'process.env.NODE_ENV':'"production"'}})).outputFiles[0].text
assert.ok(!extraWidths || !heavy)
const dest=process.env.MA_SHOTS
fs.mkdirSync(dest,{recursive:true})
const result=[],fail=[]
const browser=await chromium.launch({channel:'chrome',chromiumSandbox:true})
function mock(mountTradingShell,gate){
 const stamp=Date.now(), ago=stamp-30*86400000
 window.mode='ACTIVE'
 window.bus=[]
 const state=()=>({state:window.mode,recoverable:!!window.recoverable,activatedAt:ago,deadline:stamp+(window.warning?2:290)*86400000,offlineUntil:stamp+28*86400000,online:true,version:'0.14.0'})
 window.__TAURI_INTERNALS__={invoke:async(name,p)=>{if(name==='authorization')return state();throw Error('unexpected host request')}}
 const view=async()=>({settings:{appearance:'system'},connections:[{id:'QA',alias:'演练账户',venue:'hyperliquid',kind:'perpetual',environment:'test',state:'connected',permission:{source:'address',withdraw:'not_applicable'},checkedAt:stamp}],
  snapshots:[{connectionId:'QA',fetchedAt:stamp,balances:[{asset:'USDC',total:'2400',net:'2400',free:'1730',used:'670',debt:'0'}],
    quoteTotals:[{currency:'USDC',amount:'2400'}],estimate:{valueUsdt:'2399.6',excluded:[],sources:[]},warnings:[],
    positions:[{market:'ETH',side:'long',markPrice:'3318',quantity:'1',entryPrice:'3300',liquidationPrice:'2760',marginMode:'isolated',leverage:'5',unrealizedPnl:'18'}],
    orders:[{market:'ETH',price:'3190',quantity:'0.2',remaining:'0.2',type:'LIMIT',side:'BUY',status:'OPEN',createdAt:stamp}]}]})
 const fields={source:'hyperliquid',symbol:'ETH',market:'perp',direction:'long',lower:3000,upper:3600,grids:15,amount:1200,leverage:2,lowerStop:2880}
 const preview={notional:2400,capital:1200,mark:'3318',worst:'211.70',netPct:[.3,.6]}
 const strategy={id:'grid-001',rev:1,kind:'grid',state:'运行中',fields,sources:Object.fromEntries(Object.keys(fields).map((k,i)=>[k,['用户原话','AI 建议','默认'][i%3]])),created:ago,preview,warnings:[],next:'等待价格穿过下一格',paper:{avg:3300,mark:3318,qty:1,stop:2880,realized:52,floating:18,net:66,funding:-1,fees:3,orderCount:2,levels:[{price:3290,side:1},{price:3340,side:-1}]}}
 const alert={id:'alert-001',rev:1,state:'运行中',kind:'alert',created:ago,fields:{source:'hyperliquid',compare:'below',symbol:'BTC',market:'perp',metric:'price',value:98000},observation:{price:93000},next:'价格超过 98,000 USDC 时提醒',warnings:[]}
 const items=[strategy,alert,{...strategy,state:'已结束',id:'finished',next:'用户已停止',paper:{...strategy.paper,qty:0,orderCount:0}}]
 const drafts=[{...strategy,id:'draft-qa',paper:null,state:'待确认',next:'确认后只在模拟盘运行。'},strategy]
 const events=[{n:1,id:strategy.id,stamp:stamp-3700000,msg:'模拟成交 · ETH',seen:false}]
 const paper={balance:{cash:10066,locked:1200,floating:18,available:8866},journal:{total:1,judged:0,items:[{id:'j1',symbol:'BTC',direction:'long',state:'待判定',basis:'价格上穿参考位',start:{price:'98800'},created:ago,due:stamp+86400000,next:'明天核对'}]},limits:{single:500,gross:4000,leverage:3,loss:200,count:8},events:[],fills:[{id:'f1',stamp,strategy:strategy.id,detail:{coin:'ETH',side:'买入',qty:1,price:3300,fee:3,reason:'网格'}}],curve:Array.from({length:5000},(_,n)=>({stamp:stamp-(4999-n)*1200000,total:String(Math.round(Math.sin(n/80)*15+n/78))}))}
 if(location.search==='?stress'){
  items.splice(0,items.length,...Array.from({length:30},(_,i)=>({...strategy,id:'grid-'+i,fields:{...fields,symbol:i===2?'LONG'.repeat(18):'ETH'},paper:{...strategy.paper,mark:i===2?0.00001234:3318}})))
  paper.fills=Array.from({length:500},(_,i)=>({...paper.fills[0],strategy:'grid-'+i%30,id:'f'+i,stamp:stamp-180000*i}))
 }
 const request=location.search==='?handoff'
 let hasCard=request
 const call=async({op})=>{
  window.bus.push(op)
  if(op==='pause'||op==='resume')items[0].state=op==='pause'?'已暂停':'运行中'
  if(request&&op==='events')return {items:structuredClone(items),events:window.notifyNow?[{n:1,id:alert.id,stamp,msg:'BTC 条件已满足，没有下单',count:1,seen:false}]:[]}
  if(request&&op==='dismissCard')hasCard=false
  if(request&&op==='list')return {items:[],cards:hasCard?[{id:'pending',source:'ths',name:'同花顺',connected:thsStatus.state==='ready'}]:[]}
  if(op==='events')return {items:window.emptyQA?[]:structuredClone(items),events}
  if(op==='list')return {items:window.drafts?drafts:[]}
  if(op==='paper')return paper
  if(op==='catalog')return {}
  return {items:[]}
 }
 const journey=location.search==='?connect'
 const records=[],privacy={accounts:{}},portfolio={},providers={},thsStatus={state:'empty'}
 let draft
 const portal={ths:async action=>{
   if(action==='thsPrompt')thsStatus.state='ready'
   return {...thsStatus}
 },sources:async ({op,id,enabled})=>{
   if(op==='htPrompt')providers.ht='已连接'
   if(op==='privacy')return structuredClone(privacy)
   if(op==='shareOne'){privacy.accounts[id]=enabled;return {}}
   if(op==='view')return structuredClone(portfolio)
   if(op==='inspect')return {options:['test','live'].map(env=>({env,market:'HK',suffix:'0000',ref:'synthetic-'+env}))}
   if(op==='save')portfolio.opend={configured:true,items:[{ref:'synthetic-test',suffix:'0000',env:'test'}]}
   if(op==='quotesConnect')providers.quote='已连接，延迟未核实'
   if(op==='scan')return {expires:Date.now()+90000}
   if(op==='poll')return {state:'等待核对保存'}
   if(op==='accept')portfolio.fund={state:'已连接'}
   return {...providers}
 },strategy:call,status:async()=>'ready',open:async()=>{}}
 const current=async()=>journey?{settings:{appearance:'system'},connections:structuredClone(records),snapshots:[]}:view()
 const validate=async input=>draft={id:'sim-'+input.venue,input,permission:{source:'address',withdraw:false,verified:true}}
 const save=async id=>{
   if(draft.id!==id)throw Error('invalid draft')
   records.push({...draft.input,id,state:'connected',permission:draft.permission})
   return current()
 }
 mountTradingShell(document.getElementById('trading-shell'),{view:current,refresh:current,validate,save,cancel:async()=>{}},{portal,productName:'MoneyAgent',authorization:async()=>state()})
 window.showGate=()=>gate.showLicenseGate()
}
try{
for(const width of (cards?[1160,1019,1020,1239,1240]:handoff?[1160]:journey?[1440]:extraWidths?[768,1920]:[1160,1440,900])){
 const p=await browser.newPage({viewport:{width,height:width===1160?800:820},reducedMotion:'reduce',locale:'zh-CN',serviceWorkers:'block'})
 const root='https://mock.invalid'
 let id=0
 p.on('pageerror',e=>{fail.push([width,id,e.name,e.message.slice(0,90)]);console.log('page',...fail.at(-1))})
 p.setDefaultTimeout(2300)
 await p.route('**/*',r=>{
  const u=new URL(r.request().url()),target=decodeURIComponent(u.pathname)
  if(u.origin!==root||r.request().method()!=='GET'){fail.push([width,'unexpected request']);return r.abort()}
  if(target==='/app.js')return r.fulfill({contentType:'application/javascript',body:"import {mountTradingShell} from './pinned.js';"+gate+'\n;('+mock.toString()+')(mountTradingShell,gate)'})
  if(target==='/pinned.js')return r.fulfill({contentType:'application/javascript',body:compiled})
  if(target==='/trading.css')return r.fulfill({path:pin+'/style.css'})
  if(/^\/(index.html|license.css|typography\/字体.css|typography\/files\/[\w-]+\.woff2)$/.test(target))return r.fulfill({path:base+target})
  return r.abort()
 })
 const err=(n,e)=>{fail.push([width,n,e.message.split('\n')[0].slice(0,100)]);console.log('FAIL',...fail.at(-1))}
 const nav=async name=>{await p.locator('.tc-rail [aria-label="'+name+'"]').click();await p.locator('.tc-heading h1').getByText(name,{exact:true}).waitFor()}
 const button=async text=>p.getByRole('button',{name:text,exact:true}).first().click()
 const snap=async (n,action)=>{
  id=n
  try{
   if(action)await action()
   await p.waitForTimeout(130)
   const m=await p.evaluate(async()=>{
    await document.fonts.ready
    const over=Array.from(document.querySelectorAll('.tc-screen,.tc-main,.tc-heading,.tc-rail,.ma-watch,.ma-paper,[role=dialog],dialog,body')).filter(n=>n.clientWidth&&n.scrollWidth>n.clientWidth+1).map(n=>n.className||n.tagName)
    return {over,w:document.documentElement.scrollWidth,bad:/NaN|Invalid Date|undefined/.test(document.body.innerText),title:document.querySelector('.tc-heading h1')?.textContent}
   })
   assert.ok(m.title)
   if(m.w>width+1||m.bad||m.over.length)fail.push([width,n,'layout',m])
   m.measured=await p.evaluate(()=>[...document.querySelectorAll('button,.v73-account,.v73-box,.v73-grid,.v73-notes,.tc-rail,.tc-heading')].filter(n=>n.clientWidth&&n.scrollWidth>n.clientWidth+1).map(n=>n.className||n.textContent.slice(0,15))); if(m.measured.length)fail.push([width,n,'clip',m.measured])
   result.push({n,width,...m})
   await p.screenshot({path:dest+'/客户端_'+String(n).padStart(2,'0')+'-'+width+'.png',animations:'disabled',timeout:8500})
  }catch(e){err(n,e)}
 }
 try{
  if(cards)await p.addInitScript(()=>{window.drafts=true})
  await p.goto(root+'/index.html'+(handoff?'?handoff':journey?'?connect':heavy?'?stress':''))
  await p.locator('.tc-rail').waitFor()
  if(cards){
   const card=p.locator('.ma-cards[aria-label="策略卡片"]')
   await card.waitFor()
   const r=await card.boundingBox()
   const parentWidth=await card.evaluate(e=>e.offsetParent.clientWidth)
   assert.ok(r)
   assert.ok(Math.abs(r.width-(width<1020?parentWidth:width<1240?344:392))<1)
   console.log('card',width,r.width,r.height)
   assert.ok(await card.getByText('模拟盘',{exact:false}).count()>0)
   const source=card.locator('.ma-source-choice')
   assert.ok((await source.boundingBox()).y>=(await card.locator('section>small').first().boundingBox()).y+
       (await card.locator('section>small').first().boundingBox()).height)
   assert.match(await card.locator('.v7-levels').innerText(),/现价 3,318/)
   assert.match(await card.locator('.ma-grid').innerText(),/1,200\.00/)
   await snap(2)
   if(width===1160){
    await nav('策略')
    const detail=p.locator('.v7-detail')
    await detail.getByRole('button',{name:'查看详情'}).waitFor()
    assert.equal(await detail.locator('dl').count(),0)
    await button('查看详情')
    await detail.getByRole('button',{name:'返回策略'}).waitFor()
    assert.equal(await detail.locator('dl').count(),2)
    assert.equal(await detail.locator('dl:visible').count(),2)
    assert.match(await detail.locator('.v7-parts').innerText(),/\+66\.00 USDC/)
    await snap(7)
   }
   continue
  }
  if(handoff){
   await p.getByText('连接同花顺',{exact:true}).waitFor()
   await snap(40)
   await p.locator('.v74-request button.tc-primary').click()
   await p.getByRole('dialog').getByText('同花顺 · 添加连接',{exact:true}).waitFor()
   await snap(41)
   await p.locator('.v73-dialog .tc-primary').click()
   await p.getByText('Agent 现在可以使用',{exact:true}).waitFor()
   await snap(42)
   await p.getByRole('dialog').getByRole('button',{name:'关闭',exact:true}).click()
   await p.locator('.tc-rail [aria-label="Agent"]').click()
   await p.getByText('同花顺已连接，请继续',{exact:true}).waitFor()
   await snap(43)
   await p.locator('.ma-cards').getByRole('button',{name:'关闭',exact:true}).click()
   await p.locator('.v73-bell[aria-label="通知，未读 0"]').waitFor()
   await p.evaluate(()=>{window.notifyNow=true})
   await p.locator('.v73-bell[aria-label="通知，未读 1"]').waitFor({timeout:4100})
   await p.locator('.v73-bell').click()
   const line=p.locator('.v73-notes button').filter({hasText:'BTC 条件已满足'})
   assert.equal(await line.count(),1)
   await snap(44)
   await line.click()
   await p.locator('.v7-detail h2').filter({hasText:'BTC'}).waitFor()
   await snap(45)
   assert.equal(await p.locator('.v73-bell b').textContent(),'1')
   continue
  }
  if(journey){
   await nav('连接')
   await snap(30)
   const row=name=>p.locator('.v73-list section,.v73-account').filter({has:p.locator('[aria-label="'+name+'"]')}).first()
   const enabled=async label=>p.locator('.v73-abilities div, .v73-grid aside div').filter({has:p.getByText(label,{exact:true})}).filter({has:p.getByText('可用',{exact:true})}).last().waitFor()
   let number=31
   for(const name of ['同花顺','HyperTracker','Hyperliquid','币安','OKX','富途','同花顺基金']){
    id=name
    console.log('wizard',name)
    const entry=row(name)
    await entry.locator('button').click()
    await p.getByRole('dialog').waitFor()
    await snap(number++)
    if(['同花顺','HyperTracker','富途','同花顺基金'].includes(name)){
     await p.locator('.v73-dialog .tc-primary').click()
     if(name==='同花顺'||name==='HyperTracker'){
      await p.getByText('Agent 现在可以使用',{exact:true}).waitFor()
      await p.getByRole('dialog').getByRole('button',{name:'关闭',exact:true}).click()
      await enabled(name==='同花顺'?'A 股行情':'大户动向')
     }else{
      await p.locator('.tc-dialog footer .tc-primary').click()
      if(name==='富途')await p.locator('.ma-choice input').first().check()
      await p.getByRole('heading',{name:name==='富途'?'选择要显示的账户':'授权成功'}).waitFor()
      await p.locator('.tc-dialog footer .tc-primary').click()
      if(name==='富途')await enabled('港股和美股')
     }
    }else{
     const primary=p.locator('.tc-dialog footer .tc-primary')
     await primary.click()
     if(name==='Hyperliquid')await p.getByLabel('主钱包地址',{exact:true}).fill('0x'+'1'.repeat(40))
     await primary.click()
     await primary.click()
     await p.getByText('连接可用，请核对后保存').waitFor()
     await primary.click()
     await enabled('账户概况')
    }
    await entry.getByRole('button',{name:'管理',exact:true}).waitFor()
    console.log('saved',name)
   }
   await snap(38)
   continue
  }
  await snap(6,async()=>{await nav('策略');await button('交易策略')})
  await snap(8,async()=>button('盯盘提醒'))
  await snap(9,async()=>button('已结束'))
  await snap(20,async()=>p.locator('.v73-bell').click())
  await p.locator('.v73-mask').click({position:{x:180,y:200}})
  await snap(13,async()=>nav('连接'))
  const grid=p.locator('.v73-grid').first()
  for(const name of ['同花顺','富途','HyperTracker','Hyperliquid','币安','OKX','同花顺基金']){
    assert.ok(await grid.locator('[aria-label="'+name+'"]').count(),name)
  }
  assert.ok(!/授权体验版不接入|交易 Key 剩余时间 未知|证券和基金数据未更新/.test(await p.locator('body').innerText()))
  await button('添加连接')
  await p.locator('.v74-choices').waitFor()
  assert.equal(await p.locator('.v74-choices button').count(),7)
  await snap(15)
  await button('下一步')
  assert.equal(await p.locator('.v73-dialog').evaluate(el=>!!el.closest('[inert]')),false)
  await p.getByRole('dialog').getByRole('button',{name:'关闭',exact:true}).click()
  await snap(16,async()=>nav('资产'))
  await snap(18,async()=>nav('记录'))
  await p.evaluate(()=>{window.mode='STORAGE_UNAVAILABLE';window.showGate()})
  const lock=p.locator('#license-gate'),check=lock.locator('[data-check]')
  await lock.getByText('暂时无法读取本机授权',{exact:true}).waitFor()
  await lock.locator('.al .sub').filter({hasText:'解锁系统钥匙串'}).waitFor()
  assert.ok(await lock.locator('#code').isDisabled() && await lock.locator('[data-act=go]').isDisabled())
  assert.ok(await check.isVisible() && await p.locator('#trading-shell').evaluate(el=>el.inert))
  await p.evaluate(()=>{window.mode='UNACTIVATED';window.recoverable=true})
  await check.click()
  await lock.locator('.al .sub').filter({hasText:'本机已有设备绑定'}).waitFor()
  assert.match(await lock.locator('[data-field=note]').textContent(),/本机已有设备绑定/)
  if(width>930)assert.ok(await lock.locator('[data-field=note]').isVisible())
  assert.ok(await lock.locator('#code').isDisabled() && await check.isVisible())
  await p.evaluate(()=>{window.recoverable=false;window.dispatchEvent(new Event('license-change'))})
  await check.waitFor({state:'hidden'})
  assert.ok(await lock.locator('#code').isEnabled() && await lock.locator('[data-act=go]').isDisabled())
  if(width===1160)await p.screenshot({path:dest+'/客户端_27-1160.png',animations:'disabled',timeout:8500})
  await p.evaluate(()=>{window.mode='ACTIVE';window.dispatchEvent(new Event('license-change'))})
  await lock.waitFor({state:'hidden'})
  assert.equal(await p.locator('#trading-shell').evaluate(el=>el.inert),false)
  console.log('license recovery UI',width,'PASS')
 }catch(e){err(id,e)}
 finally{await p.close()}
}
}finally{await browser.close()}
fs.writeFileSync(dest+'/metrics.json',JSON.stringify({result,fail},null,2))
console.log('screens',result.length,'failures',fail)
assert.equal(result.length,cards?6:handoff?6:journey?9:24)
assert.equal(fail.length,0)

