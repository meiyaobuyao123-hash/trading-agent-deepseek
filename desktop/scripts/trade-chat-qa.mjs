// Loaded only in an isolated .licensetest process, after qa-egress. No network fallback.
import {writeFileSync} from 'node:fs'
if(!/^\/private\/tmp\/ma12\.[a-zA-Z0-9]{6}\/run-[\w-]+\/workspace$/.test(process.cwd()))process.exit(65)
process.env.DEEPSEEK_API_KEY='qa-mock-only'
globalThis.fetch=async(input,init={})=>{
 writeFileSync('../runtime/mock-draft','fetch')
 const url=new URL(input.url??input)
 if(url.origin!=='https://api.deepseek.com')throw Error('isolated')
 const model='deepseek-v4-pro'
 if(/\/models\/?$/.test(url.pathname))return Response.json({object:'list',data:[{id:model,type:'model',object:'model',display_name:model,api_capabilities:{anthropic_messages:{}},context_window:1048576,max_output_tokens:8192}]})
 if(!url.pathname.endsWith('/messages'))throw Error('isolated')
 const req=JSON.parse(init.body)
 if(!req.tools?.length)writeFileSync('../runtime/title-only','title')
 const turns=req.messages
 const text=JSON.stringify(turns.at(-1)?.content)
 const fundTool=/*QA_FUNDS*/false?(text.includes('申购')?'draft_fund_subscribe':'draft_fund_redeem'):null
 const start=(!fundTool||req.tools?.some(t=>t.name===fundTool))&&text.includes('模拟验收')&&!text.includes('tool_result')&&req.tools?.some(t=>t.name==='draft_order')
 writeFileSync('../runtime/mock-draft',start?'start':(text.includes('模拟验收')?'no-tool':'no-input'))
 const limit=text.includes('挂限价')
 const spot=/*QA_SPOT*/false
 const venue=/*QA_VENUE*/"binance"
 const common={source:'hyperliquid',symbol:'ETH',market:'perp',executionPlatform:venue}
 const programs={
  23:['recurring',{amount:35,every:'hours',hours:2,times:4}],
  24:['grid',{direction:'long',amount:300,lower:2400,upper:2600,grids:10,lowerStop:2300}],
  25:['dca',{direction:'long',firstAmount:35,stepPct:1,maxAdds:2,takeProfitPct:5,stopLossPrice:2300}],
  26:['order',{kind:'twap',action:'open_long',durationMinutes:5,amount:200,stopLossPrice:2300}],
  27:['order',{kind:'trailing',trailPct:2}],
  28:['rule',{conditions:[{metric:'price',compare:'above',value:2400}],action:'open',direction:'long',amount:40,times:3,stopLossPrice:2300}]
 }
 const plan=programs[Number(text.match(/模拟验收(2\d)/)?.[1])]
 const p=fundTool?{amount:15,fundCode:'000001'}:plan?{...common,...plan[1]}:{executionPlatform:venue,source:'hyperliquid',symbol:'ETH',market:spot?'spot':'perp',kind:'single',action:spot?'buy':'open_long',amount:35,leverage:1,stopLossPrice:2400,
   orderType:limit?'limit':'market',...(limit?{limitPrice:2450}:{takeProfitPrice:2600})}
 if(text.includes('tool_result')){
  writeFileSync('../runtime/mock-draft',text.includes('draftId')?'draft':'failed')
 }
 const base={id:'msg_'+crypto.randomUUID(),type:'message',role:'assistant',content:[],model,stop_reason:null,stop_sequence:null,usage:{input_tokens:12,output_tokens:1}}
 const events=[{type:'message_start',message:base},
 {type:'content_block_start',index:0,content_block:start?{type:'tool_use',id:'toolu_'+crypto.randomUUID(),name:fundTool??(plan?'draft_'+plan[0]:'draft_order'),input:{}}:{type:'text',text:''}},
 {type:'content_block_delta',index:0,delta:start?{type:'input_json_delta',partial_json:JSON.stringify(p)}:{type:'text_delta',text:'已返回模拟结果，请自行核对。'}},
 {type:'content_block_stop',index:0},{type:'message_delta',delta:{stop_reason:start?'tool_use':'end_turn',stop_sequence:null},usage:{output_tokens:12}},{type:'message_stop'}]
 return new Response(events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join(''),{headers:{'content-type':'text/event-stream'}})
}
