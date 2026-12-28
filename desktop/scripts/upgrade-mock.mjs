// Executed as an in-memory module by test-upgrade.py with the real sandbox.
// No external listener or model endpoint. Never persist an HTTP message.
import {createRequire, syncBuiltinESMExports, registerHooks} from 'node:module';
import {writeFileSync, readFileSync, existsSync, realpathSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {pathToFileURL} from 'node:url';
import {randomUUID,createHash} from 'node:crypto';
import {setTimeout as sleep} from 'node:timers/promises';
import net from 'node:net';
import dgram from 'node:dgram';
import tls from 'node:tls';

const [entry, phase]=process.argv.slice(1);
const root=dirname(process.cwd());
const state=join(root,'state');
if (!/\.deepseek\.test\/run-[a-f0-9]{32}\/network-boundary\/packaged\/tmp\/(fresh|roundtrip|roundtrip22|prior|v041)$/.test(root)
  || realpathSync(root)!==root || process.env.DSH_HOME!==join(root,'harness')
  || !['fresh','seed','upgrade','rollback'].includes(phase)) process.exit(64);
const prior=root.endsWith('/prior')||root.endsWith('/v041');
const upgraded=['fresh','upgrade'].includes(phase);
// 0.10.0 also uses Harness 0.4 for seed and restored sessions. Keep the old roster on these two legs.
const modern=upgraded||root.endsWith('/prior');
const product=prior||['upgrade','fresh'].includes(phase)||root.endsWith('/roundtrip22');
const result = {stage:'start',fail:[],tools:[],egress:[],uploads:0,active:[],reply:false};
const save=()=>writeFileSync(join(state,phase+'.json'),JSON.stringify(result),{mode:0o600});
const verify=(ok,name)=>{if(!ok)result.fail.push(name);save()};
const stage=name=>{result.stage=name;save()};
const safety=(name)=>{result.egress.push(name);save();throw Error('unexpected outbound')};
process.on('exit',save);
net.Socket.prototype.connect=()=>safety('socket');
tls.connect=()=>safety('tls');
dgram.Socket.prototype.send=()=>safety('datagram');
syncBuiltinESMExports();
const guarded=new Set(['dsh-cua','dsh-cua-macos','dsh-computer-use','dsh-mcp-manager','dsh-session-telemetry-otel','dsh-session-log-deepseek','dsh-host-product-telemetry-otel','dsh-client-product-analytics']);
if(product)registerHooks({load(url,context,next){
  const pkg=url.split('/node_modules/@deepseek-ai/')[1]?.split('/')[0];
  if(guarded.has(pkg)&&!result.active.includes(pkg)){result.active.push(pkg);save()}
  return next(url,context);
}});
const model='deepseek-v4-pro';
const answer='OFFLINE-REPLY-'+phase;
const prompt='ISOLATED-ROUNDTRIP-'+phase;
const fixtureKey='offline-only-15-no-value';
const negative=[['read',{}],['present',{}],['market_candles',{interval:'2h',coin:'ETH'}],['cn_limit_up',{pool:'zt'}],['draft_grid',{symbol:'BTC',spacing:'x'}]];
let sent=0,compressing=false;
const testPage='https://fixture.invalid/isolated-page';
result.routes={chat:0,titles:0,models:0,compact:0,search:0,fetch:0};
function stream(bad,text=answer){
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
globalThis.fetch=async (input,init={})=>{
  const u=new URL(input.url??input);
  if(result.stage==='web-search'&&u.href==='https://api.deepseek.com/v1/tools/search'&&
    init.method==='POST'&&JSON.parse(init.body).query==='isolated request test'){
    result.routes.search++;
    return Response.json({results:[{title:'fixture',url:testPage,snippet:'offline',date:null}]});
  }
  if (u.pathname.endsWith('/messages')) {
    const body=JSON.parse(init.body);
    if(result.stage==='web-search'&&body.tools?.[0]?.type==='web_search_20250305'){
      result.routes.search++;
      return Response.json({content:[{type:'web_search_tool_result',content:[
        {type:'web_search_result',title:'fixture',url:testPage,snippet:'offline'}]}]});
    }
    if(modern&&JSON.stringify(body.system).includes('Create a concise title')){
      result.routes.titles++;
      return stream(null,'synthetic title');
    }
    if(compressing){
      result.routes.compact++;
      return stream(null,'A brief synthetic summary of the prior request.');
    }
    if(modern&&!body.tools?.length)return safety('unexpected-auxiliary');
    result.routes.chat++;
    if(phase==='fresh'){
      result.turns=(result.turns??0)+1;
      if(sent>0)result.observed=body.messages.at(-1)?.content?.[0]?.type??'other';
      save();
    }
    if (Object.keys(body).some(k=>/session[_-]?log|telemetry|otel|traces/i.test(k))) result.uploads++;
    if (JSON.stringify(body.messages).includes(prompt) && (body.tools?.length || !result.tools.length)) {
      const headers=new Headers(init.headers);
      result.auth=headers.get('x-api-key')===fixtureKey || headers.get('authorization')==='Bearer '+fixtureKey;
      result.tools=(body.tools??[]).map(tool=>tool.name).sort();
      if(body.tools?.length && !result.fingerprint){
        const sha=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
        const system=typeof body.system==='string'?body.system:body.system.map(v=>v.text).join('');
        result.fingerprint={systemChars:[...system].length,trimmed:[...system.trim()].length,system:sha(body.system),tools:sha(body.tools),common:sha(body.tools.filter(t=>!t.name.startsWith('market_')&&!t.name.startsWith('sec_')&&!['journal_add','draft_alert'].includes(t.name)))};
      }
      result.received=true;
      if(phase==='fresh'&&body.tools?.length){
        // Record lengths only. Compare compact JSON with the same list using
        // one space after every structural comma and colon, never inside strings.
        if(!result.contract){
          const chars=obj=>Array.from(JSON.stringify(obj)).length;
          const separators=obj=>{
            if(!obj||typeof obj!=='object')return 0;
            const values=Object.values(obj);
            return Math.max(values.length-1,0)+(Array.isArray(obj)?0:values.length)
              +values.reduce((n,v)=>n+separators(v),0);
          };
          const list=body.tools;
          const builtin=list.filter(v=>['web_fetch','web_search','ask_user_question'].includes(v.name));
          result.contract={count:list.length,compact:chars(list),spaced:chars(list)+separators(list),
            builtin:chars(builtin),descriptions:list.reduce((n,t)=>n+Array.from(t.description??'').length,0),
            schemas:list.reduce((n,t)=>n+chars(t.input_schema??null),0)};
        }
        if(sent>0){
          const reply=body.messages.flatMap(m=>Array.isArray(m.content)?m.content:[]).find(b=>b.type==='tool_result'&&b.tool_use_id==='toolu_negative_'+sent);
          const rejected=reply&&Boolean(reply.is_error||/invalid|unknown|not found|unavailable|not available|not exist|unsupported|参数|不存在|找不到/i.test(JSON.stringify(reply.content)));
          verify(rejected,'invalid-'+sent);
          result.rejections=(result.rejections??0)+Number(!!rejected);
        }
        if(sent<negative.length){
          result.invoked=negative[sent][0];save();
          return stream(negative[sent++]);
        }
      }
    }
    save();
    return stream();
  }
  if (/\/models\/?$/.test(u.pathname) && (init.method??'GET')==='GET')
    return result.routes.models++,Response.json({object:'list',data:[{id:model,type:'model',object:'model',display_name:model,api_capabilities:{anthropic_messages:{}},context_window:1048576,max_output_tokens:8192}]});
  return safety(/log|report|telemetry|trace|metrics/i.test(u.pathname)?'telemetry':'other-fetch');
};

const r=createRequire(entry);
const pkg=name=>import(pathToFileURL(r.resolve('@deepseek-ai/'+name)));
const {runProfile}=await pkg('dsh/profile-boot');
const {loadLayeredEnv}=await pkg('dsh-app-boot');
let app;
try{
  stage('boot');
  const market=prior||['fresh','upgrade'].includes(phase);
  let template=join(dirname(entry),'trading/trading.patch.yml');
  if(market){
    const root=dirname(template);
    let src=readFileSync(template,'utf8').replace('__MARKET_PLUGIN_URL__',pathToFileURL(join(root,'trading-tools.mjs')).href)
      .replace('./brand/lib/index.js',JSON.stringify(pathToFileURL(join(root,'brand/lib/index.js')).href));
    template=join(state,phase+'-trading.yml');
    writeFileSync(template,src,{flag:'wx',mode:0o600});
  }
  app=await runProfile({environment:loadLayeredEnv('dsh'),profile:'web',
    patchFiles:product?[template]:[],
    args:['--host','127.0.0.1','--port','0','--no-open']});
  const {ctx}=app;
  await ctx.get('loader')?.await();
  if(phase==='fresh'){
    // Install at the root after profile loading so a disabled optional
    // profile entry cannot turn this negative control into a false positive.
    stage('global-registration');
    const {defineTool}=await pkg('dsh-tools');
    await ctx.plugin({name:'global-tools-probe',inject:['tools'],apply(global){
      global.tools.register(defineTool({name:'synthetic_global_probe',host:'independent',
        description:'Offline canary',parameters:{},isConcurrencySafe:()=>true,
        output:{schema:{type:'object',additionalProperties:false,properties:{}},render:()=>[]},execute:()=>({})}));
      result.globalProbe=true;
    }});
    for(let i=0;i<50&&!result.globalProbe;i++)await sleep(20);
    verify(result.globalProbe,'register-global-tool');
  }
  stage('workspace');
  const workspace=await ctx.get('workspaceRegistry').initializeDefault(async()=>process.cwd());
  const dir=modern?await ctx.get('workspaceRegistry').environments.mainDirectory(workspace.defaultEnvironmentId):workspace.path;
  if(dir!==process.cwd())safety('workspace-mismatch');
  const ctl=ctx.get('sessionController');
  if(product){
    const presets=ctx.get('agentPresets');
    result.presets=(await presets.list()).map(x=>x.id);
    verify(result.presets.join(',')==='trading'&&presets.defaultId==='trading','preset');
  }
  const readPage=modern ? ctl.events.bind(ctl) : ctl.page.bind(ctl);
  const page=async id=>JSON.stringify(await readPage({address:{kind:'session',sessionId:id},maxMessages:50},AbortSignal.timeout(4000)));
  for(const prev of phase==='upgrade'?['seed']:phase==='rollback'?['seed']:[]){
    stage('read-'+prev);
    try{
      const text=await page(readFileSync(join(state,prev+'.id'),'utf8'));
      result['read_'+prev]=text.includes('ISOLATED-ROUNDTRIP-'+prev)&&text.includes('OFFLINE-REPLY-'+prev);
      verify(result['read_'+prev],'read-'+prev);
    }catch{verify(false,'read-'+prev)}
  }
  {
    stage('synthetic-auth');
    const credentials=ctx.get('credentials');
    if (phase==='seed'||phase==='fresh')await credentials.set('DEEPSEEK_API_KEY',fixtureKey);
    verify((await credentials.describe('DEEPSEEK_API_KEY')).configured,'auth-present');
    stage('create');
    const {sessionId}=(prior&&phase==='upgrade')||phase==='rollback'?{sessionId:readFileSync(join(state,'seed.id'),'utf8')}:await ctl.create({workspaceId:workspace.id,sessionId:randomUUID()});
    writeFileSync(join(state,phase+'.id'),sessionId,{flag:'wx',mode:0o600});
    stage('select-model');
    await ctl.selectModel({sessionId,provider:'deepseek-official',model});
    stage('prompt');
    await ctl.prompt({requestId:randomUUID(),sessionId,mode:'queue',content:[{type:'text',text:prompt}]},AbortSignal.timeout(10000));
    stage('reply');
    for(let i=0;i<80;i++){
      await sleep(200);
      const text=await page(sessionId);
      if(text.includes(answer)&&text.includes(prompt)&&(phase!=='fresh'||result.rejections===negative.length)){result.reply=true;break}
    }
    verify(result.received&&result.auth,'synthetic-auth');
    verify(result.reply,'reply');
    if(phase==='upgrade') verify((await page(sessionId)).includes('OFFLINE-REPLY-upgrade'),'read-upgrade');
    if(phase==='rollback') verify((await page(sessionId)).includes('OFFLINE-REPLY-seed'),'resume-seed');
    if(modern){
      stage('sidebar-search');
      const search=ctx.get('sessionSearch');
      let hit=false;
      for(let i=0;i<40&&!hit;i++){
        const page=await search.search({query:prompt});
        hit=page.items.some(row=>row.sessionId===sessionId);
        if(!hit) await sleep(250);
      }
      result.sidebar=hit;
      verify(hit,'sidebar-search');
      verify(!result.tools.some(t=>t.includes('session_search')||t.includes('session_event_search')),'model-search');
    }
    if(phase==='fresh')verify(result.rejections===negative.length,'negative-count');
    if(product)verify(result.tools.join(',')===(prior&&!upgraded?process.env.TEST_PRIOR_TOOLS:market?'account_overview,ask_user_question,cn_candles,cn_dragon_tiger,cn_fundamentals,cn_limit_up,cn_news,cn_quote,cn_screen,cn_search,draft_alert,draft_dca,draft_discard,draft_grid,draft_order,draft_recurring,draft_rule,draft_update,ht_cohort_history,ht_cohort_now,ht_coin_positions,ht_wallet,journal_add,journal_close,journal_list,market_candles,market_funding_history,market_options,market_orderbook,market_overview,market_positioning,market_rank,market_search,market_session,sec_candles,sec_market,sec_quote,sec_search,strategy_change,strategy_pause,strategy_status,strategy_stop,web_fetch,web_search':'ask_user_question,web_fetch,web_search'),'tool-roster');
  }
  await sleep(1300);
  if (phase==='fresh'){
    stage('web-search');
    const web=ctx.get('web');
    const hits=await web.search({query:'isolated request test'},AbortSignal.timeout(4000));
    verify(hits.sources[0]?.url===testPage&&result.routes.search===1,'search-provider');
    stage('web-fetch');
    // The official HTTP reader imports undici.fetch, not globalThis.fetch.
    const {MockAgent,setGlobalDispatcher,getGlobalDispatcher}=r('undici');
    const previous=getGlobalDispatcher(),offline=new MockAgent();
    offline.disableNetConnect();
    offline.get('https://fixture.invalid').intercept({method:'GET',path:'/isolated-page'}).reply(200,()=>{
      result.routes.fetch++;
      return 'synthetic-site-only';
    },{headers:{'content-type':'text/plain'}});
    setGlobalDispatcher(offline);
    try{
      const fetched=await web.fetch({url:testPage},AbortSignal.timeout(4000));
      offline.assertNoPendingInterceptors();
      verify(fetched.body.content==='synthetic-site-only'&&result.routes.fetch===1,'fetch-provider');
    }finally{
      setGlobalDispatcher(previous);
      await offline.close();
    }
    stage('compaction');
    const sid=readFileSync(join(state,'fresh.id'),'utf8');
    const agent=ctx.get('agents').get(sid);
    compressing=true;
    // compaction belongs to a Cordis isolate. Invoke its registered command
    // in the receiving Agent, just like an explicit /compact in this session.
    stage('manual-command');
    const compact=await agent.ctx.get('commands').execute(agent,'/compact',[],AbortSignal.timeout(18000));
    compressing=false;
    result.shadowed=Number(compact?.result.text?.match(/^Compacted (\d+) history items/)?.[1]??0);
    result.maintenance=compact?.result.kind??'absent';
    verify(result.maintenance==='success' && result.shadowed>0 &&
      compact.result.sourceEventSeq!=null && result.routes.compact>0,'manual-compact');
  }
  if (phase==='upgrade')verify(!existsSync(join(state,'mcp-started')),'mcp-block');
  stage('complete');
}catch(error){
  result.errorSite=(error.stack??'').match(/(?:eval\d*\]?|[a-zA-Z-]+\.js):\d+:\d+/)?.[0];
  result.error=String(error?.name??'Error').replace(/[^A-Za-z]/g,'').slice(0,36);
  if (/^[a-z-]+\/[a-z-]+$/.test(error?.code))result.kind=error.code;
  result.fail.push(result.stage);save();
}finally{
  if(app)await app.shutdown.shutdown(0);
}
