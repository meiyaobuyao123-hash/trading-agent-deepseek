import {build} from 'esbuild';import {copyFile} from 'node:fs/promises';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),test=process.argv.includes('--m1-test');
await build({entryPoints:['frontend/main.ts'],outfile:'frontend/app.js',bundle:true,format:'esm',platform:'browser',target:'es2023',define:{__M1_TEST__:test?'true':'false'}});
await copyFile(require.resolve('@trading-agent/trading-core/style.css'),'frontend/trading.css');
