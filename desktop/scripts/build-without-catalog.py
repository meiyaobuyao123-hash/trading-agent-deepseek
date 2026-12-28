"""Build the pre-catalogue feature set from the two frozen Git trees in isolation.
This removes the 0.11 catalogue, not the earlier Binance account/10-symbol support.
"""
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
def main():
    if not __debug__:raise ValueError('不允许关闭断言')
    root=Path(tempfile.mkdtemp(prefix='no-catalog-',dir=DESKTOP/'.build'))
    print('review root',root.name,flush=True)
    app=root/'deepseek-agent'/'desktop'
    core=root/'trading-core'
    clone(CORE,PRIOR_CORE,core)
    clone(DESKTOP.parent,PRIOR_APP,app.parent)
    for item in ['node_modules','packages/core/node_modules','packages/ui/node_modules','.build/readonly']:
        copy(CORE/item,core/item)
    for item in ['node_modules','trading-runtime/node_modules','.build/'+node,'.build/icons','.build/cargo',
                 '.build/resources/harness','.build/resources/node','.build/resources/trading/node_modules',
                 'dist/0.2.2-task15','dist/0.2.3','dist/0.3.1','dist/0.9.0']:
        copy(DESKTOP/item,app/item)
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
    assert (stage/tools).read_bytes()==(DESKTOP/'dist/0.10.0/MoneyAgent.app/Contents/Resources/runtime'/tools).read_bytes()
    for name in ['public-broker.mjs','ui.js','style.css','data-broker.mjs']:
        buf=(pin/name).read_bytes()
        assert not any(kw in buf for kw in [b'market_options',b'market_positioning',b'eapi.binance.com',b'dapi.binance.com',b'TRD_GRP_261'])
    present=[name for name in ['public-broker.mjs','broker.mjs'] if b'binance.' in (pin/name).read_bytes()]
    print('39-tool comparison complete. Baseline Binance markers:',present)
    if present:raise SystemExit('既有 39 项清单仍含币安，完整去域名未通过')
if __name__=='__main__':main()
