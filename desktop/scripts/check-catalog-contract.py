"""Offline literal contract audit for the aggregate repository's approved V1.2 text."""
from pathlib import Path
import re
import json
import sys
import hashlib
if not __debug__:raise SystemExit('不允许关闭断言')
root=Path(__file__).resolve().parents[1]
spec=Path(sys.argv[1]).read_text()
released=root/'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app/Contents/Resources/runtime'
path=Path('harness/trading/trading-tools.mjs')
old=(root/'dist/0.10.0/MoneyAgent.app/Contents/Resources/runtime'/path).read_text()
new=(released/path).read_text()
assert new==(root/'runtime/trading/trading-tools.mjs').read_text()
group=spec[spec.index('const source='):spec.index('\n];',spec.index('const source='))+3]
assert group in new
assert (lambda line:line in new)(next(s for s in old.splitlines() if s.startswith('const cryptoTail=')))
extra=spec[spec.index('const alertSource='):spec.index('\n- draft_alert')]
assert extra in new
prior=old[old.index('const cryptoTail='):old.index('  const allow=')]
changed=new[new.index('const cryptoTail='):new.index('  const allow=')]
for a,b in [
 ('const alertMarket=',extra+'\nconst alertMarket='),
 ('spot 加密现货','spot 现货和 bStocks'),
 ('币种简称如 BTC。','币种简称如 BTC，币安的股票、商品合约和代币用 market_search 返回的 symbol。'),
 ('symbol:alertSymbol,...condition','symbol:alertSymbol,source:alertSource,regularHoursOnly,...condition'),
 ('symbol:alertSymbol,direction','symbol:alertSymbol,source:alertSource,direction'),
 ("每次问现价都重新查。',{codes:secCodes}","每次问现价都重新查。source 是 binance 时只有买一价和卖一价，没有涨跌幅。',{codes:secCodes,source:pick('默认 futu 富途。用户点名币安，或者说没有富途时用 binance',['futu','binance'])}"),
 ('数据来自富途。回答写明','数据默认来自富途。回答写明数据来源、'),
 ('没连接时，请用户打开 OpenD','富途没连接时，请用户打开 OpenD')
]:
 assert prior.count(a)==1,a
 prior=prior.replace(a,b)
assert prior==changed
# code and date moved ahead of the contiguous V1.2 crypto group. Check them verbatim.
assert old[:old.index('const coin=')]+old[old.index('const code='):old.index('const crypto=[')]==new[:new.index('const source=')]
for folder in [released/'trading/pinned',released/'web']:
 tools=json.loads((folder/'entrances.json').read_bytes())['tools']
 assert len(set(tools))==len(tools)==44
 assert set(re.findall(r"\['(market_\w+)'",group))=={n for n in tools if n.startswith('market_')}
print('exact 9 market definitions + 8 prescribed edits, unchanged tail, 44 on each side',hashlib.sha256(group.encode()).hexdigest())
