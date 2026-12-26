import {scopeOf,scopeChainOf} from '@deepseek-ai/dsh-scope';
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
 ['candles','最近 30 根 K 线和已收盘指标，均线、极值和 ATR 用计价币，RSI 为 0 至 100 点，volumeRatioPct 为量比百分数',{coin,interval:{type:'string',required:true,description:'5m、15m、1h、4h 或 1d'},limit:{type:'integer',description:'计算根数 1 到 300，默认 120'}}],
 ['orderbook','买卖报价、价差 spreadPct 和三档累计深度，distancePct 为距中间价百分数',{coin}],
 ['funding','常规资金费率历史及逐日汇总，特殊结算单列。meanPct、maxPct、minPct、totalPct 为均值、最高、最低和合计，positivePct、negativePct 为正负占比，count 为次数',{coin,days:{type:'integer',description:'1 到 30 天，默认 7'}}],
];
const units='所有 *Pct 为百分数，1 表示 1%，change24hPct 为 24 小时涨跌，ratePct 为当期费率，hourlyPct 为每小时，annualizedPct 为年化。时间含本机时区偏移，dayUTC 为 UTC 日期，hours 为小时。价格、成交额 turnover、深度金额 notional 用计价币，持仓量 openInterest、成交量 volume、深度数量 quantity 用标的币，openInterestUSD 为美元。';
export function apply(ctx){
  // 预设是会话的父作用域，白名单必须在会话上生效，否则会连预设工具也一起挡掉。
  const preset=scopeOf(ctx);
  if(!preset)throw Error('缺少 trading 预设作用域');
  const allow=['ask_user_question','web_search','web_fetch','market_overview',
    'market_candles','market_orderbook','market_funding_history'];
  ctx.on('agent/created',({agent})=>{
    if(!scopeChainOf(agent).includes(preset))return;
    // 销毁时由会话自身的 effect 清理。
    agent.ctx.tools.restrict({allow});
  },{global:true});
  for(const [action,desc,parameters] of definitions){
    const tool=defineTool({
      name:action==='funding'?'market_funding_history':'market_'+action,host:'independent',
      description:desc+'。'+units+'查价格、K 线、盘口和资金费率先用行情工具，失败就说没拿到，不用网页数字代替。不自行切换来源。',
      parameters:{...parameters,source:{type:'string',description:'hyperliquid（默认）或 binance，仅按用户指定选择'},market:{type:'string',description:'perp（默认）或 spot，仅币安支持现货'}},timeoutMs:20000,isConcurrencySafe:()=>true,
      output:{schema:{type:'object',additionalProperties:true,properties:{}},render:(_,value)=>[{type:'text',text:JSON.stringify(value)}]},
      execute:(args,exec)=>query('market.'+action,args,exec.signal)
    });
    ctx.effect(()=>ctx.tools.register(tool),'moneyagent.'+tool.name);
  }
}
