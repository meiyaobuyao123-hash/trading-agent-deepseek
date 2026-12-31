// Run only from source-flow.py with fresh, empty directories. No network traffic.
import {createRequire,syncBuiltinESMExports} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {writeFileSync,readFileSync,existsSync} from 'node:fs'
import {setTimeout as wait} from 'node:timers/promises'
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'
import net from 'node:net'
import tls from 'node:tls'
import dgram from 'node:dgram'
const blocked=()=>{throw Error('synthetic test external connection')}
net.Socket.prototype.connect=tls.connect=dgram.Socket.prototype.send=blocked
syncBuiltinESMExports()
const root=process.env.DSH_HOME, h=process.argv[2], model='deepseek-v4-pro'
assert(root.endsWith('/harness')&&existsSync(join(root,'../.synthetic')))
const pkg=id=>import(createRequire(join(h,'desktop-entry.mjs')).resolve('@deepseek-ai/'+id))
let sent=0
function stream(bad,text=''){
  const message={id:'msg_test_'+randomUUID(),type:'message',role:'assistant',content:[],model,
    stop_reason:null,stop_sequence:null,usage:{input_tokens:10,output_tokens:1,cache_read_input_tokens:0,cache_creation_input_tokens:0}};
  const events=[
    {type:'message_start',message},
    {type:'content_block_start',index:0,content_block:{type:'text',text:''}},
    {type:'content_block_delta',index:0,delta:{type:'text_delta',text}},
    {type:'content_block_stop',index:0},
    {type:'message_delta',delta:{stop_reason:'end_turn',stop_sequence:null},usage:{output_tokens:5}},
    {type:'message_stop'}];
  if(bad){
    const [name,args]=bad;
    events[1].content_block={type:'tool_use',id:'toolu_negative_'+sent,name,input:{}};
    events[2].delta={type:'input_json_delta',partial_json:JSON.stringify(args)};
    events[4].delta.stop_reason='tool_use';
  }
  return new Response(events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join(''),
      {status:200,headers:{'content-type':'text/event-stream'}});
}

const calls=[['data_sources',{action:'request',source:'ths'}],null,['cn_quote',{codes:['600519.SH']}],null,null]
const counts=[28,28,36,36,28], seen=[]
globalThis.fetch=async(input,init)=>{
 const path=new URL(input.url??input).pathname
 if(/\/models\/?$/.test(path))return Response.json({object:'list',data:[{id:model,type:'model',object:'model',display_name:model,api_capabilities:{anthropic_messages:{}},context_window:1048576,max_output_tokens:8192}]})
 if(!path.endsWith('/messages'))return blocked()
 const req=JSON.parse(init.body)
 if(JSON.stringify(req.system).includes('Create a concise title')){writeFileSync(join(root,'../logs/title-'+randomUUID()),init.body);return stream(null,'茅台')}
 const names=req.tools.map(t=>t.name)
 seen.push(names)
 writeFileSync(join(root,'../logs/body'+sent),init.body,{flag:'wx',mode:0o600})
 ++sent
 return stream(calls[sent-1],'模拟回答'+sent)
}
let app
try{
 const {runProfile}=await pkg('dsh/profile-boot'),{loadLayeredEnv}=await pkg('dsh-app-boot')
 const patch=join(root,'../state/override.yml')
 const asset=file=>JSON.stringify(pathToFileURL(join(h,'trading',file)).href)
 writeFileSync(patch,readFileSync(join(h,'trading/trading.patch.yml'),'utf8').replace("'__MARKET_PLUGIN_URL__'",asset('trading-tools.mjs')).replace('./brand/lib/index.js',asset('brand/lib/index.js')))
 app=await runProfile({environment:loadLayeredEnv('dsh'),profile:'web',patchFiles:[patch],args:['--host','127.0.0.1','--port','0','--no-open']})
 const {ctx}=app
 await ctx.get('loader')?.await()
 const {defineTool}=await pkg('dsh-tools')
 let extra=false
 await ctx.plugin({name:'negative-control',inject:['tools'],apply(global){
  global.tools.register(defineTool({name:'synthetic_global_probe',host:'independent',description:'forbidden',parameters:{},isConcurrencySafe:()=>true,output:{schema:{type:'object',additionalProperties:false,properties:{}},render:()=>[]},execute:()=>({})}))
  extra=true
 }})
 const workspace=await ctx.get('workspaceRegistry').initializeDefault(async()=>process.cwd())
 const ctl=ctx.get('sessionController')
 await ctx.get('credentials').set('DEEPSEEK_API_KEY','offline-only-test')
 const {sessionId}=await ctl.create({workspaceId:workspace.id,sessionId:randomUUID()})
 await ctl.selectModel({sessionId,provider:'deepseek-official',model})
 for(const [phase,text,last] of [['off','茅台现在多少钱',2],['on','同花顺已连接，请继续',4],['removed','现在还能用吗',5]]){
  writeFileSync(join(root,'../state/action'),phase)
  if(phase!=='off'&&existsSync(join(root,'../bridge'))){
    for(let i=0;i<120&&!existsSync(join(root,'../state/confirmed-'+phase));i++)await wait(100)
    assert(existsSync(join(root,'../state/confirmed-'+phase)))
  }
  await wait(400) // includes one complete Broker notification interval before the user's prompt
  await ctl.prompt({requestId:randomUUID(),sessionId,mode:'queue',content:[{type:'text',text}]},AbortSignal.timeout(9000))
  let done=false
  for(let i=0;i<100;i++){
   await wait(100)
   const events=JSON.stringify(await ctl.events({address:{kind:'session',sessionId},maxMessages:60},AbortSignal.timeout(2000)))
   if(events.includes('模拟回答'+last)){done=true;break}
  }
  console.log('flow',phase,seen.map(n=>n.length),done)
  assert(done&&sent===last&&extra)
 }
 const {baseTools,toolsFor}=await import(join(h,'trading/source-registry.mjs'))
 for(const [i,names] of seen.entries()){
  assert.equal(names.length,counts[i])
  assert.deepEqual([...names].sort(),[...baseTools,...counts[i]===36?toolsFor.ths:[]].sort())
 }
 for(const [i,text] of [[1,'已在右侧打开'],[2,'数据源变化：同花顺已连接'],[3,'600519.SH'],[4,'数据源变化：同花顺已断开']])
    assert(readFileSync(join(root,'../logs/body'+i),'utf8').includes(text),'missing check '+i)
 writeFileSync(join(root,'../state/completed'),'1')
} finally {if(app)await app.shutdown.shutdown(0)}
