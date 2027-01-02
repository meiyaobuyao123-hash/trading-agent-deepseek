// Loaded only in an isolated .licensetest process, with OS network denial. No network fallback.
import {writeFileSync,appendFileSync} from 'node:fs'
if(!/^\/private\/tmp\/ma12\.[a-zA-Z0-9]{6}\/run-[\w-]+\/workspace$/.test(process.cwd()))process.exit(65)
process.env.DEEPSEEK_API_KEY='qa-mock-only'
import {createRequire} from 'node:module'
const {MockAgent,setGlobalDispatcher,Dispatcher}=createRequire(process.argv[1])('undici')
const dispatcher=new MockAgent()
dispatcher.disableNetConnect()
// Node fetch passes an async iterable when the caller uses a Request.
// Buffer the isolated fixture body before matching, without changing fetch.
class FixtureTransport extends Dispatcher {
 dispatch(options,handler){
  const body=options.body
  if(body==null||typeof body==='string'||ArrayBuffer.isView(body))return dispatcher.dispatch(options,handler)
  appendFileSync('../runtime/qa-transport','B')
  const gather=async()=>{
   const chunks=[]
   for await (const part of body)chunks.push(Buffer.from(part))
   dispatcher.dispatch({...options,body:Buffer.concat(chunks)},handler)
  }
  gather().catch(e=>{writeFileSync('../runtime/mock-draft','fixture-failed');handler.onError(e)})
  return true
 }
}
setGlobalDispatcher(new FixtureTransport())
const pool=dispatcher.get('https://api.deepseek.com')
function answer(input,init={}){
 appendFileSync('../runtime/qa-transport',init.method==='GET'?'M':'F')
 const url=new URL(input.url??input)
 if(url.origin!=='https://api.deepseek.com')throw Error('isolated')
 const model='deepseek-v4-pro'
 if(/\/models\/?$/.test(url.pathname))return JSON.stringify({object:'list',data:[{id:model,type:'model',object:'model',display_name:model,api_capabilities:{anthropic_messages:{}},context_window:1048576,max_output_tokens:8192}]})
 if(!url.pathname.endsWith('/messages'))throw Error('isolated')
 const req=JSON.parse(Buffer.from(init.body).toString('utf8'))
 if(!req.tools?.length){
  writeFileSync('../runtime/title-only','title')
  appendFileSync('../runtime/qa-transport','T')
  return JSON.stringify({id:'msg_'+crypto.randomUUID(),type:'message',role:'assistant',model,content:[{type:'text',text:'隔离验收'}],stop_reason:'end_turn',usage:{input_tokens:1,output_tokens:1}})
 }
 appendFileSync('../runtime/qa-transport','tools-'+req.tools.length+(req.tools.some(t=>t.name==='draft_order')?'Y':'N'))
 const turns=req.messages
 const text=JSON.stringify(turns.at(-1)?.content)
 const fundTool=/*QA_FUNDS*/false?(text.includes('申购')?'draft_fund_subscribe':'draft_fund_redeem'):null
 const start=(!fundTool||req.tools?.some(t=>t.name===fundTool))&&text.includes('模拟验收')&&!text.includes('tool_result')&&req.tools?.some(t=>t.name==='draft_order')
 writeFileSync('../runtime/mock-draft',start?'start':(text.includes('模拟验收')?'no-tool':'no-input'))
 const limit=text.includes('挂限价')
 const spot=/*QA_SPOT*/false
 const venue=/*QA_MULTI*/false?text.includes('Hyperliquid ETH')?'hyperliquid':text.includes('OKX ETH')?'okx':'binance':/*QA_VENUE*/"binance"
 const common={source:venue==='okx'?'okx':'hyperliquid',symbol:'ETH',market:spot?'spot':'perp',executionPlatform:venue}
 const localRun=/*QA_LOCAL_RUN*/false
 const programs={
  29:['grid',{direction:'neutral',amount:localRun?90:300,lower:2400,upper:2600,grids:6,lowerStop:2300,upperStop:2700}],
  23:['recurring',{amount:35,stopLossPrice:2300,every:'hours',hours:2,times:4}],
  24:['grid',{direction:'long',amount:localRun?90:300,lower:2400,upper:2600,grids:localRun?6:10,lowerStop:2300}],
  25:['dca',{direction:'long',firstAmount:35,stepPct:1,maxAdds:2,takeProfitPct:5,stopLossPrice:2300}],
  26:['order',{kind:'twap',action:'open_long',durationMinutes:5,amount:200,stopLossPrice:2300}],
  27:['order',{kind:'trailing',trailPct:2}],
  28:['rule',{conditions:[{metric:'price',compare:'above',value:2400}],action:'open',direction:'long',amount:40,times:3,stopLossPrice:2300}]
 }
 const plan=programs[Number(text.match(/模拟验收(2\d)/)?.[1])]
 const p=fundTool?{amount:15,fundCode:'000001'}:plan?{...common,...plan[1]}:{executionPlatform:venue,source:venue==='okx'?'okx':'hyperliquid',symbol:'ETH',market:spot?'spot':'perp',kind:'single',action:spot?'buy':'open_long',amount:35,leverage:1,stopLossPrice:2400,
   orderType:limit?'limit':'market',...(limit?{limitPrice:2450}:{takeProfitPrice:2600})}
 if(text.includes('tool_result')){
  writeFileSync('../runtime/mock-draft',text.includes('draftId')?'draft':'failed')
  appendFileSync('../runtime/qa-transport',text.includes('draftId')?'D':'E')
 }
 const base={id:'msg_'+crypto.randomUUID(),type:'message',role:'assistant',content:[],model,stop_reason:null,stop_sequence:null,usage:{input_tokens:12,output_tokens:1}}
 const events=[{type:'message_start',message:base},
 {type:'content_block_start',index:0,content_block:start?{type:'tool_use',id:'toolu_'+crypto.randomUUID(),name:fundTool??(plan?'draft_'+plan[0]:'draft_order'),input:{}}:{type:'text',text:''}},
 {type:'content_block_delta',index:0,delta:start?{type:'input_json_delta',partial_json:JSON.stringify(p)}:{type:'text_delta',text:'已返回模拟结果，请自行核对。'}},
 {type:'content_block_stop',index:0},{type:'message_delta',delta:{stop_reason:start?'tool_use':'end_turn',stop_sequence:null},usage:{output_tokens:12}},{type:'message_stop'}]
 return events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join('')
}
for(const method of ['GET','POST']){
 pool.intercept({path:/.*/,method}).reply(200,options=>answer('https://api.deepseek.com'+options.path,options),
  {headers:{'content-type':method==='GET'?'application/json':'text/event-stream'}}).persist()
}
