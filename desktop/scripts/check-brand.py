"""Compare all 1.5 entries, plus only the specifically approved MoneyAgent resources."""
import hashlib
import difflib
import json
import os
import plistlib
from pathlib import Path
from test_paths import DESKTOP, RELEASE, TEST_ID

if not __debug__:
    raise SystemExit('断言不可关闭')

ref = DESKTOP/'dist/0.2.2-task15/DeepSeek Trading Agent.app/Contents/Resources/runtime/harness'
bundle = RELEASE/'Contents/Resources/runtime/harness'
patch = 'trading/trading.patch.yml'
extra = {'trading/brand/'+n for n in ('package.json','lib/index.js','lib/client.js')}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inventory(directory):
    assert directory.is_dir() and not directory.is_symlink()
    files = {}
    for p in directory.rglob('*'):
        rel = p.relative_to(directory).as_posix()
        if p.is_symlink():
            files[rel] = ('link',os.readlink(p))
        elif p.is_file():
            files[rel] = ('file',digest(p))
        else:
            assert p.is_dir(), rel
    return files


def verify_exchange_helper(current_runtime=None):
    path = 'trading/node_modules/@trading-agent/trading-core/dist/exchange-helper'
    previous, current = ref.parent / path, (current_runtime or bundle.parent) / path
    for file in (previous, current):
        assert file.is_file() and file.resolve() == file and os.access(file, os.X_OK), file
    assert digest(previous) == 'a0d022795cebad9fce16f2f0c5366e7f262c9655f53f1ddd7f6345265ac62978'
    assert previous.read_bytes() == current.read_bytes(), 'exchange-helper 与任务 1.5 对照包不同'
    print('exchange-helper identical', current.stat().st_size, digest(current))


def market_inventory(path):
    previous=inventory(DESKTOP/'dist/0.2.3/MoneyAgent.app/Contents/Resources/runtime/harness')
    base=DESKTOP/'dist/0.9.0/MoneyAgent.app/Contents/Resources/runtime/harness'
    new=inventory(base)
    old31=inventory(DESKTOP/'dist/0.3.1/MoneyAgent.app/Contents/Resources/runtime/harness')
    assert set(new)==set(old31)
    assert {k for k in old31 if old31[k]!=new[k]}=={patch,'trading/trading-tools.mjs'}
    old_patch=(DESKTOP/'dist/0.3.1/MoneyAgent.app/Contents/Resources/runtime/harness'/patch).read_text()
    import re
    assert old_patch.count('          - id: persona\n')==1
    assert (base/patch).read_text()==re.sub(r"          - id: persona\n.*?(?=          - id: time-context)", "",old_patch,flags=re.S)
    assert len(previous)==43469
    assert set(new)==set(previous)|{'trading/trading-tools.mjs'}
    assert {k for k in previous if previous[k]!=new[k]}=={patch,'desktop-entry.mjs'}
    current=inventory(path)
    locked=DESKTOP/'.build/resources/harness'
    src=DESKTOP/'runtime'
    # The new framework replaces the dependency tree, but only with that from the verified lock.
    expected=inventory(locked)
    assert current.keys()==expected.keys(),(sorted(current.keys()-expected.keys())[:3],sorted(expected.keys()-current.keys())[:3])
    for k,v in expected.items():
        assert current[k]==v or (v[0]=='link' and (path/k).is_file() and digest(path/k)==digest(locked/k)),k
    registry='trading/source-registry.mjs'
    assert current[registry]==('file',digest(path.parent/'trading/pinned/source-registry.mjs'))
    current.pop(registry)
    own={k for k in current if not k.startswith('node_modules/')}
    assert own=={k for k in new if not k.startswith('node_modules/')}
    for k in own:
        assert current[k]==('file',digest(src/k)),k
    assert {k for k in own if current[k]!=new[k]}=={patch,'desktop-entry.mjs','package.json','package-lock.json','trading/trading-tools.mjs','trading/brand/lib/client.js'}
    actual10=inventory(DESKTOP/'dist/0.10.0/MoneyAgent.app/Contents/Resources/runtime/harness')
    assert actual10.keys()==current.keys()
    assert {k for k in current if current[k]!=actual10[k]}=={'trading/trading-tools.mjs','trading/brand/lib/client.js'}
    marker=b'- id: agent-preset-registry'
    assert (path/patch).read_bytes()==(base/patch).read_bytes().replace(marker,b"- id: session-search-sqlite\n  config:\n    indexPath: ':memory:'\n    warmup: true\n"+marker)
    assert json.loads((path/'node_modules/@deepseek-ai/dsh/package.json').read_bytes())['version']=='0.4.0-rc.1'
    print('MoneyAgent verified registry + staged files',len(current),'only trading-tools and brand/client differ from 0.10.0')
    print('0.2.3 Harness identical 43467, updated entry + preset, added trading-tools')
    return previous

def verify(personal=False):
    verify_exchange_helper()
    old = inventory(ref)
    new = market_inventory(bundle)
    assert len(old) == 43466
    assert not old.keys()-new.keys(), '缺少原有路径'
    assert new.keys()-old.keys() == extra, '新增项不匹配'
    assert [k for k in old if old[k]!=new[k]] == [patch], '发现其他更改'
    assert old[patch][1] == 'bf60f288ffc511380bd1ee61cb5c72f1ee3b1591e0a8cb2fdcaeecc8e6ec700d'
    raw = (ref/patch).read_bytes()
    target = raw
    for a,b in [
        ('- id: agent-preset-registry','- id: ui-brand-official\n  disabled: true\n- id: agent-preset-registry'),
        ('- insert:\n','- insert:\n    - id: ui-brand-moneyagent\n      name: ./brand/lib/index.js\n'),
        ('你是用户的个人交易研究助手。','你叫 MoneyAgent，是用户的个人交易研究助手，使用 DeepSeek 的模型。'),
    ]:
        assert target.count(a.encode())==1
        target = target.replace(a.encode(),b.encode())
    assert new[patch][0]=='file'
    assert target==(DESKTOP/'dist/0.2.3/MoneyAgent.app/Contents/Resources/runtime/harness'/patch).read_bytes()
    print('baseline',len(old),'identical',len(old)-1,'patch',new[patch][1])
    print(''.join(difflib.unified_diff(raw.decode().splitlines(True),target.decode().splitlines(True),
                                       'task15/'+patch,'0.2.3/'+patch)))
    for name in sorted(extra):
        src=DESKTOP/'runtime'/name
        assert src.resolve()==src and digest(bundle/name)==digest(src)
        if name=='trading/brand/lib/client.js':
            assert new[name][1]!=digest(src) and 'M8 9h5' not in src.read_text()
        else:
            assert new[name]==('file',digest(src))
        print(name,src.stat().st_size,digest(src))
    host=(bundle/'trading/brand/lib/index.js').read_text()
    assert [s for s in host.splitlines() if not s.startswith('//')]==['export function apply() {}']
    assert 'scripts' not in json.loads((bundle/'trading/brand/package.json').read_bytes())
    info=plistlib.loads((RELEASE/'Contents/Info.plist').read_bytes())
    assert info['CFBundleIdentifier']==TEST_ID.removesuffix('.test')+('' if personal else '.licensetest')
    assert info['CFBundleName']=='MoneyAgent' and info['CFBundleShortVersionString']==json.loads((Path(__file__).resolve().parents[1]/'src-tauri/tauri.conf.json').read_text())['version']
    assert info['LSApplicationCategoryType']=='public.app-category.finance'
    assert digest(RELEASE/'Contents/Resources/icon.icns')==digest(DESKTOP/'.build/icons/icon.icns')==digest(DESKTOP/'assets/MoneyAgent.icns')
    license_file=bundle/'node_modules/@deepseek-ai/dsh/LICENSE'
    assert 'MIT License' in license_file.read_text()
    print('metadata, icon, MIT, empty host passed',digest(license_file))


if __name__=='__main__':
    verify(personal='--personal' in __import__('sys').argv)
