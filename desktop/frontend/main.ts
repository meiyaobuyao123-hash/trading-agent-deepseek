import {invoke} from '@tauri-apps/api/core';
import {mountTradingShell} from '@trading-agent/trading-core/ui';
import type {TradingBridge} from '@trading-agent/trading-core/types';
declare const __M1_TEST__: boolean;
if(__M1_TEST__)await import('@wdio/tauri-plugin');
const call=(method:string,args:unknown[])=>invoke<any>('trading',{request:{id:crypto.randomUUID(),method,args}});
const bridge:TradingBridge={view:()=>call('view',[]),validate:i=>call('validate',[i]),save:id=>call('save',[id]),cancel:()=>call('cancel',[]),disconnect:id=>call('disconnect',[id]),refresh:id=>call('refresh',id?[id]:[]),appearance:v=>call('appearance',[v])};
const pane=document.getElementById('agent-loading')!;
(window as any).agentStatus=(status:string)=>{document.documentElement.dataset.harnessState=status;if(status==='ready')pane.hidden=true;else if(status==='separate'){document.getElementById('heading')!.textContent='Harness 已在独立窗口打开';document.getElementById('spinner')!.hidden=true;}};
(window as any).showStartupError=(message:string,log:string)=>{document.documentElement.dataset.harnessState='failed';pane.hidden=false;document.getElementById('heading')!.textContent='Harness 启动失败';document.getElementById('message')!.textContent=message;document.getElementById('details')!.textContent='日志位置：'+log;document.getElementById('spinner')!.hidden=true;};
mountTradingShell(document.getElementById('trading-shell')!,bridge,{productName:'DeepSeek Trading Agent',
 onPage:page=>{pane.hidden=page!=='agent'||document.documentElement.dataset.harnessState==='ready';void invoke('agent_layout',{visible:page==='agent'});},
 openAgentSettings:()=>window.dispatchEvent(new CustomEvent('trading:navigate',{detail:'agent'})),
 openGuide:url=>void invoke('open_guide',{url})});
