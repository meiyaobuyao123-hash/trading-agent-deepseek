import {dirname,join} from 'node:path';
import {createHash} from 'node:crypto';
import {mkdir,readFile} from 'node:fs/promises';
import {build} from 'esbuild';import {copyFile} from 'node:fs/promises';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),test=process.argv.includes('--m1-test');
const pinned=join(process.cwd(),'.build/resources/trading/pinned');
const alias={'@trading-agent/trading-core/ui':join(pinned,'ui.js')};
const entry=test&&process.env.DSH_UI_REVIEW==='1'
 ? {stdin:{contents:"import './frontend/main.ts';import '../../trading-core/scripts/acceptance/scenes.mjs';",resolveDir:process.cwd()}}
 : {entryPoints:['frontend/main.ts']};
await build({alias,...entry,outfile:'frontend/app.js',bundle:true,format:'esm',platform:'browser',target:'es2023',define:{__MA_TRADE__:JSON.stringify(process.env.LIVE_TRADING==='1'),__M1_TEST__:test?'true':'false'}});
const web='.build/resources/web';
await mkdir(join(web,'fonts'),{recursive:true});
await build({alias,entryPoints:['web/browser.ts'],outfile:join(web,'browser.js'),bundle:true,format:'esm',platform:'browser',target:'es2023'});
for(const file of ['index.html','server.mjs'])await copyFile(join('web',file),join(web,file));
await copyFile(join(pinned,'entrances.json'),join(web,'entrances.json'));
const style=join(pinned,'style.css');
const {cp}=await import('node:fs/promises');
await cp('frontend/typography/files',join(web,'typography/files'),{recursive:true});
await copyFile('frontend/typography/字体.css',join(web,'typography/v7.css')); const fonts=dirname(require.resolve('@trading-agent/trading-core/style.css'));
await copyFile(style,'frontend/trading.css');
await copyFile(style,join(web,'style.css'));
await mkdir('frontend/fonts',{recursive:true});
for(const [file,hash] of Object.entries({
  'Geist-Variable.woff2':'67bf41ef6cef0fc7d3e1e5abe1e04e1e1d4ba0792ae2da13658b72c1b6b7c2ef',
  'GeistMono-Variable.woff2':'a3046bc79f8898944237f1a313717eb814d269de934e00f8ab9501d473f84c6e',
  'LICENSE.txt':'930853ee1daa68554d9e35c8a9175affb74f699fad9a5da6ee5ebe76379d9137'
})){
  const from=join(fonts,'fonts',file);
  if(createHash('sha256').update(await readFile(from)).digest('hex')!==hash)throw Error('字体资源不匹配 '+file);
  await copyFile(from,join('frontend/fonts',file));
  await copyFile(from,join(web,'fonts',file));
}
