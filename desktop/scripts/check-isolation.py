"""Deny literal production identifiers outside single, reviewed source lines."""
import re
from test_paths import CORE, DESKTOP, TEST_ID

ident = TEST_ID.removesuffix('.test')
pattern = re.compile(re.escape(ident)+r'(?!\.test(?:$|[^\w.-]))', re.I)
# Exceptions are exact lines, not file exemptions. No path exception for a launch.
exceptions = {
    ('desktop/scripts/test_paths.py', "root = SUPPORT / '"+ident+"'"): '隔离-10 只读取目录元数据',
    ('desktop/src-tauri/src/trading.rs', 'let data = home.join("Library/Application Support/'+ident+'");'): '隔离-6 正式路径的纯字符串断言',
    ('desktop/src-tauri/src/trading.rs', 'let mut child=Command::new(node).arg(entry).arg(data).arg("'+ident+'").arg(package.join("exchange-helper"))'): '隔离-7 宿主原有的 Broker 产品标识',
    ('core/scripts/keychain-roundtrip.mjs',"['deepseek','"+ident+"',path.join(parent,'deepseek-agent/desktop/.build/resources/trading/node_modules/@trading-agent/trading-core/dist/exchange-helper')]]){"): '历史原生组件随机项测试，独立套件不运行跨产品脚本',
    ('core/scripts/release-broker-deepseek.mjs',"const client=new BrokerClient(node,fixtureBroker,data,'"+ident+"','unused');"): '隔离-7 仅传给合成 Broker 的标识',
    ('core/packages/core/test/native.test.ts',"const c=new NativeCredentials('/synthetic','"+ident+"');"): '仅在模拟进程中断言原生协议',
}
def check(label,source):
    seen=set()
    for i,line in enumerate(source.splitlines(),1):
        if not pattern.search(line):
            continue
        key=label,line.strip()
        if key not in exceptions or key in seen:
            raise ValueError(f'未授权正式路径 {label} 行 {i}')
        seen.add(key)
    return seen

def main():
    seen=set()
    for name,base,folders in [('desktop',DESKTOP,['scripts','src-tauri/src','src-tauri/tests']),
                             ('core',CORE,['scripts','packages/core/test','packages/ui/test'])]:
        for sub in folders:
            for p in (base/sub).rglob('*'):
                if p.suffix not in ('.rs','.m','.js','.mjs','.ts','.tsx','.sh','.swift','.py','.cjs','.command') or p.is_symlink():
                    continue
                seen.update(check(name+'/'+str(p.relative_to(base)),p.read_text()))
    if set(exceptions)!=seen:
        raise ValueError('静态规则有过期豁免，应重新审查')
    for injected in (ident, 'Library/Application Support/'+ident+'/diagnostics',ident+'/m1-validation'):
        try:
            check('injected.py','data = "' + injected + '"')
        except ValueError:
            continue
        raise AssertionError('未识别故意加入的正式路径')
    print('隔离-11 通过，逐行允许项',len(seen),'，反例拒绝 3/3')
if __name__=='__main__':
    main()
