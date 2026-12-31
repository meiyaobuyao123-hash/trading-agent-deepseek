// Actual packaged definitions, host-provided inputs and synthetic anonymous pipes only.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
const require=createRequire(join(process.cwd(),'desktop-entry.mjs'));
const pkg=id=>import(require.resolve('@deepseek-ai/'+id));
const {createScope}=await pkg('dsh-scope');
const {ToolArgsError}=await pkg('dsh-tools');
const {ctx}=createScope({plugin:()=>({ctx:{extend:keys=>keys}})},{});
const tools=new Map();
let outage=false;
const register=t=>{assert(!tools.has(t.name));tools.set(t.name,t)};
const respond=x=>{if(outage)throw Error('synthetic outage');return x};
Object.assign(ctx,{
 tools:{register,include:registry=>registry.getAll().forEach(register)},
 effect:f=>f(),on(){},systemPrompt:{getSectionOrder:()=>1,section(){}},agents:{list:()=>[]},
 userQuestions:{ask:async()=>respond({answers:[{id:'q',selected:[],custom:'synthetic'}]})},
 web:{
  search:async()=>respond({content:'synthetic',sources:[],truncated:false}),
  fetch:async({url})=>respond({url,statusCode:200,body:{kind:'text',content:'synthetic'},truncated:false})
 }
});
const market=await import(join(process.cwd(),'trading/trading-tools.mjs'));
const keep=setInterval(()=>{},1000);
await market.apply(ctx);
(await pkg('dsh-tool-ask-user')).apply(ctx,{mode:'default'});
const web=await pkg('dsh-tool-web');
web.applyWebSearchTool(ctx,10,5,512,60000,()=>true);
web.applyWebFetchTool(ctx,30000,8192);
const expected=JSON.parse(readFileSync(new URL('./previous-release.json',import.meta.url))).tools;
assert.equal(expected.length,39);
expected.push("market_search","market_rank","market_positioning","market_options","market_session");
expected.push('data_sources');
expected.sort();
assert.deepEqual([...tools.keys()].sort(),expected);
assert.equal(expected.length,45);
const exec={signal:AbortSignal.timeout(15000),callId:'call',agent:{session:{id:'synthetic',inheritedEventCount:0,requestContext:()=>({}),readEvents:async()=>[{type:'user/message',data:{source:{kind:'user'},content:'模拟测试'}}]}}};
const args={underlying:'BTC',symbol:'BTC',metric:'price',compare:'above',conditions:[{metric:'price',compare:'above',value:101}],action:'alert',
 draftId:'D1',strategyId:'S1',changes:{amount:20},cohortId:1,coin:'BTC',address:'0x'+'1'.repeat(40),query:'腾讯',codes:['600000.SH'],code:'600000.SH',
 direction:'long',basis:'合成判断',id:'J1',kind:'flash',coins:['BTC'],interval:'1h',questions:[{id:'q',question:'继续？'}],
 queries:['synthetic'],url:'https://example.com/'};
try{
 for(const name of expected){
  const t=tools.get(name);
  const data={...args,...name==='data_sources'?{action:'request',source:'ths'}:{},...name.startsWith('sec_')?{codes:['HK.00700'],code:'HK.00700'}:{}};
  const input=Object.fromEntries((t.parameters.required??[]).map(k=>[k,data[k]]));
  // The status action has no source. A request needs the optional source argument.
  if(name==='data_sources')input.source='ths';
  try{
   outage=false;
   const good=await t.execute(input,exec);
   if(name==='data_sources')assert.deepEqual(good,{source:'ths',status:'pending',card:'已在右侧打开'});
   else assert(JSON.stringify(good).includes('synthetic'));
   assert(t.output.render(input,good).length);
   await assert.rejects(t.execute([],exec),ToolArgsError);
   outage=true;
   if(['web_search','web_fetch','ask_user_question'].includes(name))await assert.rejects(t.execute(input,exec),/synthetic outage/);
   else {
    const bad=await t.execute(input,exec);
    assert(name==='data_sources'?bad.error==='数据源服务暂时不可用':bad.error==='synthetic outage'||(bad.ok===false&&bad.state==='服务中断'));
   }
   console.log(name,'PASS 3');
  }catch(e){console.log(name,'FAIL',e.name,e.code??'-',e.violations?.map(x=>x.path));process.exitCode=1}
 }
}finally{clearInterval(keep)}
