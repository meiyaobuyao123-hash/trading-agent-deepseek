"""Inspect the exact offline app tree used to create a release image."""
from pathlib import Path
import re
import sys

app = Path(sys.argv[1]).resolve(strict=True)
assert app.name == 'MoneyAgent.app'
broker = app / 'Contents/Resources/runtime/trading/pinned/data-broker.mjs'
table, = re.findall(rb'var table = \{([^}]+)\};\s*var protocolNumbers = Object.keys\(table\)', broker.read_bytes())
allowed = [
    (1001, 'InitConnect'), (1002, 'GetGlobalState'), (1003, 'Notify'), (1004, 'KeepAlive'),
    (2001, 'Trd_GetAccList'), (2101, 'Trd_GetFunds'), (2102, 'Trd_GetPositionList'),
    (2201, 'Trd_GetOrderList'), (3103, 'Qot_RequestHistoryKL'), (3104, 'Qot_RequestHistoryKLQuota'),
    (3202, 'Qot_GetStaticInfo'), (3203, 'Qot_GetSecuritySnapshot'), (3219, 'Qot_RequestTradeDate'),
    (3223, 'Qot_GetMarketState'), (3262, 'Qot_GetSearchQuote')
]
rows = []
for row in table.strip().split(b','):
    code, name = re.fullmatch(rb'\s*(\d+):\s*"(\w+)"\s*', row).groups()
    rows.append((int(code), name.decode('ascii')))
assert rows == allowed
deny = (b'Trd_UnlockTrade', b'Trd_PlaceOrder', b'Trd_ModifyOrder', b'Trd_PlaceComboOrder',
        b'Trd_ReconfirmOrder', b'/openapi/ai/buy', b'/openapi/ai/redemption/v2/redeem',
        b'/openapi/ai/revoke', b'/openapi/ai/tradeaccount/create')
n = total = 0
for path in app.rglob('*'):
    if path.is_symlink():
        assert path.resolve(strict=True).is_relative_to(app), 'outside bundle'
        continue
    if not path.is_file():
        continue
    n += 1
    with path.open('rb') as stream:
        carry = b''
        while block := stream.read(1024 * 1024):
            total += len(block)
            data = carry + block
            for marker in deny:
                assert marker not in data, path.relative_to(app)
            carry = data[-64:]
assert n > 43000
print('2C-1 OK', len(rows), 'read-only protocols, inspected', n, 'files,', total, 'bytes')
