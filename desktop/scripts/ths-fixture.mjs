// Synthetic responses are only imported by the isolated test host.
import net from 'node:net';
import tls from 'node:tls';
import dgram from 'node:dgram';
import {syncBuiltinESMExports} from 'node:module';
import {appendFileSync} from 'node:fs';
if(!/\.deepseek\.test\/run-[a-f0-9]{32}\/runtime\/ths-fixture\.mjs$/.test(import.meta.url))process.exit(64);
function blocked(){appendFileSync(new URL('unexpected-egress',import.meta.url),'blocked\n');throw Error('denied')}
net.Socket.prototype.connect=blocked;tls.connect=blocked;dgram.Socket.prototype.send=blocked;
syncBuiltinESMExports();
globalThis.__testDataFeed=['SYNTHETIC',crypto.randomUUID()].join('_');
globalThis.fetch=async(url,options)=>{
 if(url.origin!=='https://fuyao.aicubes.cn'||options.method!=='GET'||options.headers['X-api-key']!==globalThis.__testDataFeed)return blocked();
 let item;
 if(url.pathname.endsWith('/trading-days'))item=[{date:'20261225'}];
 else if(url.pathname.endsWith('/tickers/list'))item=[{thscode:'600519.SH',name:'合成股票',asset_type:'a-share'}];
 else if(url.pathname==='/api/a-share/prices/snapshot')item=[{thscode:'600519.SH',last_price:1234.56,price_change_ratio_pct:1.735669}];
 else return blocked();
 return Response.json({code:0,data:{timestamp:1798182000000,item}});
};
