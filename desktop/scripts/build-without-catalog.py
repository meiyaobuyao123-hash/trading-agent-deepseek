"""Build the reviewed 39-tool variant in disposable, detached 0.10.0 clones."""
from pathlib import Path
import os, subprocess as sp, json, tempfile, sys

DESKTOP=Path(__file__).resolve().parents[1]
CORE=DESKTOP.parents[1]/'trading-core'
PRIOR_CORE='541ce4635e0d9818bfe2d37dd64a6286d8054d7a'
PRIOR_APP='7238229ecfa595b5bc879906b59286f3d6253265'
node='node-v24.24.0-darwin-arm64'
def run(argv, cwd=DESKTOP):
    sp.run(argv,cwd=cwd,check=True)
def clone(path,commit,target):
    run(['git','clone','-q','--local','--shared','--no-checkout',path,target])
    run(['git','checkout','-q','--detach',commit],target)
    assert sp.check_output(['git','rev-parse','HEAD'],cwd=target,text=True).strip()==commit
def copy(src,dst):
    if not src.is_dir() or src.is_symlink() or dst.exists(): raise ValueError('目录不符合隔离约束')
    dst.parent.mkdir(parents=True,exist_ok=True)
    run(['/bin/cp','-cR',src,dst])
def tools_only(text):
    import re
    assert text.count(',source,market}') == 4
    text,n=re.subn(r"^const (?:source|market)=str\([^\n]*\);\n","", text,flags=re.M)
    assert n==2
    text=text.replace(',source,market}', '}').replace(
        'Hyperliquid 用 USDC 计价，币安用 USDT，两家的价差不等于套利机会。','Hyperliquid 用 USDC 计价。')
    assert '币安' not in text and 'binance' not in text.lower()
    # HL supports spotMetaAndAssetCtxs, so keep the alert and journal spot choices.
    return text

def prepare_variant(core,app):
    import re
    src=core/'packages/core/src'
    def amend(path, pairs):
        text=path.read_text()
        for before,after in pairs:
            assert before in text, (path.name,before)
            text=text.replace(before,after)
        path.write_text(text)
    amend(src/'market/index.ts', [
        ("import {Binance} from './binance.js';\n",""),
        ('  private readonly bn;\n',''),(';this.bn=new Binance(send)',''),
        ("if(source==='binance')this.bn.check();","if(source!=='hyperliquid')throw Error('来源不可用');"),
        ("      const bn=source==='binance';\n",""),
        ('(bn?this.bn:this.hl)','this.hl'),('if(bn)throw e;',''),
        ("coins.map(v=>bn?v+'USDT':v)",'coins'),("bn?'USDT':'USDC'","'USDC'")])
    # Keep internal spot calls, drop the unavailable public venue. Preserve the strategy deny list.
    amend(src/'market/common.ts', [("['hyperliquid','binance'].includes(source)","source==='hyperliquid'"),
                                   ('策略不能使用币安行情','策略不能使用该来源行情')])
    net=src/'network.ts'
    clean,n=re.subn(r"'https://[a-z.-]+\.binance\.(?:com|vision)'","''",net.read_text())
    assert n==4
    start=clean.index("    const kind = input.kind as 'spot' | 'usdm';")
    end=clean.index("  }\n  if (u.searchParams.has('symbol'))",start)
    net.write_text(clean[:start]+"    throw new CoreError('INVALID_INPUT');\n"+clean[end:])
    # Never persist a filtered state. Old accounts stay in the repository untouched.
    amend(src/'service.ts', [
        ('return structuredClone(this.state);',"""const view=structuredClone(this.state);
    view.connections=view.connections.filter(c=>c.venue!=='binance');
    view.snapshots=view.snapshots.filter(s=>view.connections.some(c=>c.id===s.connectionId));
    return view;"""),
        ('const input = validateInput(raw);',"const input = validateInput(raw); if(input.venue==='binance')throw new CoreError('INVALID_INPUT');"),
        ('if (!c) throw new CoreError', "if (!c || c.venue==='binance') throw new CoreError"),
        ('c => !id || c.id === id', "c => c.venue!=='binance' && (!id || c.id === id)")])
    ui=core/'packages/ui/src/index.tsx'
    amend(ui,[
        ("binance: '币安', ","binance: '', "),("(Object.keys(names) as Venue[])","(Object.keys(names) as Venue[]).filter(v=>v!=='binance')"),
        (next(line for line in ui.read_text().splitlines() if "input.venue==='binance' && <label>账户类型" in line),""),
        ("  if (i.venue === 'binance') return i.environment === 'test'\n    ? i.kind === 'spot' ? 'https://testnet.binance.vision/' : 'https://demo.binance.com/' : 'https://www.binance.com/en/my/settings/api-management';","  if (i.venue === 'binance') throw Error('来源不可用');"),
        ("binance:{test:'在币安测试网的 API 管理页', live:'在币安官网的 API 管理页'}","binance:{test:'',live:''}"),
        ("venue: 'binance', environment: 'test', kind: 'spot', alias: '币安测试'","venue: 'okx', environment: 'test', kind: 'trading', alias: '新连接'"),
        ("venue:Venue='binance'","venue:Venue='okx'"),
        ("view.connections.filter(c => c.environment === environment)","view.connections.filter(c => c.venue!=='binance' && c.environment === environment)")])
    assert '币安' not in ui.read_text()
    path=app/'runtime/trading/trading-tools.mjs'
    original=DESKTOP/'dist/0.10.0/MoneyAgent.app/Contents/Resources/runtime/harness/trading/trading-tools.mjs'
    assert path.read_bytes()==original.read_bytes()
    approved=tools_only(original.read_text())
    path.write_text(approved)
    import hashlib
    fixed=hashlib.sha256(approved.encode()).hexdigest()
    # Only in the filtered clone: require the exact post-change tool hash as well as all prior checks.
    amend(app/'scripts/check-brand.py',[
        ("=={patch,'desktop-entry.mjs','package.json','package-lock.json'}",
         "=={patch,'desktop-entry.mjs','package.json','package-lock.json','trading/trading-tools.mjs'}\n"
         "    assert digest(path/'trading/trading-tools.mjs')=='"+fixed+"'"),
        ("0.9.0 tool contract and brand identical","approved filtered tool contract and unchanged brand")])
    # Filter unused help links from the isolated build only. No edits to agent profiles.
    amend(app/'src-tauri/src/trading.rs', [
        ('"https://testnet.binance.vision/","https://demo.binance.com/","https://www.binance.com/en/my/settings/api-management",','')])
    # The detached build must still pass the ordinary clean source and full-SHA checks.
    run(['git','add','-u','--','packages'],core)
    run(['git','-c','user.name=MoneyAgent','-c','user.email=review@localhost','-c','commit.gpgSign=false','commit','-qm','Isolated 39-tool variant'],core)
    sha=sp.check_output(['git','rev-parse','HEAD'],cwd=core,text=True).strip()
    for folder in [app,app/'trading-runtime']:
        for filename in ['package.json','package-lock.json']:
            amend(folder/filename,[(PRIOR_CORE,sha)])

def main():
    if not __debug__:raise ValueError('不允许关闭断言')
    root=Path(tempfile.mkdtemp(prefix='no-catalog-',dir=DESKTOP/'.build'))
    print('review root',root.name,flush=True)
    app=root/'deepseek-agent'/'desktop'
    core=root/'trading-core'
    clone(CORE,PRIOR_CORE,core)
    clone(DESKTOP.parent,PRIOR_APP,app.parent)
    prepare_variant(core,app)
    for item in ['node_modules','packages/core/node_modules','packages/ui/node_modules','.build/readonly']:
        copy(CORE/item,core/item)
    for item in ['node_modules','trading-runtime/node_modules','.build/'+node,'.build/icons','.build/cargo',
                 '.build/resources/harness','.build/resources/node','.build/resources/trading/node_modules',
                 'dist/0.2.2-task15','dist/0.2.3','dist/0.3.1','dist/0.9.0']:
        copy(DESKTOP/item,app/item)
    import re
    # Build a private test variant. Use the pinned previous code for both host and UI.
    for name in ['package.json','package-lock.json','src-tauri/Cargo.toml','src-tauri/Cargo.lock','src-tauri/tauri.conf.json','scripts/check-brand.py']:
        p=app/name
        s=p.read_text()
        if name.endswith('.py'):
            s=s.replace("info['CFBundleShortVersionString']=='0.10.0'","info['CFBundleShortVersionString']=='0.11.0'")
        else:s=s.replace('"0.10.0"','"0.11.0"')
        p.write_text(s)
    os.environ['PATH']=str(app/'.build'/node/'bin')+os.pathsep+os.environ['PATH']
    run(['bash','scripts/build-mac.sh','--cached','--app-only'],app)
    run([sys.executable,'-B','scripts/test-tools.py'],app)
    run([sys.executable,'-B','scripts/build.py','--check-only'],app)
    stage=app/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime'
    pin=stage/'trading/pinned'
    assert not (pin/'catalog-worker.mjs').exists()
    assert len(json.loads((pin/'entrances.json').read_text())['tools'])==39
    tools='harness/trading/trading-tools.mjs'
    assert (stage/tools).read_bytes()==tools_only((DESKTOP/'dist/0.10.0/MoneyAgent.app/Contents/Resources/runtime'/tools).read_text()).encode()
    assert '币安' not in (pin/'ui.js').read_text()
    for name in ['public-broker.mjs','ui.js','style.css','data-broker.mjs']:
        buf=(pin/name).read_bytes()
        assert not any(kw in buf for kw in [b'market_options',b'market_positioning',b'eapi.binance.com',b'dapi.binance.com',b'TRD_GRP_261'])
    for file in [stage/'web/browser.js',stage/'web/index.html',stage.parents[1]/'MacOS/deepseek-harness-desktop']:
        data=file.read_bytes()
        assert not re.search(rb'binance\.(com|vision)',data,re.I),file.name
        if file.suffix in ('.html','.js'):assert '币安'.encode() not in data
    present=[name for name in ['public-broker.mjs','broker.mjs','ui.js','data-broker.mjs'] if b'binance.' in (pin/name).read_bytes()]
    print('39-tool comparison complete. Baseline Binance markers:',present)
    if present:raise SystemExit('既有 39 项清单仍含币安，完整去域名未通过')
if __name__=='__main__':main()
