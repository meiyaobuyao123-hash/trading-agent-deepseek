import {createRequire} from 'node:module'
const {chromium}=createRequire(process.env.MA_BROWSER_DEPS+'/package.json')('playwright')
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
const b=await chromium.launch({channel:'chrome',chromiumSandbox:true})
try{
 const dir=pathToFileURL(process.argv[2]+'/').href
 const page=await b.newPage({viewport:{width:1440,height:864}})
 const rejected=[],errors=[]
 page.setDefaultTimeout(3500)
 page.on('pageerror',e=>errors.push(e.name))
 page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,100))})
 await page.route('**/*',r=>{if(r.request().url().startsWith(dir))return r.continue();rejected.push(r.request().method());return r.abort()})
 await page.goto(dir+'index.html')
 const nav=async name=>{await page.locator('.tc-rail [aria-label="'+name+'"]').click();await page.locator('.tc-heading h1').getByText(name,{exact:true}).waitFor()}
 await page.locator('.v73-grid').first().waitFor()
 for(const name of ['资产','策略','记录','设置','连接'])await nav(name)
 console.log('5 sections')
 await page.getByText('对话连接卡',{exact:true}).click()
 await page.getByRole('button',{name:'去连接',exact:true}).click()
 await page.locator('.v73-dialog .tc-primary').click()
 await page.getByText('Agent 现在可以使用',{exact:true}).waitFor()
 await page.getByRole('dialog').getByRole('button',{name:'关闭',exact:true}).click()
 await nav('Agent')
 await page.getByText('同花顺已连接，请继续',{exact:true}).waitFor()
 await page.getByText('空白账户',{exact:true}).click()
 await page.locator('.tc-rail').waitFor()
 assert.equal(await page.evaluate(()=>!!window.__TAURI_INTERNALS__),false)
 assert.deepEqual(rejected,[])
 assert.deepEqual(errors,[])
 console.log('PASS walkthrough and handoff, zero external requests')
}finally{await b.close()}