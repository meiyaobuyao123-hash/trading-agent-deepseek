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
    new=inventory(path)
    old31=inventory(DESKTOP/'dist/0.3.1/MoneyAgent.app/Contents/Resources/runtime/harness')
    assert set(new)==set(old31)
    assert {k for k in old31 if old31[k]!=new[k]}=={patch,'trading/trading-tools.mjs'}
    addition="                A 股、国内指数和 ETF 只用 cn_ 开头的工具，数据来自同花顺。\n                - 用户只说名字或 6 位数字时，先用 cn_search 查准代码。有多个结果就问用户。\n                - 说价格时写明是哪个交易日的数据。休市时说明这是上一个交易日的收盘价。\n                - 没有分钟线、买卖盘口和主力资金流。用户问到时直接说没有，不要用日线推测。\n                - 港股和美股行情还没接入。不要用网页上的价格代替。\n                - 涨停原因和异动原因是同花顺给的说法，不等于已证实的原因。你自己的推测要单独写明。\n                - 不能在 A 股下单。\n"
    assert (path/patch).read_text().replace(addition,'',1)==(DESKTOP/'dist/0.3.1/MoneyAgent.app/Contents/Resources/runtime/harness'/patch).read_text()
    assert len(previous)==43469
    assert set(new)==set(previous)|{'trading/trading-tools.mjs'}
    assert {k for k in previous if previous[k]!=new[k]}=={patch,'desktop-entry.mjs'}
    for k in (patch,'desktop-entry.mjs','trading/trading-tools.mjs'):
        assert new[k]==('file',digest(DESKTOP/'runtime'/k)),k
    print('0.2.3 Harness identical 43467, updated entry + preset, added trading-tools')
    return previous

def verify():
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
        assert src.resolve()==src and new[name]==('file',digest(src))
        print(name,src.stat().st_size,digest(src))
    host=(bundle/'trading/brand/lib/index.js').read_text()
    assert [s for s in host.splitlines() if not s.startswith('//')]==['export function apply() {}']
    assert 'scripts' not in json.loads((bundle/'trading/brand/package.json').read_bytes())
    info=plistlib.loads((RELEASE/'Contents/Info.plist').read_bytes())
    assert info['CFBundleIdentifier']+'.test'==TEST_ID
    assert info['CFBundleName']=='MoneyAgent' and info['CFBundleShortVersionString']=='0.4.0'
    assert info['LSApplicationCategoryType']=='public.app-category.finance'
    assert digest(RELEASE/'Contents/Resources/icon.icns')==digest(DESKTOP/'.build/icons/icon.icns')
    license_file=bundle/'node_modules/@deepseek-ai/dsh/LICENSE'
    assert 'MIT License' in license_file.read_text()
    print('metadata, icon, MIT, empty host passed',digest(license_file))


if __name__=='__main__':
    verify()
