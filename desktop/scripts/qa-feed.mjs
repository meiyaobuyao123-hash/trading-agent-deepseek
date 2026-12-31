import {writeFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
const start=Date.now();
let calls=0;
globalThis.fetch=async(url,opt)=>{
 if(String(url)!=='https://api.hyperliquid.xyz/info'||opt.method!=='POST')throw Error('isolated feed');
 const {type}=JSON.parse(opt.body);
 let value=100;
 if(Date.now()-start>20000)value=Math.floor((Date.now()-start)/60000)%2===0?102:98;
 if(existsSync(join(process.argv[2],'gate-local')))value=2500;
 writeFileSync(join(process.argv[2],'runtime','feed-count'),String(++calls));
 const markPx=String(value);
 if(type==='spotMetaAndAssetCtxs'&&existsSync(join(process.argv[2],'gate-local'))){
   const tokens=[{index:0,name:'USDC'}];
   tokens[221]={index:221,name:'UETH',szDecimals:5};
   return Response.json([{tokens,universe:[{index:151,tokens:[221,0],name:'@151'}]},[{coin:'@151',markPx,prevDayPx:'2400',dayNtlVlm:'50000000'}]]);
 }
 if(type==='metaAndAssetCtxs')return Response.json([{universe:[{name:'ETH',szDecimals:4,maxLeverage:25}]},[{markPx,prevDayPx:'100',dayNtlVlm:'8',oraclePx:markPx,openInterest:'1',funding:'0.0001'}]]);
 if(type==='l2Book')return Response.json({coin:'ETH',time:Date.now(),levels:[-1,1].map(i=>[{px:String(value+i*0.01),sz:'100',n:1}])});
 throw Error('unexpected isolated query');
};
