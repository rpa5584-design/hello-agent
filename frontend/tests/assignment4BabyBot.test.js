import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import { host, flush, find, textOf } from './helpers/assignment3Presentation.js'
import { isExplicitChartAssessmentRequest } from '../src/assignment4/activity3Assessment.js'

async function babyBotComponent(dashboardApi) {
  const source = await readFile(new URL('../src/components/assignment4/BabyBotPanel.vue', import.meta.url), 'utf8')
  const { content } = compileScript(parse(source).descriptor, {
    id: 'assignment4-babybot', inlineTemplate: true,
    templateOptions: { compilerOptions: { hoistStatic: false } },
  })
  const code = content.replace(/import \{([^}]+)\} from ['"]vue['"];?/g,
    (_, names) => `const {${names.replace(/\bas\b/g, ':')}} = Vue;`)
    .replace(/^import .*$/gm, '').replace('export default', 'return')
  return new Function('Vue', 'dashboardApi', 'isExplicitChartAssessmentRequest', code)(
    Vue, dashboardApi, isExplicitChartAssessmentRequest)
}

test('BabyBot routes a WAIT definition to rules only and New chat clears local history', async () => {
  const savedDocument = globalThis.Document
  const savedShadowRoot = globalThis.ShadowRoot
  globalThis.Document ||= class {}
  globalThis.ShadowRoot ||= class {}
  let id = 0
  let captured = 0
  const api = {
    createBabyBotConversation: async () => ({ conversation_id: `conversation-${++id}` }),
    babybotChat: async (body) => ({ conversation_id: body.conversation_id,
      response: 'WAIT means evidence is mixed, flat, missing, unreadable, insufficient, or stale.',
      tool_calls: [{ name: 'read_decision_rules', arguments: {}, result: { wait: 'Exact Activity 3 definition' } }],
      assessment: null }),
  }
  const component = await babyBotComponent(api)
  const env = host(); const app = env.renderer.createApp(component, {
    symbol: 'BTC-USD', captureSnapshot: async () => { captured += 1; return null },
    isSnapshotCurrent: () => true, onAssessment: () => {},
  })
  app.mount(env.root); await flush()
  assert.match(textOf(env.root), /No messages yet/)
  assert.equal(isExplicitChartAssessmentRequest('What does WAIT mean in this app?'), false)
  const textarea = find(env.root, (node) => node.type === 'textarea')
  textarea.props['onUpdate:modelValue']('What does WAIT mean in this app?')
  await flush()
  find(env.root, (node) => node.type === 'form').props.onSubmit({ preventDefault() {} })
  await flush()
  assert.equal(captured, 0)
  assert.match(textOf(env.root), /WAIT means evidence is mixed/)
  assert.match(textOf(env.root), /read_decision_rules/)
  assert.match(textOf(env.root), /Exact Activity 3 definition/)
  find(env.root, (node) => node.type === 'button' && textOf(node).includes('New chat')).props.onClick()
  await flush()
  assert.match(textOf(env.root), /No messages yet/)
  assert.doesNotMatch(textOf(env.root), /Exact Activity 3 definition/)
  assert.match(textOf(env.root), /conversation-2/)
  app.unmount()
  if (savedDocument === undefined) delete globalThis.Document
  if (savedShadowRoot === undefined) delete globalThis.ShadowRoot
})

test('explicit BabyBot assessment shows its exact tool result and ignores a delayed old-chart result', async () => {
  const savedDocument = globalThis.Document
  const savedShadowRoot = globalThis.ShadowRoot
  globalThis.Document ||= class {}
  globalThis.ShadowRoot ||= class {}
  let finish
  let currentChart = true
  let applied = 'newer chart result'
  let captured = 0
  let submitted
  const api = {
    createBabyBotConversation: async () => ({ conversation_id: 'conversation-one' }),
    babybotChat: async (body) => {
      submitted = body
      return new Promise((resolve) => { finish = resolve })
    },
  }
  const component = await babyBotComponent(api)
  const snapshot = { key: 'old BTC chart', request: { symbol: 'BTC-USD', chart_time_s: 1800000000,
    image_mime: 'image/png', image_base64: 'marked-capture' } }
  const env = host(); const app = env.renderer.createApp(component, {
    symbol: 'BTC-USD', captureSnapshot: async () => { captured += 1; return snapshot },
    isSnapshotCurrent: () => currentChart, onAssessment: (result) => { applied = result.choice },
  })
  app.mount(env.root); await flush()
  assert.equal(isExplicitChartAssessmentRequest('Please assess the current BTC-USD chart using the Activity 3 two-candle rule.'), true)
  assert.equal(isExplicitChartAssessmentRequest('Compare that assessment with this one.'), true)
  const textarea = find(env.root, (node) => node.type === 'textarea')
  textarea.props['onUpdate:modelValue']('Please assess the current BTC-USD chart using the Activity 3 two-candle rule.')
  await flush()
  find(env.root, (node) => node.type === 'form').props.onSubmit({ preventDefault() {} })
  await flush()
  assert.equal(captured, 1)
  assert.deepEqual(submitted.chart_snapshot, snapshot.request)
  assert.match(textOf(env.root), /BabyBot is checking/)
  currentChart = false
  finish({ conversation_id: 'conversation-one',
    response: 'Activity 3 assessment for BTC-USD at 2027-01-15 08:00:00 UTC: LONG (matching probability: 83.0%).',
    tool_calls: [{ name: 'assess_chart', arguments: {}, result: { status: 'assessed', model: 'gpt-6-luna',
      ticker: 'BTC-USD', chart_time_s: 1800000000, choice: 'long', probability: 0.83 } }],
    assessment: { status: 'assessed', model: 'gpt-6-luna', ticker: 'BTC-USD',
      chart_time_s: 1800000000, choice: 'long', probability: 0.83, message: null } })
  await flush()
  assert.equal(applied, 'newer chart result')
  assert.match(textOf(env.root), /LONG · probability 83.0%/)
  assert.match(textOf(env.root), /not applied to the currently displayed chart/)
  assert.match(textOf(env.root), /assess_chart/)
  assert.match(textOf(env.root), /gpt-6-luna/)
  app.unmount()
  if (savedDocument === undefined) delete globalThis.Document
  if (savedShadowRoot === undefined) delete globalThis.ShadowRoot
})

test('BabyBot API failure remains visible and tool results are not fabricated', async () => {
  const savedDocument = globalThis.Document
  const savedShadowRoot = globalThis.ShadowRoot
  globalThis.Document ||= class {}
  globalThis.ShadowRoot ||= class {}
  const api = {
    createBabyBotConversation: async () => ({ conversation_id: 'conversation-fail' }),
    babybotChat: async () => { throw new Error('BabyBot is unavailable.') },
  }
  const component = await babyBotComponent(api)
  const env = host(); const app = env.renderer.createApp(component, {
    symbol: 'BTC-USD', captureSnapshot: async () => null,
    isSnapshotCurrent: () => true, onAssessment: () => assert.fail('failed request cannot assess'),
  })
  app.mount(env.root); await flush()
  const textarea = find(env.root, (node) => node.type === 'textarea')
  textarea.props['onUpdate:modelValue']('Assess the current chart.')
  await flush()
  find(env.root, (node) => node.type === 'form').props.onSubmit({ preventDefault() {} })
  await flush()
  assert.match(textOf(env.root), /BabyBot is unavailable/)
  assert.doesNotMatch(textOf(env.root), /LONG|SHORT|WAIT/)
  app.unmount()
  if (savedDocument === undefined) delete globalThis.Document
  if (savedShadowRoot === undefined) delete globalThis.ShadowRoot
})
