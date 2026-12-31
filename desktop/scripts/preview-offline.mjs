// Generate an offline UI walkthrough from the exact candidate assets.
// Never include the app's privileged bridge, license UI or a model client.
import {build} from 'esbuild'
import {createHash} from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
const root=path.resolve(import.meta.dirname,'..')
const pin=root+'/target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime/trading/pinned'
const out=path.resolve(process.argv[2])
const read=p=>fs.readFileSync(p,'utf8')
assert.equal(read(pin+'/revision').trim(),'c3be365b0860c433331f07c3d720f3ca03e96254')
const tests=read(root+'/scripts/client-v73.mjs')
const demo=tests.slice(tests.indexOf(' const view=async()=>'),tests.indexOf(' window.showGate='))
assert.ok(demo.startsWith(' const view=')&&demo.includes('mountTradingShell('))
const fixture=demo.replace(',authorization:async()=>state()','')
assert.doesNotMatch(fixture,/authorization|__TAURI|showGate|fetch\(|localStorage|WebSocket|XMLHttpRequest/)
function guide(){
 const preview=document.getElementById('guide')
 function sync(){
  const stage=document.querySelector('.tc-agent[aria-hidden="false"]')
  if(!stage){preview.hidden=true;return}
  const box=stage.getBoundingClientRect()
  preview.hidden=!box.width||!box.height
  Object.assign(preview.style,{top:box.top+'px',left:box.left+'px',width:box.width+'px',height:box.height+'px'})
 }
 const shell=document.getElementById('trading-shell')
 new MutationObserver(()=>{
  for(const field of shell.querySelectorAll('input:not([type="checkbox"]):not([type="radio"]):not([type="range"]),textarea')){
   field.readOnly=true
   field.autocomplete='off'
   field.title='体验页不能输入个人信息'
  }
  sync()
 }).observe(shell,{attributes:true,attributeFilter:['aria-hidden','class'],subtree:true,childList:true})
 window.addEventListener('resize',sync)
 document.addEventListener('submit',e=>e.preventDefault(),true)
 document.addEventListener('click',e=>{if(e.target.closest('a')&&!e.target.closest('a[data-demo]'))e.preventDefault()},true)
 document.addEventListener('paste',e=>e.preventDefault(),true)
 document.addEventListener('drop',e=>e.preventDefault(),true)
 const start=new MutationObserver(()=>{
  const button=document.querySelector('.tc-rail [aria-label="连接"]')
  if(!button)return
  start.disconnect()
  if(location.search!=='?handoff')button.click()
  sync()
 })
 start.observe(shell,{childList:true,subtree:true})
 window.bus=[]
}
const source="import {mountTradingShell} from './ui.js';("+guide.toString()+")();\nconst stamp=Date.now(),ago=stamp-30*86400000;\n"+fixture
const bundle=(await build({stdin:{contents:source,resolveDir:pin},bundle:true,write:false,platform:'browser',format:'iife',minify:true,define:{'process.env.NODE_ENV':'"production"'}})).outputFiles[0].text
assert.doesNotMatch(bundle,/<\/script/i)
const hash=createHash('sha256').update(bundle).digest('base64')
const html=`<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'sha256-${hash}';style-src 'self' 'unsafe-inline';img-src 'self' data:;font-src 'self';form-action 'none';base-uri 'none';connect-src 'none'">
<title>MoneyAgent 0.14.0 · 离线交互预览</title>
<link rel="stylesheet" href="typography/字体.css"><link rel="stylesheet" href="style.css">
<style>
body{margin:0;background:white}#trading-shell .tc-shell{height:calc(100vh - 42px)}
#ribbon{position:relative;z-index:2147483646;display:flex;align-items:center;justify-content:center;gap:18px;background:#122641;color:#fff;font:13px system-ui;height:42px}
#ribbon a{color:#c1e7ff;text-underline-offset:4px}#ribbon a:hover{color:white}
#guide{position:fixed;display:grid;place-content:center;text-align:center;color:#2e4461;font:15px/1.85 system-ui;pointer-events:none}
#guide[hidden]{display:none}#guide strong{font-size:23px;font-weight:550}
</style></head>
<body><header id="ribbon"><strong>0.14.0 离线预览</strong>数据均为示例，不连接账户、不下单，请勿输入密钥
<a data-demo href="index.html">常用页面</a><a data-demo href="index.html?connect">空白账户</a><a data-demo href="index.html?handoff">对话连接卡</a></header>
<div id="trading-shell"></div><aside id="guide" hidden><strong>体验对话中的数据源连接</strong><span>顶部选择「对话连接卡」，再点右侧「去连接」。<br>本页仅演示界面，不发送消息或请求行情。</span></aside>
<script>${bundle}</script></body></html>`
fs.mkdirSync(out,{mode:0o700})
fs.cpSync(root+'/frontend/typography',out+'/typography',{recursive:true})
fs.copyFileSync(pin+'/style.css',out+'/style.css')
fs.writeFileSync(out+'/index.html',html)
