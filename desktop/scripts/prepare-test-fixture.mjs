// The test executable compares the helper and broker with their build-time bytes.
import { build } from 'esbuild';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import {desktop, fixtureBroker, testID} from '../../../trading-core/scripts/deepseek-run.mjs';

const out = path.dirname(fixtureBroker);
const shared = path.resolve(desktop,'../../trading-core');
await mkdir(out,{recursive:true});
const helper = path.join(out,'exchange-helper');
const marker = 'panel.center(); panel.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)';
const source = await readFile(path.join(shared,'native/exchange-helper.swift'),'utf8');
function pos(text,needle) {
  const i=text.indexOf(needle);
  if(i===-1 || i!==text.lastIndexOf(needle))throw Error('合成助手或测试 Broker 的插入点变化');
  return i;
}
const start=pos(source,'let service = bundle +');
const panel=pos(source,'final class ConnectionPanel:');
const end=pos(source,'switch operation {');
if (!(start<panel && panel<pos(source,marker) && pos(source,marker)<end))throw Error('助手结构变化');
for (const op of ['get','put','delete']) pos(source,'case "' + op + '":');
const fixture=(source.slice(0,start)+source.slice(panel,end)+'finish(["ok": false], 1)\n')
 .replace('guard ["com.wenruiwei.tradingagent.claude", "'+testID.slice(0,-5)+'"].contains(bundle)', 'guard bundle=="'+testID.slice(0,-5)+'.licensetest"')
 .replace('import Security\n','')
 .replace(marker,marker+`
 DispatchQueue.main.asyncAfter(deadline:.now()+0.2){
  precondition(self.fields.count == (self.venue == "okx" ? 3 : 2))
  self.fields["apiKey"]?.stringValue="SYNTHETIC_NOT_A_REAL_KEY"
  self.fields["secret"]?.stringValue="SYNTHETIC_NOT_A_REAL_SECRET"
  self.fields["passphrase"]?.stringValue="SYNTHETIC_PASSPHRASE"
  self.submit()
 }`);
if(/SecItem|Security|kSec|case "(get|put|delete)"|switch operation/.test(fixture))throw Error('测试助手包含持久化能力');
const swift=path.join(out,'fixture.swift'),plist=path.join(out,'Info.plist');
await writeFile(swift,fixture);
await writeFile(plist,'<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>'+testID+'</string><key>CFBundleName</key><string>MoneyAgent Test</string></dict></plist>');
execFileSync('/usr/bin/xcrun',['swiftc','-module-cache-path',path.join(desktop,'.build/clang'),swift,'-o',helper,'-Xlinker','-sectcreate','-Xlinker','__TEXT','-Xlinker','__info_plist','-Xlinker',plist],{stdio:'inherit'});
const symbols=execFileSync('/usr/bin/nm',['-u',helper],{encoding:'utf8'});
if(symbols.includes('SecItem'))throw Error('合成助手引用钥匙串');
const entry=path.join(shared,'packages/core/test/broker-fixture.ts');
const src=await readFile(entry,'utf8'),needle="process.env.M1_TEST_HELPER??'__TEST_HELPER__'";
pos(src,needle);
pos(src,'void respond(service,req)');
pos(src,"if(input.alias==='凭据错误')");
await build({stdin:{contents:("import {appendFileSync} from 'node:fs';\n"+src.replace(needle,JSON.stringify(helper))
  .replace("if(input.alias==='凭据错误')","if(new URL(url).pathname==='/api/v3/account')appendFileSync(path.join(data,'runtime/account-count'),Date.now()+'\\n');if(input.alias==='凭据错误')")
  .replace("void respond(service,req)", "if(req.method==='refresh')appendFileSync(path.join(data,'runtime/refresh-count'),Date.now()+'\\n');void respond(service,req)")),loader:'ts',resolveDir:path.dirname(entry)},outfile:fixtureBroker,bundle:true,platform:'node',format:'esm',target:'node24',packages:'external'});
console.log('synthetic fixture compiled; collect only; no SecItem imports');
