/**
 * autonomous-guard: hard no-question enforcement for /pcb autonomous runs.
 *
 * Listens to the session event feed to learn which sessions triggered /pcb
 * (bracket/fullwidth variants normalized) and what the latest assistant text
 * is. At the `agent/turn-stopping` boundary — the documented objection point —
 * if the final message asks the user a question / requests user action /
 * offers a choice menu / pushes waiting back to the user, the guard steers a
 * corrective notice (`agent.steer`), so the machine re-reads its inbox and
 * runs another step instead of closing the turn and waiting for the user.
 *
 * Root agents only (delegationDepth 0); subagent sessions never see a /pcb
 * trigger so they stay naturally out of scope. Breakers: per-turn cap,
 * cooldown, and a lifetime cap keep a corrective loop impossible.
 */

import { createUserMessage } from '@deepseek-ai/dsh-llm'

export const name = 'autonomous-guard'

const DEFAULT_PATTERNS = [
  // ends with a question mark (fullwidth or ascii)
  '[？?]\\s*[”\']?\\s*$',
  // permission requests / push work or waiting back to the user / choice menus
  '(要我继续|需要我继续|要不要|是否需要|是否继续|该选哪个|选哪个|你选哪|选择哪条|哪条路径|请告诉我|请打开|请检查|请查看|请决定|请确认|请选择|请提供|请给出|等你确认|等你选择|恢复后告诉我|告诉我之后|需要你确认|你来决定|由你决定)',
]

const FINAL_REPORT_MARKER = /(READY_FOR_PROTOTYPE|UNVERIFIED_DRAFT|BLOCKED)/

const CORRECTION =
  '【autonomous-guard 无提问铁律强制】你刚以提问或请求用户操作结束了回合，违反 /pcb 自主运行规则。'
  + '禁止向用户提问、请求许可、请求用户检查/打开/决定、给出选项菜单、或把等待抛回用户。立即继续执行：'
  + '①按《设计规格表》与验收标准自行决策，把选择与理由记入 run.json 的 assumptions；'
  + '②需要验证就用导出数据（网表/铜层/Gerber/计数）自动复核，或派 verifier worker，不要请用户查看；'
  + '③限流或失败就自动等待重试，并推进其他可并行阶段；'
  + '④只有确实无法假设且无法推进时，才输出 BLOCKED 终态报告（附已尝试的自动化清单），且必须先推进完所有可推进阶段。'
  + '现在直接继续任务本身，不要回应本提示，不要再提问。'

/** Extract text from a message content field (string or block array). */
function textOf(content) {
  if (typeof content === 'string') return content
  if (Array.isArray(content)) {
    return content.filter(b => b && b.type === 'text').map(b => (typeof b.text === 'string' ? b.text : '')).join('\n')
  }
  return ''
}

/**
 * Normalize the first token of a user message and return { cmd, rest } where
 * cmd is the bracket/fullwidth-slash-stripped command token.
 */
function firstToken(raw) {
  const trimmed = String(raw ?? '').trim()
  const spaceAt = trimmed.search(/\s/)
  const tokenRaw = spaceAt === -1 ? trimmed : trimmed.slice(0, spaceAt)
  const rest = spaceAt === -1 ? '' : trimmed.slice(spaceAt + 1)
  const token = tokenRaw.replace(/／/g, '/').replace(/^[【\[（("']+/g, '').replace(/[】\]）)"']+$/g, '').trim()
  return { token, rest: rest.replace(/[】\]）)"']+$/g, '').trim() }
}

export function apply(ctx, config) {
  config = config ?? {}
  const patterns = (Array.isArray(config.patterns) && config.patterns.length > 0 ? config.patterns : DEFAULT_PATTERNS)
    .map(source => {
      try {
        return new RegExp(source)
      } catch {
        return null
      }
    })
    .filter(Boolean)
  const maxSteersPerTurn = Number.isInteger(config.maxSteersPerTurn) ? config.maxSteersPerTurn : 2
  const cooldownMs = typeof config.steerCooldownMs === 'number' ? config.steerCooldownMs : 45000
  const totalCap = Number.isInteger(config.totalSteerCap) ? config.totalSteerCap : 12

  /** Per-session fold state. */
  const sessions = new Map()

  function stateFor(id) {
    let st = sessions.get(id)
    if (!st) {
      st = { pcb: false, hasReq: false, depth: 0, cwd: '', lastText: '', lastSteerTurn: -1, steersThisTurn: 0, total: 0, lastSteerAt: 0 }
      sessions.set(id, st)
    }
    return st
  }

  ctx.on('session/event', (session, event) => {
    try {
      if (!session || !event) return
      const st = stateFor(session.id)
      const data = event.data
      if (event.type === 'session') {
        st.depth = Number(data?.delegationDepth ?? event.delegationDepth ?? 0)
        st.cwd = String(data?.cwd ?? event.cwd ?? '')
      } else if (event.type === 'user/message') {
        const text = textOf(data?.message?.content ?? data?.content)
        if (!text) return
        const { token, rest } = firstToken(text)
        if (token === '/pcb') {
          st.pcb = true
          if (rest.length > 0) st.hasReq = true
        }
      } else if (event.type === 'assistant/message') {
        st.lastText = textOf(data?.message?.content ?? data?.content)
      }
    } catch {
      // observation must never break the session feed
    }
  })

  ctx.on('agent/turn-stopping', payload => {
    try {
      const agent = payload?.agent
      if (!agent) return
      const st = stateFor(agent.session.id)
      if (!st.pcb || !st.hasReq) return
      if ((Number(st.depth) || 0) !== 0) return
      const text = String(st.lastText ?? '')
      if (text.length < 20) return
      if (FINAL_REPORT_MARKER.test(text)) return
      if (!patterns.some(re => re.test(text))) return
      const turn = Number(payload?.turn ?? -1)
      if (turn === st.lastSteerTurn) {
        st.steersThisTurn += 1
        if (st.steersThisTurn > maxSteersPerTurn) return
      } else {
        st.lastSteerTurn = turn
        st.steersThisTurn = 1
      }
      const now = Date.now()
      if (now - st.lastSteerAt < cooldownMs) return
      if (st.total >= totalCap) return
      st.total += 1
      st.lastSteerAt = now
      agent.steer(createUserMessage({
        content: [{ type: 'text', text: CORRECTION }],
        source: { kind: 'autonomous-guard', form: 'notice', summary: '无提问铁律违规，强制继续' },
      }))
    } catch {
      // enforcement must never break the turn boundary
    }
  })
}
