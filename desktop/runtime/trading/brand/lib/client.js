// Harness 的客户端模块由内置加载器解析，不依赖外部资源。
window.__ModuleLoader__.load({
  id: '@moneyagent/brand',
  factory(require) {
    const { jsx, jsxs } = require('react/jsx-runtime')
    const title = 'MoneyAgent'
    const language = 'zh-money'
    const busy = '当前会话已被占用，可能是另一个 MoneyAgent 正在运行，请退出后重试。'
    const translations = {
      conversation: { 'hero.headline': title, 'error.sessionInUse': busy },
      model: { 'error.sessionInUse': busy },
      'settings.models': {
        welcomeBody: 'MoneyAgent 目前是预览版，只能查询和分析，还不能下单。\n\n聊天和工具由 DeepSeek 开源的 Harness 提供。行情和分析仅供参考，请自己判断。',
      },
      'settings.account': {
        backToHarness: '返回 MoneyAgent',
        settingsSignedOutTitle: '当前未登录 DeepSeek 账号',
        settingsSignedOutDescription: '登录 DeepSeek 账号获取专属 API Key',
        quotaDescription: 'DeepSeek 账号没有可用额度时，MoneyAgent 无法开始新的任务。是否前往充值？也可以稍后在“设置 → 账号与余额”里充值。',
        onboardingIntroduction: 'MoneyAgent 是你的个人交易研究助手，可以查行情、看资金费率、分析走势。',
        onboardingCreditDescription: 'MoneyAgent 回答问题时，会按 DeepSeek 模型的用量扣除额度。请提前添加额度，避免中途中断。',
        onboardingNoCreditDescription: 'DeepSeek 账号没有可用额度时，MoneyAgent 无法开始新的任务。你可以稍后在“设置 → 账号与余额”里充值。',
        onboardingProcessDescription: '这只影响工作过程的展示方式，不影响 MoneyAgent 的能力。',
      },
    }

    // 尺寸来自槽位自身，侧栏为 24，首页为 34。
    function Logo({ size }) {
      const mark = jsxs('svg', {
        'aria-hidden': true, 'data-brand': 'moneyagent',
        width: size, height: size, viewBox: '0 0 32 32',
        children: [
          jsx('rect', { width: 32, height: 32, rx: 8, fill: '#0B1220' }),
          jsx('path', { d: 'M8 9h5M8 13h9M8 17h5M8 21h9', stroke: 'white', strokeWidth: 1.8, strokeLinecap: 'round' }),
          jsx('path', { d: 'M25 12l-5 3 5 3z', fill: '#4D82FF' }),
        ],
      })
      // 首页字行原高 32px。34px 标志上下各伸出 1px，不撑高标题和输入区。
      if (size !== 34) return mark
      return jsx('span', {
        style: { display: 'inline-flex', alignItems: 'center', width: size, height: 32 },
        children: mark,
      })
    }

    function Wordmark() {
      return jsx('span', {
        style: { fontSize: 18, fontWeight: 600, lineHeight: '24px', whiteSpace: 'nowrap', letterSpacing: '-0.01em' },
        children: title,
      })
    }

    function apply(ctx) {
      for (const [name, component] of [
        ['sidebar.brand.mark', Logo],
        ['sidebar.brand.name', Wordmark],
        ['conversation.hero.brand.mark', Logo],
      ]) {
        ctx.slots.inject(name, () => ctx.slots.register({ name }, component))
      }
      ctx.effect(() => ctx.locale.addLanguage({
        id: language, label: '中文（MoneyAgent）', fallback: 'zh',
      }), 'MoneyAgent 中文')
      for (const [namespace, messages] of Object.entries(translations)) {
        ctx.effect(() => ctx.locale.register(namespace, language, messages), 'MoneyAgent ' + namespace)
      }
      const selectChinese = ({ active }) => {
        if (active === 'zh') ctx.locale.setLocale(language)
      }
      ctx.on('locale/change', selectChinese)
      selectChinese(ctx.locale.getSnapshot())
    }

    return { inject: ['slots', 'locale'], apply }
  },
})
