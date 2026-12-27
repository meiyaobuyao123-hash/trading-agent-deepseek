"""Test the official composed profile without mounting a real account."""
from pathlib import Path
import os
import re
import subprocess
from test_paths import DESKTOP, NODE, checked_run

KNOWN=set(Path(__file__).with_name('web-entries.txt').read_text().splitlines())
DISABLED=set('ui-brand-official preset-standard preset-ptc preset-minimal preset-cordis preset-chat ui-cua cua-runtime mcp-manager mcp-account ui-connector-account remote-connection device-hub ui-device-info creation-recommendations client-ui-creation-recommendations plugin-recommendations client-ui-plugin-recommendations action-cards client-ui-action-cards deepseek-chat-import session-log-deepseek ui-settings-session-log session-telemetry-otel desktop-product-telemetry product-analytics'.split())
def check(source):
    stack={}
    paths=set()
    for row in re.finditer(r'^( *)- id: ([^\n]+)',source,re.M):
        level=len(row[1])
        stack={d:v for d,v in stack.items() if d<level}
        stack[level]=row[2].strip()
        name='/'.join(stack.values())
        if name in paths:
            raise ValueError('重复配置 '+name)
        paths.add(name)
    if paths!=KNOWN:
        raise ValueError('新增 '+','.join(sorted(paths-KNOWN))+' 缺少 '+','.join(sorted(KNOWN-paths)))
    rows={r.splitlines()[0]:r for r in re.split('^- id: ',source,flags=re.M)[1:]}
    for item in sorted(DISABLED):
        assert re.search('^  disabled: true$',rows[item],re.M),item
        assert not re.search('^  group: true$',rows[item],re.M),item+' still a group'
    assert re.search('^  group: false$',rows['cua-runtime'],re.M),'cua-runtime must override group'
    for item in ('ui-cua','session-log-deepseek'):
        assert re.search('^    enabled: false$',rows[item],re.M),item
    assert re.search('^    default: trading$',rows['agent-preset-registry'],re.M)
    assert [k for k,v in rows.items() if k.startswith('preset-') and '\n  disabled: true' not in v]==['preset-trading']
    assert 'disabled: true' not in rows['ui-brand-moneyagent']
    assert 'brand/lib/index.js' in rows['ui-brand-moneyagent']
    assert 'tool-working-directory' not in rows
    assert re.findall('^      - id: (.*)$',rows['preset-trading'],re.M)==['time-context','tool-ask-user','tool-web','tool-market','compaction']
    for setting in ('search','fetch'):
        assert re.search('^          '+setting+': true$',rows['preset-trading'],re.M)
    required = 'auxiliary-model auxiliary-model-auto-review auxiliary-model-session-title auxiliary-model-timeline-report auxiliary-model-translation client-commands input-trigger session-environment session-search-sqlite ui-code-viewer'.split()
    for k in required:
        assert k in rows and not re.search('^  disabled: true$',rows[k],re.M), k
    search = rows['session-search-sqlite']
    assert re.search(r"""^    indexPath: ['"]:memory:['"]$""",search,re.M)
    assert re.search('^    warmup: true$',search,re.M)
    return len(paths)

if __name__=='__main__':
    if not __debug__:raise SystemExit('不得关闭断言')
    work=checked_run(os.environ['DSH_TEST_RUN'])/'composed'
    work.mkdir(mode=0o700)
    env={'PATH':str(NODE.parent)+':/usr/bin:/bin','LANG':'en_US.UTF-8'}
    for var,key in dict(DSH_HOME='profile',DSH_AGENTS_HOME='agents',XDG_CONFIG_HOME='config',
                        XDG_CACHE_HOME='cache',XDG_DATA_HOME='data',XDG_STATE_HOME='state',
                        TMPDIR='tmp',COREPACK_HOME='cache/corepack',npm_config_cache='cache/npm').items():
        (work/key).mkdir(parents=True)
        env[var]=str(work/key)
    root=DESKTOP/'.build/resources/harness'
    out=subprocess.run([NODE,root/'node_modules/@deepseek-ai/dsh/lib/bin.js','--profile','web',
                        '--dump-config','--patch',root/'trading/trading.patch.yml'],
                       cwd=work,env=env,capture_output=True,timeout=35,text=True)
    assert out.returncode==0,'官方配置合并失败'
    count=check(out.stdout)
    try:check(out.stdout+'\n- id: unexpected-synthetic\n')
    except ValueError as error:assert 'unexpected-synthetic' in str(error)
    else:raise AssertionError('未知组件没有触发失败')
    print('profile passed',count,'items, disabled',len(DISABLED),'unknown rejected')
