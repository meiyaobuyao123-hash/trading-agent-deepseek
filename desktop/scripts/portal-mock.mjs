// Isolated dual-client runs only. No live provider traffic, even on fallback.
import {createHash} from 'node:crypto';
import net from 'node:net';
import tls from 'node:tls';
import dgram from 'node:dgram';
import {syncBuiltinESMExports} from 'node:module';
import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
if(!/\.deepseek\.test\/run-[a-f0-9]{32}\/workspace$/.test(process.cwd()))process.exit(64);
const signal=(name,value)=>writeFileSync(join(process.cwd(),'../runtime',name),JSON.stringify(value));
// Check descriptor identity rather than just fd numbers, which node may recycle.
import {fstatSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {createRequire} from 'node:module';
const endpoints=[3,4,5,6].map(fd=>{const st=fstatSync(fd);if(!st.isFIFO())process.exit(64);return [st.dev,st.ino]});
const checkPipe=`const {fstatSync}=require('node:fs');
let safe=true;
for(let fd=3;fd<128;fd++){
 try{
   let st=fstatSync(fd);
   if(st.isFIFO()&&${JSON.stringify(endpoints)}.some(([dev,ino])=>dev===st.dev&&ino===st.ino))safe=false;
 }catch{}
}
process.stdout.write(safe?'isolated':'inherited');`;
const normal=spawnSync(process.execPath,['-e',checkPipe],{encoding:'utf8',timeout:5000,env:{}});
if(normal.status!==0||normal.stdout!=='isolated')process.exit(65);
const pty=createRequire(process.argv[1])('node-pty').spawn(process.execPath,['-e',checkPipe],{cwd:process.cwd(),env:{PATH:'/usr/bin:/bin'}});
let output='';
pty.onData(chunk=>output+=chunk);
pty.onExit(({exitCode,signal:exitSignal})=>{
  const result=output.trim();
  // Only record exit status and the known probe verdict, never terminal contents.
  signal('pipe-status.json',{exitCode,signal:exitSignal??null,
    verdict:result==='isolated'?'isolated':result==='inherited'?'inherited':result?'unexpected':'empty'});
  signal('pipe-check.json',{child:true,pty:exitCode===0&&result==='isolated'});
});
function blocked(){signal('unexpected-egress',true);throw Error('no upstream')}
net.Socket.prototype.connect=blocked;tls.connect=blocked;dgram.Socket.prototype.send=blocked;
syncBuiltinESMExports();
process.env.DEEPSEEK_API_KEY='offline-only-portal-no-value';
const model='deepseek-v4-pro',answer='双端同步验收通过';
const routes={chat:0,title:0,models:0};
function track(kind){
  routes[kind]++;
  signal('synthetic-routes.json',routes);
}
globalThis.fetch=async(input,init={})=>{
  const url=new URL(input.url??input);
  if(url.origin!=='https://api.deepseek.com')return blocked();
  if(url.pathname.endsWith('/messages')){
    const body=JSON.parse(init.body);
    if(Object.keys(body).some(k=>/session[_-]?log|telemetry|otel|traces/i.test(k)))return blocked();
    if(body.tools?.length){
      track('chat');
      signal('roster.json',body.tools.map(t=>t.name).sort());
    }else if(JSON.stringify(body.system).includes('Create a concise title'))track('title');
    else return blocked();
    // A resumed session includes earlier answers. Only validate this user turn.
    const turns=body.messages;
    const prompt=turns.findLastIndex(m=>m.role==='user'&&JSON.stringify(m.content).match(/客户端行情验收|双端同步验收/));
    const transcript=JSON.stringify(turns.slice(Math.max(0,prompt)));
    const desktop=transcript.includes('客户端行情验收');
    const requested=desktop||transcript.includes('双端同步验收');
    if(requested&&body.tools?.length){
      // Compare the whole model-facing contract. Retain only hashes and checks.
      const digest=data=>createHash('sha256').update(data).digest('hex');
      const tools=JSON.stringify(body.tools);
      const system=JSON.stringify(body.system??[]);
      const described=s=>Object.values(s?.properties??{}).every(p=>p.description?.trim()&&described(p)&&described(p.items));
      const custom=body.tools.filter(t=>!['web_fetch','web_search','ask_user_question'].includes(t.name));
      const clean=!/(?:[?&](?:token|auth|access_token)=|authorization:\s*bearer|cookie:|0x[a-f\d]{40}\b|sk-[a-z0-9_-]{16,}|offline-only-portal-no-value)/i.test(JSON.stringify(body));
      const framework=!/你叫 MoneyAgent|先用行情工具。工具失败|个人交易研究助手|用户要求方向性判断时/.test(system);
      signal(desktop?'audit-mac.json':'audit-web.json',{tools:digest(tools),system:digest(system),systemChars:[...(typeof body.system==='string'?body.system:body.system.map(b=>b.text).join(''))].length,chars:Array.from(tools).length,
        declared:custom.every(t=>described(t.input_schema)&&t.description?.trim()),clean,framework});
    }
    const hasPublic=transcript.includes('tool_result')&&transcript.includes('hyperliquid')&&transcript.includes('change24hPct');
    const hasCn=transcript.includes('1234.56')&&transcript.includes('同花顺')&&transcript.lastIndexOf('tool_result')>transcript.lastIndexOf(desktop?'客户端行情验收':'双端同步验收');
    const completed=hasCn&&transcript.includes('draftId')&&transcript.includes('待确认');
    const message={id:'msg_test',type:'message',role:'assistant',content:[],model,
      stop_reason:null,stop_sequence:null,usage:{input_tokens:10,output_tokens:1,cache_read_input_tokens:0,cache_creation_input_tokens:0}};
    const tool=requested&&!completed;
    if(completed)signal(desktop?'ths-mac.json':'ths-web.json',{source:transcript.includes('同花顺'),price:transcript.includes('1234.56'),pct:transcript.includes('1.735669')});
    if(completed)signal(desktop?'desktop-reply.json':'market-reply.json',{price:transcript.includes(desktop?'3000':'50000'),source:transcript.includes('hyperliquid'),
      units:/"ratePct":"0\.01"/.test(transcript.replaceAll('\\','')) && transcript.includes('change24hPct'),
      zoned:/\d\d:\d\d:\d\d(?:\.\d+)?[+-]\d\d:\d\d/.test(transcript)});
    const events=tool?[
      {type:'message_start',message},
      {type:'content_block_start',index:0,content_block:{type:'tool_use',id:hasCn?'toolu_alert':hasPublic?'toolu_cn':'toolu_quote',name:hasCn?'draft_alert':hasPublic?'cn_quote':'market_overview',input:{}}},
      {type:'content_block_delta',index:0,delta:{type:'input_json_delta',partial_json:JSON.stringify(hasCn?{symbol:desktop?'ETH':'BTC',metric:'price',compare:'above',value:desktop?4000:60000}:hasPublic?{codes:['600519.SH']}:{coins:[desktop?'ETH':'BTC']})}},
      {type:'content_block_stop',index:0},
      {type:'message_delta',delta:{stop_reason:'tool_use',stop_sequence:null},usage:{output_tokens:9}},
      {type:'message_stop'}]:[{type:'message_start',message},
      {type:'content_block_start',index:0,content_block:{type:'text',text:''}},
      {type:'content_block_delta',index:0,delta:{type:'text_delta',text:answer}},
      {type:'content_block_stop',index:0},
      {type:'message_delta',delta:{stop_reason:'end_turn',stop_sequence:null},usage:{output_tokens:5}},
      {type:'message_stop'}];
    return new Response(events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join(''),
      {headers:{'content-type':'text/event-stream'}});
  }
  if(/\/models\/?$/.test(url.pathname))return track('models'),Response.json({object:'list',data:[{id:model,type:'model',object:'model',display_name:model,api_capabilities:{anthropic_messages:{}},context_window:1048576,max_output_tokens:8192}]});
  return blocked();
};
