import test,{after} from 'node:test';
import {Session} from 'node:inspector/promises';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {EventEmitter} from 'node:events';
// Track the two VM scripts only, without opening any inspector port.
const profiler=new Session();profiler.connect();
await profiler.post('Profiler.enable');
await profiler.post('Profiler.startPreciseCoverage',{callCount:true,detailed:true});
const bundles=new Map();
const bundle=async name=>{
 const file=resolve('.build','vm-'+name+'.js');
 const {outputFiles}=await build({entryPoints:['web/'+name],bundle:true,write:false,platform:'node',format:'cjs',
   define:{'import.meta.url':JSON.stringify('file:///synthetic/')},external:['../frontend/shared'],outfile:file,sourcemap:'external'});
 const code=outputFiles.find(x=>x.path.endsWith('.js')).text;
 bundles.set(file,{code,sourceMap:JSON.parse(outputFiles.find(x=>x.path.endsWith('.map')).text)});
 return code;
};
after(async()=>{
 const {result}=await profiler.post('Profiler.takePreciseCoverage');
 await profiler.post('Profiler.stopPreciseCoverage');profiler.disconnect();
 const core=createRequire(new URL('../../../trading-core/package.json',import.meta.url));
 const v8=createRequire(core.resolve('@vitest/coverage-v8'));
 const {convert}=v8('ast-v8-to-istanbul');
 const all=v8('@vitest/istanbul-lib-coverage').createCoverageMap({});
 for(const [file,{code,sourceMap}] of bundles){
   for(const script of result.filter(s=>s.url===file||s.url===pathToFileURL(file).href)){
     all.merge(await convert({code,sourceMap,ast:core('acorn').parse(code,{ecmaVersion:'latest',locations:true,ranges:true}),
        coverage:{...script,url:pathToFileURL(file).href},wrapperLength:0}));
   }
 }
 assert.equal(all.files().length,2);
 for(const f of all.files()){
   const summary=all.fileCoverageFor(f).toSummary();
   console.log(f.split('/').at(-1),summary.lines,summary.branches);
 }
 const cov=all.getCoverageSummary();
 console.log('web total',cov.lines,cov.branches);
 assert.ok(cov.lines.pct>=90&&cov.branches.pct>=85);
});
const browser=await bundle('browser.ts'),server=await bundle('server.mjs');
async function simulate(events,token=true,code='') {
  const state={token,delays:[],requests:[],frame:{setAttribute(k,v){this[k]=v}},controls:{button:{},h2:{},p:{}},unmounted:0};
  let finish;
  const finished=new Promise(resolve=>finish=resolve);
  runInNewContext(browser,{
    require:()=>({mount:(call,portal,actions)=>{
      state.rpc=Promise.all([call({method:'view'}),portal.open(),portal.status(),portal.handoff({replace:'abc'}),portal.handoff({}),portal.ths('thsStatus')]);
      actions.openGuide('https://example.invalid/');
      return ()=>state.unmounted++;
    }}),location:{hash:'#'+code,reload(){state.reload=true}},history:{replaceState(){state.cleared=true}},
    document:{getElementById:()=>({querySelector:n=>state.controls[n],set hidden(v){if(!v)finish()}}),createElement:()=>state.frame},
    localStorage:{getItem:()=>state.token,removeItem:()=>state.token=false,setItem:(_,t)=>state.token=t},
    window:{open(){state.recorded=true},addEventListener(n,fn){state.show=fn},dispatchEvent(e){(state.updates??=[]).push(e.detail||e.type)}},Headers,TextDecoderStream,Event,CustomEvent,
    setTimeout:(fn,ms)=>{state.delays.push(ms);queueMicrotask(fn)},
    fetch:async url=>{
      if(url.endsWith('login'))return Response.json({token:'synthetic'});
      if(url.endsWith('action')||url.endsWith('trading'))return Response.json({result:true});
      state.requests.push(url);
      if(url.endsWith('bootstrap'))return Response.json({agent:'about:blank'});
      const next=events.shift();
      if(!next)throw Error();
      return typeof next==='number'?new Response(null,{status:next}):new Response(next);
    }
  },{filename:resolve('.build/vm-browser.ts.js')});
  await finished;await state.rpc;return state;
}
test('没有令牌时不连接',async()=>assert.deepEqual((await simulate([],false)).requests,[]));
test('401 立即退出',async()=>{
 const s=await simulate([401]);assert.deepEqual(s.delays,[]);assert.equal(s.unmounted,1);assert.equal(s.token,false);
 assert.match(s.controls.h2.textContent,/客户端打开/);
});
test('断流后只重连五次，每隔一秒',async()=>{
 const s=await simulate([]);assert.deepEqual(s.delays,Array(5).fill(1000));assert.equal(s.requests.length,7);
 assert.match(s.controls.h2.textContent,/已停止/);
});
test('心跳恢复后重置预算，弹出窗口与复制权限保留',async()=>{
 const s=await simulate([500,502,503,'alive\n']);assert.equal(s.delays.length,8);
 assert.match(s.frame.sandbox,/allow-popups allow-popups-to-escape-sandbox/);assert.equal(s.frame.allow,'clipboard-write');
});
test('片段登录、前后台事件、交接和回退恢复',async()=>{
 const s=await simulate(['update\nforeground\nbackground\n',401],false,'synthetic');
 assert.deepEqual(s.updates,['trading:updated','foreground','background']);
 assert.deepEqual(await s.rpc,[true,undefined,'ready',undefined,undefined,true]);
 assert.equal(s.recorded,true);assert.equal(s.cleared,true);s.show({persisted:true});assert.equal(s.reload,true);
});
const addr='127.0.0.1:3190';
let handle;
const stdin=new EventEmitter();
const contract=readFileSync('node_modules/@trading-agent/trading-core/packages/core/src/entrances.json');
runInNewContext(server,{Buffer,URL,setTimeout,clearTimeout,setInterval:()=>({unref(){}}),
 process:{argv:['node','server','3190','55555'],stdin,stdout:{write:line=>{
   const {id}=JSON.parse(line);stdin.emit('line',JSON.stringify({status:200,id,body:{}}));
 }}},require:n=>({
 'node:http':{createServer:(_,fn)=>{handle=fn;return {on(){},listen(){}}}},
 'node:readline':{createInterface:()=>stdin},'node:crypto':{randomUUID:()=>String(Math.random())},
 'node:fs':{readFileSync:()=>contract}
 })[n]},{filename:resolve('.build/vm-server.mjs.js')});
async function send(url,data,overrides={},headers={}){
 const res={setHeader(){},writeHead(n){this.code=n},end(){}};
 await handle({url,method:data?'POST':'GET',headers:{'content-type':'application/json',...headers},
  headersDistinct:{host:[addr],origin:['http://'+addr],authorization:['Bearer '+'a'.repeat(64)],...overrides},
  async *[Symbol.asyncIterator](){yield Buffer.from(JSON.stringify(data))}},res);return res.code;
}
for(const [name,status,...params] of [
 ['外壳静态文件',200,'/'],['重复授权头',401,'/api/bootstrap',null,{authorization:['one','two']}],
 ['非法站点',403,'/api/bootstrap',null,{}, {'sec-fetch-site':'cross-site'}],
 ['声明超大正文',413,'/api/action',{name:'openBrowser'},{},{'content-length':'16385'}],
 ['合法交接动作',200,'/api/action',{name:'connect'}],
 ['刷新',200,'/api/trading',{method:'refresh'}],['重复 Host',403,'/',null,{host:[addr,addr]}],
 ['跨来源',403,'/api/bootstrap',null,{origin:['https://example.invalid']}],['Cookie 不能代替授权',401,'/api/bootstrap',null,{authorization:[]},{cookie:'test'}],
 ['非白名单路由',404,'/api/query'],['网页不能保存',403,'/api/trading',{method:'save'}],['错误方法',405,'/api/trading'],
 ['同花顺状态',200,'/api/action',{name:'thsStatus'}],
 ['只通知宿主录入',200,'/api/action',{name:'thsPrompt'}],
 ['自检',200,'/api/action',{name:'thsCheck'}],
 ['由宿主确认删除',200,'/api/action',{name:'thsRemove'}],
 ['禁止读取',403,'/api/action',{name:'thsRead'}],
 ['禁止提交同花顺输入',403,'/api/action',{name:'thsPrompt',value:'dummy'}],
 ['禁止自带路径',403,'/api/action',{name:'thsCheck',entry:'x'}],
 ['任意操作',403,'/api/action',{name:'exec'}],['超长正文',413,'/api/action',{name:'a'.repeat(16384)}],
 ['正文类型',415,'/api/action',{}, {},{'content-type':'text/plain'}]
])test(name,async()=>assert.equal(await send(...params),status));

test('事件流背压清理和断开后释放容量',async()=>{
 const streams=[];
 async function subscribe(){
   const res=new EventEmitter();
   Object.assign(res,{setHeader(){},writeHead(n){this.code=n},end(){},write(line){this.last=line;return !this.full},
       destroy(){this.stopped=true;this.emit('close')}});
   await handle({method:'GET',url:'/api/events',headers:{},headersDistinct:{host:[addr],authorization:['Bearer '+'0'.repeat(64)]}},res);
   return res;
 }
 for(let i=0;i<32;i++){
    const stream=await subscribe();assert.equal(stream.code,200);
    assert.equal(stream.last,'update\n');streams.push(stream);
 }
 assert.equal((await subscribe()).code,503);
 streams[0].full=true;
 stdin.emit('line',JSON.stringify({event:'background'}));
 assert.equal(streams[0].stopped,true);assert.equal(streams[1].last,'background\n');
 const next=await subscribe();assert.equal(next.code,200);
 for(const res of [...streams,next])res.emit('close');
});
test('损坏 JSON 只拒绝当前请求，随后的刷新不受影响',async()=>{
  const res={setHeader(){},writeHead(n){this.code=n},end(){}};
  await handle({method:'POST',url:'/api/trading',headers:{'content-type':'application/json'},
    headersDistinct:{host:[addr],origin:['http://'+addr],authorization:['Bearer '+'b'.repeat(64)]},
    async *[Symbol.asyncIterator](){yield Buffer.from('{')}},res);
  assert.equal(res.code,400);
  assert.equal(await send('/api/trading',{method:'refresh'}),200);
});
test('首次登录无 Authorization 仍须经过宿主校验',async()=>{
  assert.equal(await send('/api/login',{code:'synthetic'},{authorization:[]}),200);
  assert.equal(await send('/api/login',{code:'synthetic'},{origin:[]}),403);
});
