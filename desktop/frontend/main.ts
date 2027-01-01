import {version as appVersion} from '../src-tauri/tauri.conf.json';
import {invoke} from '@tauri-apps/api/core';
import {mount,navigateAgent} from './shared';
declare const __M1_TEST__: boolean;
if(__M1_TEST__)await import('@wdio/tauri-plugin');
const invokePortal=(action:string)=>invoke<string>('trading',{request:{portal:action}});
const byId=(id:string)=>document.getElementById(id)!;
const loadingPane=byId('agent-loading'), explain=byId('explain');
explain.onclick=()=>{
  const details=byId('cause');
  details.hidden=!details.hidden;
  explain.setAttribute('aria-expanded',String(!details.hidden));
};
const retry=document.createElement('button');
retry.type='button';retry.textContent='重试';retry.hidden=true;retry.className='chat-retry';
retry.onclick=()=>{retry.hidden=true;void invokePortal('retryChat')};
explain.before(retry);
const shellGlobals=window as any;
shellGlobals.agentStatus=(status:string)=>{
  document.documentElement.dataset.harnessState=status;
  loadingPane.hidden=status==='ready';retry.hidden=status!=='failed';
  if(status==='separate'){
    byId('heading').textContent='Harness 已在独立窗口打开';
    byId('message').textContent='';
    byId('spinner').hidden=true;
  }
};
shellGlobals.showStartupError=(message:string,log:string)=>{
  shellGlobals.agentStatus('failed');
  byId('heading').textContent='Agent 没有启动成功';
  byId('message').textContent=message.split('。')[0];
  byId('reason').textContent=message;
  byId('details').textContent='日志位置：'+log;
  byId('spinner').hidden=true;
  explain.hidden=false;
};
if(!document.documentElement.dataset.harnessState)shellGlobals.agentStatus('loading');
mount(request=>invoke('trading',{request}),{
  sources:input=>invoke('trading',{request:{portal:'sources',input}}),
  strategy:input=>invoke('trading',{request:{portal:'strategy',input}}),
  ths:action=>invoke('trading',{request:{portal:action}}),
  status:()=>invokePortal('status'), open:async()=>{await invokePortal('openBrowser')}
},{
  ...(__M1_TEST__?{}:{...(typeof __MA_TRADE__!=='undefined'&&__MA_TRADE__?{
    trade:(op:string,params?:unknown)=>invoke<any>('trading',{request:op==='status'?{portal:'tradeStatus'}:{portal:'desktopTrade',input:{op,params}}})
  }:{}),authorization:(op:string,code?:string)=>invoke<any>('authorization',{op,code})}),
  onPage:page=>{void invokePortal(page==='events'?'viewRecords':'leaveRecords')},
  sleepPreference:(hold?:boolean)=>invoke<boolean>("trading",{request:{portal:"sleepPreference",hold}}),
  noticeMode:(mode?:number)=>invoke<number>("trading",{request:{portal:"noticeMode",mode}}),
  testNotification:async()=>{await invokePortal('testNotification')},
  agentPane:loadingPane,
  ...(__M1_TEST__ ? {bindConnectionDialog:(open:(button:HTMLElement)=>void)=>{
    shellGlobals.testConnectionDialog=()=>{
      document.querySelector<HTMLButtonElement>('.tc-rail button[aria-label="连接"]')!.click();
      requestAnimationFrame(()=>{
        const button=document.querySelector<HTMLButtonElement>('.tc-empty .tc-primary');
        if(button?.textContent==='连接账户')button.click();
      });
      setTimeout(()=>{
        const d=document.querySelector('.tc-dialog')?.getBoundingClientRect();
        if(d && d.left>=0 && d.top>=0 && d.right<=innerWidth && d.bottom<=innerHeight &&
           document.elementFromPoint(d.x+d.width/2,d.y+d.height/2)?.closest('.tc-dialog'))
          void invoke('test_agent_status',{action:'dialog-visible'});
      },300);
    };
    shellGlobals.testCloseDialog=()=>{
      document.querySelector<HTMLButtonElement>('.tc-dialog button')?.click();
      setTimeout(()=>{
        if(!document.querySelector('.tc-dialog')){
          document.querySelector<HTMLButtonElement>('.tc-rail button[aria-label="Agent"]')!.click();
          void invoke('test_agent_status',{action:'dialog-dismissed'});
        }
      },300);
    };
  }} : {}),
  onAgentFocus:()=>void invoke('shell_action',{action:'focus'}).catch(()=>{}),
  shellAction:(action:'ready'|'hide'|'exit')=>invoke<void>('shell_action',{action}),
  onAgentLayout:(rect,visible)=>{
    if(__M1_TEST__ && shellGlobals.__TAURI_INTERNALS__.metadata.currentWebview.label==='automation')return;
    void invoke('agent_layout',{rect,visible}).catch(()=>{
      // A resize can race a shellGlobals resize. Report a fresh measurement on the next frame.
      requestAnimationFrame(()=>{
        const element=loadingPane.parentElement;
        if(!element)return;
        const {x,y,width,height}=element.getBoundingClientRect();
        const shown=element.getAttribute('aria-hidden')==='false';
        void invoke('agent_layout',{visible:shown,rect:{x,y,width,height}}).catch(()=>{});
      });
    });
  },
  openAgentSettings:navigateAgent,
  version:appVersion,
  openGuide:url=>void invoke('open_guide',{url})
});
if(!__M1_TEST__){const {showLicenseGate}=await import('./entitlement');showLicenseGate()}
declare const __MA_TRADE__:boolean;
