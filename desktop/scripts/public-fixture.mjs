// Imported exclusively by the isolated compiled test host, never by the release.
import {appendFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
import {syncBuiltinESMExports} from 'node:module';
import net from 'node:net';
import tls from 'node:tls';
import dgram from 'node:dgram';
if(!/\.deepseek\.test\/run-[a-f0-9]{32}\/runtime\/public-fixture\.mjs$/.test(import.meta.url))process.exit(64);
const log=(name,message)=>appendFileSync(new URL(name,import.meta.url),message+'\n');
const blocked=()=>{log('unexpected-egress','blocked');throw Error('denied')};
net.Socket.prototype.connect=blocked;tls.connect=blocked;dgram.Socket.prototype.send=blocked;
syncBuiltinESMExports();
const instance=randomUUID();
globalThis.fetch=async(url,opt)=>{
 if(url!=='https://api.hyperliquid.xyz/info'||opt.method!=='POST'||JSON.parse(opt.body).type!=='metaAndAssetCtxs')return blocked();
 log('public-instance',instance);
 return Response.json([{universe:[{name:'BTC',szDecimals:5,maxLeverage:40},{name:'ETH',szDecimals:4,maxLeverage:25}]},['50000','3000'].map(markPx=>({
    markPx,prevDayPx:markPx,dayNtlVlm:'8',oraclePx:markPx,openInterest:'1',funding:'0.0001'
 }))]);
};
