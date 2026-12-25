import {defineTool} from '@deepseek-ai/dsh-tools';
import {randomUUID} from 'node:crypto';
import {fstatSync,writeSync} from 'node:fs';
import {Socket} from 'node:net';
import {createInterface} from 'node:readline';
export const name='moneyagent-market';
export const inject=['tools'];
const pending=new Map();
let reader;
function fail(){
  for(const finish of pending.values())finish({error:'公开行情服务中断，请重新查询'});
}
function connect(){
  if(reader)return;
  if(!fstatSync(3).isFIFO()||!fstatSync(4).isFIFO())throw Error();
  const input=new Socket({fd:4,readable:true,writable:false});input.unref();
  reader=createInterface({input});
  input.on('error',fail);
  reader.on('close',fail);
  reader.on('line',line=>{
    if(!line)return;
    try{
      const {event,id,result,error}=JSON.parse(line);
      if(event==='broker-down')return fail();
      pending.get(id)?.(error?{error}:result);
    }catch{fail()}
  });
}
function send(row){
  const data=Buffer.from(JSON.stringify(row)+'\n');
  if(data.length>16384||writeSync(3,data)!==data.length)throw Error();
}
export function query(method,args,signal){
  if(signal?.aborted)return {error:'已取消'};
  if(pending.size>=4)return {error:'公开行情并发已满'};
  const id=randomUUID();
  return new Promise(resolve=>{
    const finish=value=>{
      clearTimeout(timer);signal?.removeEventListener('abort',cancel);
      pending.delete(id);resolve(value);
    };
    const cancel=()=>{
      try{send({id,method:'cancel'})}catch{}
      finish({error:signal?.aborted?'已取消':'公开行情查询超时'});
    };
    const timer=setTimeout(cancel,20000);
    try{
      connect();pending.set(id,finish);
      signal?.addEventListener('abort',cancel,{once:true});send({id,method,args});
    }catch{finish({error:'公开行情服务不可用'})}
  });
}
const coin={type:'string',required:true,description:'币种简称，例如 BTC'};
const definitions=[
 ['overview','概览、标记价或最新价、24 小时涨跌、成交额和持仓量',{coins:{type:'array',items:{type:'string'},required:true,description:'1 到 10 个币种简称'}}],
 ['candles','最近 30 根 K 线和已收盘指标',{coin,interval:{type:'string',required:true,description:'5m、15m、1h、4h 或 1d'},limit:{type:'integer',description:'计算根数 1 到 300，默认 120'}}],
 ['orderbook','买卖报价、价差和三档累计深度',{coin}],
 ['funding','常规资金费率历史及逐日汇总，特殊结算单列',{coin,days:{type:'integer',description:'1 到 30 天，默认 7'}}],
];
export function apply(ctx){
  for(const [action,desc,parameters] of definitions){
    const tool=defineTool({
      name:action==='funding'?'market_funding_history':'market_'+action,host:'independent',
      description:desc+'。查价格、K 线、盘口和资金费率先用行情工具，失败就说没拿到，不用网页数字代替。不自行切换来源。',
      parameters:{...parameters,source:{type:'string',description:'hyperliquid（默认）或 binance，仅按用户指定选择'},market:{type:'string',description:'perp（默认）或 spot，仅币安支持现货'}},timeoutMs:20000,isConcurrencySafe:()=>true,
      output:{schema:{type:'object',additionalProperties:true,properties:{}},render:(_,value)=>[{type:'text',text:JSON.stringify(value)}]},
      execute:(args,exec)=>query('market.'+action,args,exec.signal)
    });
    ctx.effect(()=>ctx.tools.register(tool),'moneyagent.'+tool.name);
  }
}
