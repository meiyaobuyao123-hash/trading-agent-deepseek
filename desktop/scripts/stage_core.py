"""Stage the pinned source for offline builds without editing any installed package."""
import json
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

TRADE_SHA = '0b0f63b7ff4781139984bd11257a1dc5172757fc5d29df48a0383cba3d53d2dd'


def clear_build_helper(directory):
    # A frozen 0500 copy cannot be overwritten by the next Tauri build.
    # Only discard a verified duplicate in a generated directory, never the pin.
    target = directory / 'trade-helper'
    if target.resolve() != target:
        raise ValueError('交易助手构建目录不能为链接')
    if not target.exists():
        return
    if (not target.is_file() or target.stat().st_nlink != 1
            or hashlib.sha256(target.read_bytes()).hexdigest() != TRADE_SHA):
        raise ValueError('旧构建的交易助手未通过指纹核对')
    target.unlink()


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
        if personal:
            if hashlib.sha256((repo/'.build/pinned/trade-helper').read_bytes()).hexdigest() != TRADE_SHA:
                raise ValueError('交易助手封存件指纹不一致')
            clear_build_helper(repo/'dist')
        subprocess.run([node,repo/'scripts/build.mjs'],cwd=repo,env=env,check=True)
    else:
        repo=root/'trading-runtime/node_modules/@trading-agent/trading-core'
    shutil.copy2(repo/'dist/source-registry.mjs',out/'source-registry.mjs')
    shutil.copy2(repo/'dist/source-registry.mjs',trading.parent/'harness/trading/source-registry.mjs')
    shutil.copy2(root/'trading-runtime/package.json',trading/'package.json')
    clear_build_helper(out)
    # cargo test also stages the same resource in the debug target.
    clear_build_helper(root/'target/debug/runtime/trading/pinned')
    clear_build_helper(root/'target/aarch64-apple-darwin/release/runtime/trading/pinned')
    if personal:
        helper=repo/'dist/trade-helper'
        if hashlib.sha256(helper.read_bytes()).hexdigest()!=TRADE_SHA:
            raise ValueError('交易助手指纹不一致')
        shutil.copy2(helper,out/'trade-helper')
        renewal=repo/'.build/pinned/renew-helper'
        if hashlib.sha256(renewal.read_bytes()).hexdigest()!='b306ea306b174610fe50665aebf3f1b2c346a8b4120ed8febdc0a077dd84daae':
            raise ValueError('轮换助手身份无效')
        copy=out/'renew-helper'
        if copy.exists() and (copy.is_symlink() or copy.read_bytes()!=renewal.read_bytes()):
            raise ValueError('轮换助手缓存异常')
        if not copy.exists():shutil.copy2(renewal,copy)
        copy.chmod(0o700)
    elif (out/'renew-helper').exists():
        raise ValueError('隔离构建不能混用个人轮换助手')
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
