import {invoke} from '@tauri-apps/api/core';
import {mountTradingShell} from '@trading-agent/trading-core/ui';
import type {TradingBridge} from '@trading-agent/trading-core/types';
declare const __M1_TEST__: boolean;
if(__M1_TEST__)await import('@wdio/tauri-plugin');
const call=(method:string,args:unknown[])=>invoke<any>('trading',{request:{id:crypto.randomUUID(),method,args}});
const bridge:Omit<TradingBridge,'appearance'>={view:()=>call('view',[]),validate:i=>call('validate',[i]),save:id=>call('save',[id]),cancel:()=>call('cancel',[]),disconnect:id=>call('disconnect',[id]),refresh:id=>call('refresh',id?[id]:[])};
const byId=(id:string)=>document.getElementById(id)!;
const pane=byId('agent-loading'), explain=byId('explain');
explain.onclick=()=>{
  const details=byId('cause');
  details.hidden=!details.hidden;
  explain.setAttribute('aria-expanded',String(!details.hidden));
};
const host=window as any;
host.agentStatus=(status:string)=>{
  document.documentElement.dataset.harnessState=status;
  pane.hidden=status==='ready';
  if(status==='separate'){
    byId('heading').textContent='Harness 已在独立窗口打开';
    byId('message').textContent='';
    byId('spinner').hidden=true;
  }
};
host.showStartupError=(message:string,log:string)=>{
  host.agentStatus('failed');
  byId('heading').textContent='Agent 没有启动成功';
  byId('message').textContent='聊天暂时不能用，其他页面不受影响。';
  byId('reason').textContent=message;
  byId('details').textContent='日志位置：'+log;
  byId('spinner').hidden=true;
  explain.hidden=false;
};
if(!document.documentElement.dataset.harnessState)host.agentStatus('loading');
mountTradingShell(byId('trading-shell'),bridge,{
  productName:'DeepSeek Trading Agent', agentPane:pane,
  ...(__M1_TEST__ ? {bindConnectionDialog:(open:(button:HTMLElement)=>void)=>{
    host.testConnectionDialog=()=>{
      document.querySelector<HTMLButtonElement>('.tc-rail button[aria-label="交易所"]')!.click();
      requestAnimationFrame(()=>{
        const button=document.querySelector<HTMLButtonElement>('.tc-empty .tc-primary');
        if(button?.textContent==='连接交易所')button.click();
      });
      setTimeout(()=>{
        const d=document.querySelector('.tc-dialog')?.getBoundingClientRect();
        if(d && d.left>=0 && d.top>=0 && d.right<=innerWidth && d.bottom<=innerHeight &&
           document.elementFromPoint(d.x+d.width/2,d.y+d.height/2)?.closest('.tc-dialog'))
          void invoke('test_agent_status',{action:'dialog-visible'});
      },300);
    };
    host.testCloseDialog=()=>{
      document.querySelector<HTMLButtonElement>('.tc-dialog button')?.click();
      setTimeout(()=>{
        if(!document.querySelector('.tc-dialog')){
          document.querySelector<HTMLButtonElement>('.tc-rail button[aria-label="Agent"]')!.click();
          void invoke('test_agent_status',{action:'dialog-dismissed'});
        }
      },300);
    };
  }} : {}),
  onAgentLayout:(rect,visible)=>{
    if(__M1_TEST__ && host.__TAURI_INTERNALS__.metadata.currentWebview.label==='automation')return;
    void invoke('agent_layout',{rect,visible}).catch(()=>{
      // A resize can race a host resize. Report a fresh measurement on the next frame.
      requestAnimationFrame(()=>{
        const element=pane.parentElement;
        if(!element)return;
        const {x,y,width,height}=element.getBoundingClientRect();
        const shown=element.getAttribute('aria-hidden')==='false';
        void invoke('agent_layout',{visible:shown,rect:{x,y,width,height}}).catch(()=>{});
      });
    });
  },
  openAgentSettings:()=>window.dispatchEvent(new CustomEvent('trading:navigate',{detail:'agent'})),
  openGuide:url=>void invoke('open_guide',{url})
});
