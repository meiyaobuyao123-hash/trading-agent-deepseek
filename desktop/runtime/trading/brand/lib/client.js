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
      const mark = jsx('img', { 'aria-hidden': true, 'data-brand': 'moneyagent',
        width:size, height:size, alt:'', src:size<24?'data:image/svg+xml;base64,PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIzMiIgaGVpZ2h0PSIzMiIgdmlld0JveD0iMCAwIDMyIDMyIj48cmVjdCB3aWR0aD0iMzIiIGhlaWdodD0iMzIiIHJ4PSI3LjQiIGZpbGw9IiMwRTE3MkEiPjwvcmVjdD48ZyB0cmFuc2Zvcm09InRyYW5zbGF0ZSgxNiAxNikgc2NhbGUoLjkyKSB0cmFuc2xhdGUoLTE2IC0xNS42NSkiPjxkZWZzPjxjbGlwUGF0aCBpZD0ibWs4YyI+PHBhdGggZD0iTTQuNzAgMTEuMzZRNC43MCAxMC41MSA1LjU1IDEwLjUxTDkuMTUgMTAuNTFRMTAuMDAgMTAuNTEgMTAuNDIgMTEuMjVMMTMuOTggMTcuNDFRMTQuMTUgMTcuNzEgMTQuMzIgMTcuNDFMMjEuNTggNC44NFEyMi4wMCA0LjEwIDIyLjg1IDQuMTBMMjYuNDUgNC4xMFEyNy4zMCA0LjEwIDI3LjMwIDQuOTVMMjcuMzAgMjYuMzVRMjcuMzAgMjcuMjAgMjYuNDUgMjcuMjBMMjIuODUgMjcuMjBRMjIuMDAgMjcuMjAgMjIuMDAgMjYuMzVMMjIuMDAgMTMuNjNRMjIuMDAgMTMuMjkgMjEuODMgMTMuNThMMTcuMjIgMjEuNTZRMTYuODAgMjIuMzAgMTUuOTUgMjIuMzBMMTIuMzUgMjIuMzBRMTEuNTAgMjIuMzAgMTEuMDggMjEuNTZMMTAuMTcgMTkuOTlRMTAuMDAgMTkuNzAgMTAuMDAgMjAuMDRMMTAuMDAgMjYuMzVRMTAuMDAgMjcuMjAgOS4xNSAyNy4yMEw1LjU1IDI3LjIwUTQuNzAgMjcuMjAgNC43MCAyNi4zNVoiPjwvcGF0aD48L2NsaXBQYXRoPjwvZGVmcz48ZyBjbGlwLXBhdGg9InVybCgjbWs4YykiPjxwYXRoIGQ9Ik00LjcwIDEwLjUxTDEwLjAwIDEwLjUxTDEwLjAwIDI3LjIwTDQuNzAgMjcuMjBaIiBmaWxsPSIjRkZGRkZGIiBzdHJva2U9IiNGRkZGRkYiIHN0cm9rZS13aWR0aD0iLjE0Ij48L3BhdGg+PHBhdGggZD0iTTQuNzAgMTAuNTFMMTAuMDAgMTAuNTFMMTYuODAgMjIuMzBMMTEuNTAgMjIuMzBaIiBmaWxsPSIjRkZGRkZGIiBzdHJva2U9IiNGRkZGRkYiIHN0cm9rZS13aWR0aD0iLjE0Ij48L3BhdGg+PHBhdGggZD0iTTIyLjAwIDQuMTBMMjcuMzAgNC4xMEwyNy4zMCAyNy4yMEwyMi4wMCAyNy4yMFoiIGZpbGw9IiM3RkE2RkYiIHN0cm9rZT0iIzdGQTZGRiIgc3Ryb2tlLXdpZHRoPSIuMTQiPjwvcGF0aD48cGF0aCBkPSJNMTEuNTAgMjIuMzBMMTYuODAgMjIuMzBMMjcuMzAgNC4xMEwyMi4wMCA0LjEwWiIgZmlsbD0iIzdGQTZGRiIgc3Ryb2tlPSIjN0ZBNkZGIiBzdHJva2Utd2lkdGg9Ii4xNCI+PC9wYXRoPjwvZz48L2c+PC9zdmc+Cg==':'data:image/svg+xml;base64,PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI1MTIiIGhlaWdodD0iNTEyIiB2aWV3Qm94PSIwIDAgMzIgMzIiPjxkZWZzPjxsaW5lYXJHcmFkaWVudCBpZD0iYXA1ZyIgeDE9IjAiIHkxPSIwIiB4Mj0iMCIgeTI9IjEiPjxzdG9wIG9mZnNldD0iMCIgc3RvcC1jb2xvcj0iIzIyMzA0RiI+PC9zdG9wPjxzdG9wIG9mZnNldD0iLjUiIHN0b3AtY29sb3I9IiMxMDFBMzAiPjwvc3RvcD48c3RvcCBvZmZzZXQ9IjEiIHN0b3AtY29sb3I9IiMwODBEMTkiPjwvc3RvcD48L2xpbmVhckdyYWRpZW50PjxyYWRpYWxHcmFkaWVudCBpZD0iYXA1ciIgY3g9Ii44OCIgY3k9IjAiIHI9Ii44Ij48c3RvcCBvZmZzZXQ9IjAiIHN0b3AtY29sb3I9IiM0QzgwRkYiIHN0b3Atb3BhY2l0eT0iLjM0Ij48L3N0b3A+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjNEM4MEZGIiBzdG9wLW9wYWNpdHk9IjAiPjwvc3RvcD48L3JhZGlhbEdyYWRpZW50PjwvZGVmcz48cmVjdCB3aWR0aD0iMzIiIGhlaWdodD0iMzIiIHJ4PSI3LjQiIGZpbGw9InVybCgjYXA1ZykiPjwvcmVjdD48cmVjdCB3aWR0aD0iMzIiIGhlaWdodD0iMzIiIHJ4PSI3LjQiIGZpbGw9InVybCgjYXA1cikiPjwvcmVjdD48cmVjdCB4PSIuMTUiIHk9Ii4xNSIgd2lkdGg9IjMxLjciIGhlaWdodD0iMzEuNyIgcng9IjcuMjUiIGZpbGw9Im5vbmUiIHN0cm9rZT0iI0ZGRkZGRiIgc3Ryb2tlLW9wYWNpdHk9Ii4xNiIgc3Ryb2tlLXdpZHRoPSIuMyI+PC9yZWN0PjxnIHRyYW5zZm9ybT0idHJhbnNsYXRlKDE2IDE2KSBzY2FsZSguODYpIHRyYW5zbGF0ZSgtMTYgLTE1LjY1KSI+PGRlZnM+PGNsaXBQYXRoIGlkPSJtazZjIj48cGF0aCBkPSJNNC43MCAxMS4zNlE0LjcwIDEwLjUxIDUuNTUgMTAuNTFMOS4xNSAxMC41MVExMC4wMCAxMC41MSAxMC40MiAxMS4yNUwxMy45OCAxNy40MVExNC4xNSAxNy43MSAxNC4zMiAxNy40MUwyMS41OCA0Ljg0UTIyLjAwIDQuMTAgMjIuODUgNC4xMEwyNi40NSA0LjEwUTI3LjMwIDQuMTAgMjcuMzAgNC45NUwyNy4zMCAyNi4zNVEyNy4zMCAyNy4yMCAyNi40NSAyNy4yMEwyMi44NSAyNy4yMFEyMi4wMCAyNy4yMCAyMi4wMCAyNi4zNUwyMi4wMCAxMy42M1EyMi4wMCAxMy4yOSAyMS44MyAxMy41OEwxNy4yMiAyMS41NlExNi44MCAyMi4zMCAxNS45NSAyMi4zMEwxMi4zNSAyMi4zMFExMS41MCAyMi4zMCAxMS4wOCAyMS41NkwxMC4xNyAxOS45OVExMC4wMCAxOS43MCAxMC4wMCAyMC4wNEwxMC4wMCAyNi4zNVExMC4wMCAyNy4yMCA5LjE1IDI3LjIwTDUuNTUgMjcuMjBRNC43MCAyNy4yMCA0LjcwIDI2LjM1WiI+PC9wYXRoPjwvY2xpcFBhdGg+PGxpbmVhckdyYWRpZW50IGlkPSJtazZhIiBncmFkaWVudFVuaXRzPSJ1c2VyU3BhY2VPblVzZSIgeDE9IjE0LjE1IiB5MT0iMjIuMzAiIHgyPSIyNC42NSIgeTI9IjQuMTAiPjxzdG9wIG9mZnNldD0iMCIgc3RvcC1jb2xvcj0iIzJFNkJGRiI+PC9zdG9wPjxzdG9wIG9mZnNldD0iMC41IiBzdG9wLWNvbG9yPSIjNkU5QUZGIj48L3N0b3A+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjQTlDNUZGIj48L3N0b3A+PC9saW5lYXJHcmFkaWVudD48bGluZWFyR3JhZGllbnQgaWQ9Im1rNmIiIGdyYWRpZW50VW5pdHM9InVzZXJTcGFjZU9uVXNlIiB4MT0iNy44OCIgeTE9IjEyLjUxIiB4Mj0iMTQuMTUiIHkyPSIyMi4zMCI+PHN0b3Agb2Zmc2V0PSIwIiBzdG9wLWNvbG9yPSIjRkZGRkZGIj48L3N0b3A+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjQjRDMkRDIj48L3N0b3A+PC9saW5lYXJHcmFkaWVudD48bGluZWFyR3JhZGllbnQgaWQ9Im1rNmUiIGdyYWRpZW50VW5pdHM9InVzZXJTcGFjZU9uVXNlIiB4MT0iMjYuMzAiIHkxPSI1LjEwIiB4Mj0iMjYuMzAiIHkyPSIxOS4xMCI+PHN0b3Agb2Zmc2V0PSIwIiBzdG9wLWNvbG9yPSIjNEY4NEZGIj48L3N0b3A+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjN0ZBNkZGIj48L3N0b3A+PC9saW5lYXJHcmFkaWVudD48L2RlZnM+PGcgY2xpcC1wYXRoPSJ1cmwoI21rNmMpIj48cGF0aCBkPSJNNC43MCAxMC41MUwxMC4wMCAxMC41MUwxMC4wMCAyNy4yMEw0LjcwIDI3LjIwWiIgZmlsbD0iI0ZGRkZGRiIgc3Ryb2tlPSIjRkZGRkZGIiBzdHJva2Utd2lkdGg9Ii4xNCI+PC9wYXRoPjxwYXRoIGQ9Ik00LjcwIDEwLjUxTDEwLjAwIDEwLjUxTDE2LjgwIDIyLjMwTDExLjUwIDIyLjMwWiIgZmlsbD0idXJsKCNtazZiKSIgc3Ryb2tlPSJ1cmwoI21rNmIpIiBzdHJva2Utd2lkdGg9Ii4xNCI+PC9wYXRoPjxwYXRoIGQ9Ik0yMi4wMCA0LjEwTDI3LjMwIDQuMTBMMjcuMzAgMjcuMjBMMjIuMDAgMjcuMjBaIiBmaWxsPSJ1cmwoI21rNmUpIiBzdHJva2U9InVybCgjbWs2ZSkiIHN0cm9rZS13aWR0aD0iLjE0Ij48L3BhdGg+PHBhdGggZD0iTTExLjUwIDIyLjMwTDE2LjgwIDIyLjMwTDI3LjMwIDQuMTBMMjIuMDAgNC4xMFoiIGZpbGw9InVybCgjbWs2YSkiIHN0cm9rZT0idXJsKCNtazZhKSIgc3Ryb2tlLXdpZHRoPSIuMTQiPjwvcGF0aD48L2c+PC9nPjwvc3ZnPgo=' })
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
