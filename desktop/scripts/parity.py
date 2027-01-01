"""A2.5. Compare the shipped implementations, not a pair of hand-written declarations."""
import re
import json
import hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def require(condition,message):
    if not condition: raise ValueError(message)

def extract(text,start,end):
    require(text.count(start)==1 and text.count(end)==1,'入口结构变化')
    return text.split(start)[1].split(end)[0]

def check(runtime,web=None):
    web=web or runtime/'web'
    pin=runtime/'trading/pinned'
    methods=json.loads((pin/'entrances.json').read_bytes())
    require(methods==json.loads((web/'entrances.json').read_bytes()),'网页入口清单与宿主不一致')
    identity='@trading-agent/trading-core'
    for tree in (ROOT,ROOT/'trading-runtime'):
        pinned=json.loads((tree/'package.json').read_bytes())['dependencies'][identity].split('#')[-1]
        locked=json.loads((tree/'package-lock.json').read_bytes())
        require(re.fullmatch('[0-9a-f]{40}',pinned) and locked['packages']['']['dependencies'][identity].endswith('#'+pinned) and
            locked['packages']['node_modules/'+identity]['resolved'].endswith('#'+pinned),'共享层必须锁定完整提交')
        if tree==ROOT: target=pinned
        require(pinned==target,'两处锁定版本不一致')
    require((pin/'revision').read_text()==target,'打包的共享层版本不符')
    pins=ROOT/'.build/pins'/target
    if (pins/'personal').is_dir() and (pins/'personal/data-broker.mjs').read_bytes()==(pin/'data-broker.mjs').read_bytes():pins=pins/'personal'
    for file in ['trade-broker.mjs','broker.mjs','source-registry.mjs','provider-helper','NOTICE.txt','data-broker.mjs','entrances.json','ui.js','style.css','catalog-worker.mjs','public-broker.mjs','revision']:
        require((pins/file).read_bytes()==(pin/file).read_bytes(),'打包资源与锁定提交不一致 '+file)
    helper=pin/'trade-helper'
    if pins.name=='personal':
        require(helper.is_file() and helper.read_bytes()==(pins/'trade-helper').read_bytes() and
            hashlib.sha256(helper.read_bytes()).hexdigest()=='0b0f63b7ff4781139984bd11257a1dc5172757fc5d29df48a0383cba3d53d2dd','交易助手指纹变化')
    else:
        require(not helper.exists(),'非个人包不得有交易助手')
    require((ROOT/'trading-runtime/package.json').read_bytes()==(runtime/'trading/package.json').read_bytes(),'运行资源清单未同步')
    desktop=(ROOT/'frontend/app.js').read_text()
    browser=(web/'browser.js').read_text()
    for start,end in [('// .build/resources/trading/pinned/ui.js','// frontend/shared.ts'),('function useAccounts(','// frontend/shared.ts'),('var names = {','// frontend/shared.ts'),('function Shell(','function mountTradingShell('),('function mount(call,','var navigateAgent =')]:
        left,right=extract(desktop,start,end),extract(browser,start,end)
        require(left==right,'两端组件或适配器不同')
        print(start.split('(')[0],hashlib.sha256(left.encode()).hexdigest())
    for name,text in [('mac',desktop),('web',browser)]:
        raw=extract(text,'var entrances_default = {','};\nvar names2 =')
        embedded=json.loads('{'+re.sub(r'(?m)^(\s*)(\w+):',r'\1"\2":',raw)+'}')
        require(embedded==methods,name+' 编译清单不符')
        exposed=dict(re.findall(r'(\w+): \([^)]*\) => send\("(\w+)"',text))
        require(exposed=={m:m for m in methods['methods']},name+' 方法与清单不符')
        require('mountTradingShell(document.getElementById("trading-shell")' in text,name+' 缺少公共界面')
        print(name,json.dumps(embedded,ensure_ascii=False))
    source=(ROOT/'src-tauri/src/main.rs').read_text()
    require(re.findall(r'MenuItem::with_id\(app,"page-(\w+)"',source)==methods['pages'],'菜单与页面不一致')
    require(all(action in browser for action in methods['actions'] if action!='openSafari'),'网页缺少操作')
    require(all('"'+action+'"' in source for action in methods['actions'] if action.startswith('open')),'打开菜单缺失')
    server=(web/'server.mjs').read_text()
    require("contract.methods[data?.method]!=='direct'" in server,'缺少服务器白名单')
    for path in ['index.html','server.mjs']:
        require((ROOT/'web'/path).read_bytes()==(web/path).read_bytes(),path+' 未同步')
    for path in ['style.css','fonts/Geist-Variable.woff2','fonts/GeistMono-Variable.woff2']:
        require((web/path).read_bytes()==(ROOT/'frontend'/('trading.css' if path=='style.css' else path)).read_bytes(),path+' 不一致')
    face=ROOT/'frontend/typography'
    require((web/'typography/v7.css').read_bytes()==(face/'字体.css').read_bytes(),'字体样式不同步')
    def fontset(base):
        return {f.name:hashlib.sha256(f.read_bytes()).digest() for f in (base/'files').iterdir() if f.is_file()}
    require(len(fontset(face))==103 and fontset(face)==fontset(web/'typography'),'两端字库不一致')
    tool_path='harness/trading/trading-tools.mjs'
    tools=(runtime/tool_path).read_text()
    registry=(pin/'source-registry.mjs').read_text()
    require((runtime/'harness/trading/source-registry.mjs').read_text()==registry,'数据源登记表不同步')
    roster=re.search(r'var baseTools = (\[.*?\]);',registry,re.S)
    gated=re.search(r'var toolsFor = (\{.*?\});',registry,re.S)
    require(roster and gated and len(json.loads(roster[1]))==34 and sorted(json.loads(roster[1])+re.findall(r'"(\w+)"',gated[1]))==methods['tools'],'会话工具白名单与入口不一致')
    require(tools==(ROOT/'runtime/trading/trading-tools.mjs').read_text() and
            all(marker in tools for marker in ['agent.ctx.tools.restrict({allow:[...allow]})','dayUTC','asOfAgeMinutes','ratePct','名称带 Pct','cnTail','cryptoTail','openInterestUSD']),
            '两端行情工具、继承策略或单位约定不一致')
    broker=Path('node_modules')/identity/'dist/public-broker.mjs'
    require((pin/'style.css').read_bytes()==(web/'style.css').read_bytes(),'共享层样式未同步')
    for tree in (ROOT,ROOT/'trading-runtime'):
        for file in ('data-helper','data-broker.mjs'):
            path=broker.with_name(file)
            require((tree/path).read_bytes()==(ROOT/path).read_bytes(),'本地同花顺依赖不同步')
            ship=pin/file if file=='data-broker.mjs' and pins.name=='personal' else tree/path
            require(ship.read_bytes()==(runtime/'trading'/path).read_bytes(),'同花顺构建物不同步')
            if pins.name=='personal':require(b'__testDataFeed' not in ship.read_bytes(),'发现测试数据源')
    require(hashlib.sha256((runtime/'trading'/broker.with_name('data-helper')).read_bytes()).hexdigest()=='bc563da8106abe8940066362a89f89ec388773e1b6b2beea867ad91da063b1f0','data-helper 指纹变化')
    require('function ThsSection(' in desktop and extract(desktop,'function ThsSection(','function Shell(')==extract(browser,'function ThsSection(','function Shell('),'数据源界面不一致')
    patch=(runtime/'harness/trading/trading.patch.yml').read_text()
    require(re.findall(r'^    - id: preset-(.+)$',patch,re.M)==methods['presets'],'预设不一致')
    require(re.findall(r'^          - id: tool-(.+)$',patch,re.M)==['ask-user','web','market'] and
            'search: true\n              fetch: true' in patch and
            methods['tools']==["account_overview","ask_user_question","cn_candles","cn_dragon_tiger","cn_fundamentals","cn_limit_up","cn_news","cn_quote","cn_screen","cn_search","data_sources","draft_alert","draft_dca","draft_discard","draft_fund_redeem","draft_fund_subscribe","draft_grid","draft_order","draft_plan","draft_recurring","draft_rule","draft_update","ht_cohort_history","ht_cohort_now","ht_coin_positions","ht_wallet","journal_add","journal_close","journal_list","market_candles","market_funding_history","market_options","market_orderbook","market_overview","market_positioning","market_rank","market_search","market_session","plan_status","sec_candles","sec_market","sec_quote","sec_search","strategy_change","strategy_pause","strategy_status","strategy_stop","trade_orders","trade_status","web_fetch","web_search"],'工具不一致')
    require('<title>MoneyAgent</title>' in (web/'index.html').read_text(),'标签名称错误')
