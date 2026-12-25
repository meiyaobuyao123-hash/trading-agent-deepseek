import {entrances,mountTradingShell} from '@trading-agent/trading-core/ui';
import type {EntryRequest, ShellOptions} from '@trading-agent/trading-core/ui';

export type Request = {id:string;method:string;args:unknown[];source?:'manual'|'timer'};
export function mount(call:(request:Request)=>Promise<any>,portal:NonNullable<ShellOptions['portal']>,options:Omit<ShellOptions,'productName'|'portal'>){
  const send=(method:keyof typeof entrances.methods,args:unknown[],source?:Request['source'])=>{
    if(portal.handoff && entrances.methods[method]!=='direct')return Promise.reject(new Error('请在客户端完成录入'));
    return call({id:crypto.randomUUID(),method,args,source});
  };
  return mountTradingShell(document.getElementById('trading-shell')!,{
    view:()=>send('view',[]), validate:input=>send('validate',[input]),
    save:id=>send('save',[id]), cancel:()=>send('cancel',[]),
    disconnect:id=>send('disconnect',[id]),
    refresh:(id,source='manual')=>send('refresh',id?[id]:[],source)
  },{...options,portal,productName:'MoneyAgent'});
}
export const navigateAgent=()=>window.dispatchEvent(new CustomEvent('trading:navigate',{detail:'agent'}));
export type {EntryRequest};
