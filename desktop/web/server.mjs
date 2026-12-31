// Only explicit static assets and a framed pipe to the host. No generic HTTP forwarding.
import http from 'node:http';
import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {randomUUID} from 'node:crypto';

const [port,agentPort]=process.argv.slice(2);
if(!['3090','3190'].includes(port)||!/^\d{1,5}$/.test(agentPort)||agentPort===port)process.exit(64);
const host='127.0.0.1:'+port, origin='http://'+host;
const read=file=>readFileSync(new URL(file,import.meta.url));
const contract=JSON.parse(read('entrances.json'));
const fonts=["chinese-simplified-wght-normal-1.woff2", "chinese-simplified-wght-normal-10.woff2", "chinese-simplified-wght-normal-11.woff2", "chinese-simplified-wght-normal-114.woff2", "chinese-simplified-wght-normal-115.woff2", "chinese-simplified-wght-normal-116.woff2", "chinese-simplified-wght-normal-12.woff2", "chinese-simplified-wght-normal-13.woff2", "chinese-simplified-wght-normal-14.woff2", "chinese-simplified-wght-normal-15.woff2", "chinese-simplified-wght-normal-16.woff2", "chinese-simplified-wght-normal-17.woff2", "chinese-simplified-wght-normal-18.woff2", "chinese-simplified-wght-normal-19.woff2", "chinese-simplified-wght-normal-2.woff2", "chinese-simplified-wght-normal-20.woff2", "chinese-simplified-wght-normal-21.woff2", "chinese-simplified-wght-normal-22.woff2", "chinese-simplified-wght-normal-23.woff2", "chinese-simplified-wght-normal-29.woff2", "chinese-simplified-wght-normal-3.woff2", "chinese-simplified-wght-normal-30.woff2", "chinese-simplified-wght-normal-31.woff2", "chinese-simplified-wght-normal-32.woff2", "chinese-simplified-wght-normal-33.woff2", "chinese-simplified-wght-normal-34.woff2", "chinese-simplified-wght-normal-35.woff2", "chinese-simplified-wght-normal-36.woff2", "chinese-simplified-wght-normal-37.woff2", "chinese-simplified-wght-normal-38.woff2", "chinese-simplified-wght-normal-39.woff2", "chinese-simplified-wght-normal-4.woff2", "chinese-simplified-wght-normal-40.woff2", "chinese-simplified-wght-normal-41.woff2", "chinese-simplified-wght-normal-42.woff2", "chinese-simplified-wght-normal-43.woff2", "chinese-simplified-wght-normal-44.woff2", "chinese-simplified-wght-normal-45.woff2", "chinese-simplified-wght-normal-46.woff2", "chinese-simplified-wght-normal-47.woff2", "chinese-simplified-wght-normal-48.woff2", "chinese-simplified-wght-normal-49.woff2", "chinese-simplified-wght-normal-5.woff2", "chinese-simplified-wght-normal-50.woff2", "chinese-simplified-wght-normal-51.woff2", "chinese-simplified-wght-normal-52.woff2", "chinese-simplified-wght-normal-53.woff2", "chinese-simplified-wght-normal-54.woff2", "chinese-simplified-wght-normal-55.woff2", "chinese-simplified-wght-normal-56.woff2", "chinese-simplified-wght-normal-57.woff2", "chinese-simplified-wght-normal-58.woff2", "chinese-simplified-wght-normal-59.woff2", "chinese-simplified-wght-normal-6.woff2", "chinese-simplified-wght-normal-60.woff2", "chinese-simplified-wght-normal-61.woff2", "chinese-simplified-wght-normal-62.woff2", "chinese-simplified-wght-normal-63.woff2", "chinese-simplified-wght-normal-64.woff2", "chinese-simplified-wght-normal-65.woff2", "chinese-simplified-wght-normal-66.woff2", "chinese-simplified-wght-normal-67.woff2", "chinese-simplified-wght-normal-68.woff2", "chinese-simplified-wght-normal-69.woff2", "chinese-simplified-wght-normal-7.woff2", "chinese-simplified-wght-normal-70.woff2", "chinese-simplified-wght-normal-71.woff2", "chinese-simplified-wght-normal-72.woff2", "chinese-simplified-wght-normal-73.woff2", "chinese-simplified-wght-normal-74.woff2", "chinese-simplified-wght-normal-75.woff2", "chinese-simplified-wght-normal-76.woff2", "chinese-simplified-wght-normal-77.woff2", "chinese-simplified-wght-normal-78.woff2", "chinese-simplified-wght-normal-79.woff2", "chinese-simplified-wght-normal-8.woff2", "chinese-simplified-wght-normal-80.woff2", "chinese-simplified-wght-normal-81.woff2", "chinese-simplified-wght-normal-82.woff2", "chinese-simplified-wght-normal-83.woff2", "chinese-simplified-wght-normal-84.woff2", "chinese-simplified-wght-normal-85.woff2", "chinese-simplified-wght-normal-86.woff2", "chinese-simplified-wght-normal-87.woff2", "chinese-simplified-wght-normal-88.woff2", "chinese-simplified-wght-normal-89.woff2", "chinese-simplified-wght-normal-9.woff2", "chinese-simplified-wght-normal-90.woff2", "chinese-simplified-wght-normal-91.woff2", "chinese-simplified-wght-normal-92.woff2", "chinese-simplified-wght-normal-93.woff2", "chinese-simplified-wght-normal-94.woff2", "chinese-simplified-wght-normal-95.woff2", "chinese-simplified-wght-normal-96.woff2", "chinese-simplified-wght-normal-97.woff2", "chinese-simplified-wght-normal-98.woff2", "chinese-simplified-wght-normal-99.woff2", "chinese-simplified-wght-normal.woff2", "cyrillic-wght-normal.woff2", "extra-wght-normal.woff2", "latin-ext-wght-normal.woff2", "latin-wght-normal.woff2", "vietnamese-wght-normal.woff2"].map(s=>'noto-sans-sc-'+s);
const files=new Map([
  ['/typography/v7.css',['text/css',read('typography/字体.css')]],
  ...fonts.map(name=>['/typography/files/'+name,['font/woff2',read('typography/files/'+name)]]),
  ['/', ['text/html; charset=utf-8', read('index.html')]],
  ['/browser.js',['application/javascript',read('browser.js')]],
  ['/style.css',['text/css',read('style.css')]],
  ...['Geist-Variable','GeistMono-Variable'].map(font=>['/fonts/'+font+'.woff2',['font/woff2',read('fonts/'+font+'.woff2')]])
]);
const streams=new Set(),pending=new Map();
function send(value){process.stdout.write(JSON.stringify(value)+'\n')}
function rpc(route,auth,data){
  const id=randomUUID();
  return new Promise(resolve=>{
    const timeout=setTimeout(()=>{pending.delete(id);resolve({status:504})},180_000);
    pending.set(id,reply=>{clearTimeout(timeout);resolve(reply)});
    send({id,route,auth,data});
  });
}
function broadcast(line){
  for(const res of streams)if(!res.write(line+'\n'))res.destroy();
}
const input=createInterface({input:process.stdin});
input.on('line',line=>{
  const reply=JSON.parse(line);
  if(['update','foreground','background'].includes(reply.event))return broadcast(reply.event);
  pending.get(reply.id)?.(reply);
  pending.delete(reply.id);
});
input.on('close',()=>process.exit(0));
setInterval(()=>broadcast('alive'),3000).unref();
const server=http.createServer({maxHeaderSize:16384,requestTimeout:15000,headersTimeout:10000},async(req,res)=>{
  const done=(status,body={})=>{
    res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(body));
  };
  res.setHeader('Referrer-Policy','no-referrer');
  res.setHeader('Cache-Control','no-store');
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('Cross-Origin-Resource-Policy','same-origin');
  res.setHeader('X-Frame-Options','DENY');
  res.setHeader('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self' data:; frame-src http://127.0.0.1:"+agentPort+"; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'");
  try{
    const headers=req.headersDistinct;
    if(headers.host?.length!==1||headers.host[0]!==host)return done(403);
    if((headers.origin || req.method!=='GET') && (headers.origin?.length!==1||headers.origin[0]!==origin))return done(403);
    const file=files.get(req.url);
    if(file&&req.method==='GET'){res.writeHead(200,{'Content-Type':file[0]});return res.end(file[1])}
    const route=/^\/api\/(login|bootstrap|trading|action|events)$/.exec(req.url)?.[1];
    if(!route)return done(404);
    const write=['login','trading','action'].includes(route);
    if(req.method!==(write?'POST':'GET'))return done(405);
    if(req.headers['sec-fetch-site'] && req.headers['sec-fetch-site']!=='same-origin')return done(403);
    // Cookies (including the Harness cookie shared across localhost ports) never enter the pipe.
    const auth=headers.authorization?.length===1 ? /^Bearer ([a-f0-9]{64})$/.exec(headers.authorization[0])?.[1] : null;
    if(route!=='login'&&!auth)return done(401);
    if(pending.size>=48||route==='events'&&streams.size>=32)return done(503);
    let data=null;
    if(write){
      if(req.headers['content-type']!=='application/json')return done(415);
      if(Number(req.headers['content-length'])>16384)return done(413);
      const chunks=[];let size=0;
      for await(const chunk of req){if((size+=chunk.length)>16384)return done(413);chunks.push(chunk)}
      data=JSON.parse(Buffer.concat(chunks).toString('utf8'));
      if(route==='trading' && contract.methods[data?.method]!=='direct')return done(403);
      if(route==='action'&&!contract.actions.includes(data?.name))return done(403);
      if(route==='action'&&data.name==='sources'&&(!['view','status'].includes(data.input?.op)||Object.keys(data.input).length!==1||Object.keys(data).length!==2))return done(403);
      if(route==='action'&&data.name==='strategy'&&(!data.input||Object.keys(data).length!==2||!['list','defaultSource','chooseHL','chooseBinance','toggleSource','dismissCard','publicStatus','toggleHours','confirm','discard','events','paper','limits','resetPaper','pauseAll','flatten','seen','notifyNow','pause','stop','resume','cancelPending','reprice','switch'].includes(data.input.op)))return done(403);
      // The browser can request a native action but may never submit a value or path.
      if(route==='action'&&data.name.startsWith('ths')&&Object.keys(data).length!==1)return done(403);
    }
    const {status,body}=await rpc(route,auth,data);
    if(route!=='events'||status!==200||res.destroyed)return done(status,body);
    streams.add(res);res.on('close',()=>streams.delete(res));
    res.writeHead(200,{'Content-Type':'text/plain; charset=utf-8'});res.write('update\n');
  }catch{if(!res.headersSent)done(400);else res.destroy()}
});
server.maxConnections=96;
server.on('error',e=>{send({state:e.code==='EADDRINUSE'?'busy':'offline'});process.exitCode=1;input.close()});
server.listen({port:Number(port),host:'127.0.0.1',exclusive:true},()=>send({state:'ready'}));
