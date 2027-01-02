import {writeFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
const start=Date.now();
let calls=0;
import {createRequire} from 'node:module'
const {MockAgent,setGlobalDispatcher,Dispatcher}=createRequire(join(process.argv[1],'../../../harness/desktop-entry.mjs'))('undici')
const dispatcher=new MockAgent()
dispatcher.disableNetConnect()
// Node fetch passes an async iterable when the caller uses a Request.
// Buffer the isolated fixture body before matching, without changing fetch.
class FixtureTransport extends Dispatcher {
 dispatch(options,handler){
  const body=options.body
  if(body==null||typeof body==='string'||ArrayBuffer.isView(body))return dispatcher.dispatch(options,handler)

  const gather=async()=>{
   const chunks=[]
   for await (const part of body)chunks.push(Buffer.from(part))
   dispatcher.dispatch({...options,body:Buffer.concat(chunks)},handler)
  }
  gather().catch(e=>{handler.onError(e)})
  return true
 }
}
setGlobalDispatcher(new FixtureTransport())

function feed(url,opt){
 if(String(url)!=='https://api.hyperliquid.xyz/info'||opt.method!=='POST')throw Error('isolated feed');
 const {type}=JSON.parse(Buffer.from(opt.body).toString('utf8'));
 let value=100;
 if(Date.now()-start>20000)value=Math.floor((Date.now()-start)/60000)%2===0?102:98;
 if(existsSync(join(process.argv[2],'gate-local')))value=2500;
 writeFileSync(join(process.argv[2],'runtime','feed-count'),String(++calls));
 const markPx=String(value);
 if(type==='spotMetaAndAssetCtxs'&&existsSync(join(process.argv[2],'gate-local'))){
   const tokens=[{index:0,name:'USDC'}];
   tokens[221]={index:221,name:'UETH',szDecimals:5};
   return JSON.stringify([{tokens,universe:[{index:151,tokens:[221,0],name:'@151'}]},[{coin:'@151',markPx,prevDayPx:'2400',dayNtlVlm:'50000000'}]]);
 }
 if(type==='metaAndAssetCtxs')return JSON.stringify([{universe:[{name:'ETH',szDecimals:4,maxLeverage:25}]},[{markPx,prevDayPx:'100',dayNtlVlm:'8',oraclePx:markPx,openInterest:'1',funding:'0.0001'}]]);
 if(type==='l2Book')return JSON.stringify({coin:'ETH',time:Date.now(),levels:[-1,1].map(i=>[{px:String(value+i*0.01),sz:'100',n:1}])});
 throw Error('unexpected isolated query');
};
dispatcher.get('https://api.hyperliquid.xyz').intercept({path:'/info',method:'POST'})
 .reply(200,o=>feed('https://api.hyperliquid.xyz/info',o),{headers:{'content-type':'application/json'}}).persist()

dispatcher.get('https://www.okx.com').intercept({path:/^\/api\/v5\/(public|market)\//,method:'GET'})
 .reply(200,o=>{
 const url=new URL(o.path,'https://www.okx.com')
 const stamp=String(Date.now()),instId=url.searchParams.get('instId')
 if(instId!=='ETH-USDT-SWAP'&&instId!=='ETH-USDT')throw Error('unexpected OKX fixture')
 const row={ts:stamp,instId}
 const data={
 'public/instruments':instId==='ETH-USDT'?{...row,instType:'SPOT',baseCcy:'ETH',quoteCcy:'USDT',state:'live',lotSz:'0.00001',minSz:'0.0001',tickSz:'0.01'}:{...row,instType:'SWAP',ctType:'linear',state:'live',settleCcy:'USDT',ctValCcy:'ETH',ctVal:'0.1',lotSz:'0.01',minSz:'0.01',tickSz:'0.01',lever:'25'},
 'market/ticker':{...row,last:'2500',open24h:'2400',volCcy24h:'5'},
 'public/mark-price':{...row,markPx:'2500'},'public/open-interest':{...row,oiCcy:'8',oi:'80'},
 'public/funding-rate':{...row,fundingTime:stamp,nextFundingTime:String(+stamp+28800000),fundingRate:'0.0001'},
 'market/books':{...row,bids:[['2499.99','1000','0','1']],asks:[['2500.01','1000','0','1']]}
 }[url.pathname.slice(8)]
 if(!data)throw Error('unknown route')
 return JSON.stringify({code:'0',data:[data]})
 },{headers:{'content-type':'application/json'}}).persist()
