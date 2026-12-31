"""Stage the pinned source for offline builds without editing any installed package."""
import json
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

def stage(root,env,node,cached,personal=False):
    trading=root/'.build/resources/trading'
    out=trading/'pinned'
    out.mkdir(exist_ok=True)
    target=json.loads((root/'package.json').read_bytes())['dependencies']['@trading-agent/trading-core'].split('#')[-1]
    if not re.fullmatch('[a-f0-9]{40}',target):
        raise ValueError('缺少共享层完整提交')
    if cached:
        repo=root.parents[1]/'trading-core'
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args],env=env)
        if git('rev-parse','HEAD').decode().strip()!=target or git('status','--porcelain','--','integrations','scripts/build.mjs','native','packages','tsconfig.build.json','tsconfig.json','package.json'):
            raise ValueError('共享层提交或构建源码不匹配')
        subprocess.run([node,repo/'scripts/build.mjs'],cwd=repo,env=env,check=True)
    else:
        repo=root/'trading-runtime/node_modules/@trading-agent/trading-core'
    shutil.copy2(repo/'dist/source-registry.mjs',out/'source-registry.mjs')
    shutil.copy2(repo/'dist/source-registry.mjs',trading.parent/'harness/trading/source-registry.mjs')
    shutil.copy2(root/'trading-runtime/package.json',trading/'package.json')
    if personal:
        helper=repo/'dist/trade-helper'
        if hashlib.sha256(helper.read_bytes()).hexdigest()!='4aa51b9e6492d2364eaebdd406107657d720bcbfd941c8ff306fd5f036a98c62':
            raise ValueError('交易助手指纹不一致')
        shutil.copy2(helper,out/'trade-helper')
    else:
        (out/'trade-helper').unlink(missing_ok=True)
    for file in ['trade-broker.mjs','broker.mjs','provider-helper','NOTICE.txt','data-broker.mjs','catalog-worker.mjs','public-broker.mjs','ui.js','style.css']:
        src='data-personal.mjs' if file=='data-broker.mjs' and personal else file
        shutil.copy2(repo/'dist'/src,out/file)
    shutil.copy2(repo/'packages/core/src/entrances.json',out/'entrances.json')
    (out/'revision').write_text(target)
    # The offline staging tree also contains a compatibility copy of our own
    # broker. Ship the same audited entry at both paths in a personal build.
    rel=Path('node_modules/@trading-agent/trading-core/dist/data-broker.mjs')
    destination=trading/rel
    if (destination.resolve()!=destination or destination.stat().st_nlink!=1
        or destination.samefile(root/rel) or destination.samefile(root/'trading-runtime'/rel)):
        raise ValueError('不能修改指向安装依赖的构建缓存')
    source=out/'data-broker.mjs' if personal else root/'trading-runtime'/rel
    if personal and b'__testDataFeed' in source.read_bytes():raise ValueError('个人包包含模拟行情')
    shutil.copy2(source,destination)
    cache=root/'.build/pins'/target
    if personal: cache=cache/'personal'
    cache.mkdir(parents=True,exist_ok=True)
    for file in out.iterdir():
        if not file.is_file() or file.is_symlink():raise ValueError('缓存中有异常文件')
        expected=cache/file.name
        if expected.exists() and expected.read_bytes()!=file.read_bytes():
            raise ValueError('同一提交的构建产物发生变化 '+file.name)
        if not expected.exists():shutil.copy2(file,expected)
    shutil.copytree(repo/'dist/types',root/'.build/types',dirs_exist_ok=True)
    subprocess.run([node,root/'scripts/frontend.mjs'],cwd=root,env=env,check=True)
