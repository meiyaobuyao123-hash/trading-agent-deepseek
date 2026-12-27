// Isolated Chrome target only. CDP DOM/layout/AX reads, no injected page code.
import {writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {setTimeout as pause} from 'node:timers/promises'

export function brandProbe({send,query,clickLabel,labels,root,origin,mode}) {
  const money=mode==='--brand'
  const metrics={external:0,consoleErrors:0,exceptions:0}
  const output=(name,data)=>writeFileSync(join(root,'web-'+name),data,{flag:'wx'})
  const check=(ok,reason)=>{if(!ok)throw Error(reason)}
  const shot=async name=>{
    await pause(450)
    output(name+'.png',Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'))
  }
  const resize=async(width,height)=>{
    await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
    await pause(750)
  }
  async function box(selector) {
    for (const nodeId of await query(selector)) {
      try {
        const {model:{border:b}}=await send('DOM.getBoxModel',{nodeId})
        if(b[4]>b[0] && b[5]>b[1])return [b[0],b[1],b[4]-b[0],b[5]-b[1]]
      }catch{/* a hidden copy has no box */}
    }
    throw Error('layout-'+selector.replace(/[^a-z-]/gi,'').slice(0,32))
  }
  async function click(selector){
    const [left,top,w,h]=await box(selector)
    for(const type of ['mousePressed','mouseReleased'])
      await send('Input.dispatchMouseEvent',{type,x:left+w/2,y:top+h/2,button:'left',clickCount:1})
    await pause(680)
  }
  const lang=async()=> {
    const {root:{nodeId}}=await send('DOM.getDocument',{depth:0})
    const html=(await send('DOM.querySelector',{nodeId,selector:'html'})).nodeId
    const {attributes}=await send('DOM.getAttributes',{nodeId:html})
    return attributes[attributes.indexOf('lang')+1]
  }
  async function measure() {
    const toggle=await box('[data-sidebar-toggle]')
    const list=await box('[data-sidebar-list-area]')
    const input=await box('[contenteditable=true],textarea')
    const snapshot=await send('DOMSnapshot.captureSnapshot',{computedStyles:[]})
    const {layout,nodes}=snapshot.documents[0]
    const title=money?'MoneyAgent':'探索未至之境'
    const at=layout.nodeIndex.findIndex((v,i)=>snapshot.strings[layout.text[i]]===title &&
      layout.bounds[i][1]>80)
    check(at>=0,'hero-title')
    // 0.4 adds a headline slot. Find the common row of the text and
    // the official 34 px mark slot independently of extra inline spans.
    const ancestors=i=>{
      const path=[]
      for(;i>0;i=nodes.parentIndex[i])path.push(i)
      return path
    }
    let line=nodes.parentIndex[nodes.parentIndex[nodes.parentIndex[layout.nodeIndex[at]]]]
    if(money){
      const mark=layout.nodeIndex.find(v=>{
        const keys=(nodes.attributes[v]??[]).map(k=>snapshot.strings[k])
        return keys.includes('data-brand')&&keys[keys.indexOf('data-brand')+1]==='moneyagent'&&
          keys.includes('width')&&keys[keys.indexOf('width')+1]==='34'
      })
      check(mark!=null,'hero-mark')
      const parents=new Set(ancestors(mark))
      line=ancestors(layout.nodeIndex[at]).find(v=>parents.has(v))
    }
    const row=layout.bounds[layout.nodeIndex.indexOf(line)]
    check(row?.[3]>0,'hero-line')
    return {toggle,list,input,headlineHeight:row[3]}
  }
  return {
    event({method,params}){
      if(method==='Runtime.consoleAPICalled' && params.type==='error')metrics.consoleErrors++
      if(method==='Runtime.exceptionThrown')metrics.exceptions++
      if(method==='Log.entryAdded' && params.entry.level==='error')metrics.consoleErrors++
      if(method==='Network.requestWillBeSent'||method==='Network.webSocketCreated'){
        const url=new URL(params.request?.url??params.url)
        if(['http:','https:','ws:','wss:'].includes(url.protocol) &&
          (url.host!==new URL(origin).host||!['http:','ws:'].includes(url.protocol)))metrics.external++
      }
    },
    async start(){
      await send('Runtime.enable')
      await send('Log.enable')
      await send('Emulation.setLocaleOverride',{locale:'zh-CN'})
      await send('Network.setUserAgentOverride',{userAgent:(await send('Browser.getVersion',{},true)).userAgent,acceptLanguage:'zh-CN,zh'})
      await resize(1368,764)
    },
    async welcome(){
      await shot('welcome')
      const t=await labels()
      check(t.includes('预览版说明'),'notice-title')
      if(money)check(t.includes('MoneyAgent 目前是预览版'),'notice-body')
    },
    async home(){
      await pause(720)
      // The second, signed-out prompt must be dismissed, not authenticated.
      if((await labels()).includes('开始使用')){
        for(const type of ['mousePressed','mouseReleased'])
          await send('Input.dispatchMouseEvent',{type,x:835,y:325,button:'left',clickCount:1})
        await pause(720)
        check(!(await labels()).includes('开始使用'),'onboarding-still-open')
      }
      if(!(await query('[data-sidebar-scrollport]')).length)await click('[data-sidebar-toggle]')
      metrics.layout=await measure()
      console.log('brand geometry',Object.values(metrics.layout).flat().join(','))
      const t=await labels()
      if(money) {
        // 0.2.2 control, measured on the same Chrome build and 1368x764 page.
        check(JSON.stringify(metrics.layout)===JSON.stringify({
          toggle:[244,22,28,28],list:[4,268,274,82],input:[456.34375,382,724.3125,52],headlineHeight:32,
        }),'baseline-layout')
        check(!/探索未至之境|^deepseek$|^HARNESS$/im.test(t),'old-brand')
        check(t.includes('MoneyAgent')&&t.includes('预览版'),'brand-text')
        for(const width of [24,34]){
          const rect=await box('[data-brand=moneyagent][width="'+width+'"]')
          check(rect[2]===width&&rect[3]===width,'logo-size-'+width)
        }
      }
      await shot('expanded')
      await click('[data-sidebar-toggle]')
      check(!(await query('[data-sidebar-scrollport]')).length,'collapse')
      await shot('collapsed')
      await resize(888,584)
      await shot('narrow')
      await resize(1368,764)
      if(!(await query('[data-sidebar-scrollport]')).length)await click('[data-sidebar-toggle]')
      check(await clickLabel(/^新建会话/),'new-session')
      await shot('home')
    },
    async finish(){
      if(money){
        check(await clickLabel(/^通用/),'settings-general')
        check(await clickLabel(/^中文（MoneyAgent）/),'choose-language')
        check(await clickLabel(/^English$/),'english-choice')
        await pause(750)
        metrics.english=await lang()
        check(metrics.english==='en','not-english')
        await shot('english')
        check(await clickLabel(/^English$/),'switch-again')
        check(await clickLabel(/^中文$/),'chinese-choice')
        await pause(750)
        metrics.chinese=await lang()
        check(metrics.chinese==='zh-money','not-money')
        await shot('chinese')
      }
      output('layout.json',JSON.stringify(metrics,null,2))
      console.log('browser external',metrics.external,'console',metrics.consoleErrors,'exceptions',metrics.exceptions)
      check(!metrics.external && !metrics.consoleErrors && !metrics.exceptions,'browser-events')
    },
  }
}
