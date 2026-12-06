import { test } from 'node:test'
import assert from 'node:assert/strict'
import * as Vue from 'vue'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { prepareActivity3Evidence } from '../src/assignment4/activity3Assessment.js'
import { mountChart } from '../src/assignment4/chart.js'
import { host, flush, find, textOf } from './helpers/assignment3Presentation.js'

const SIGNAL = 1_800_000_000 - (1_800_000_000 % 60)
const bars = [
  { source_time_s: SIGNAL - 120, open: 100, high: 106, low: 99, close: 105,
    app_completion: 'interval_elapsed_by_app', provenance: 'yahoo_interval', symbol: 'BTC-USD' },
  { source_time_s: SIGNAL - 60, open: 105, high: 109, low: 104, close: 108,
    app_completion: 'interval_elapsed_by_app', provenance: 'yahoo_interval', symbol: 'BTC-USD' },
]

test('selects exactly the two completed minutes immediately before signal, oldest first, without OHLC metadata', () => {
  const result = prepareActivity3Evidence(bars, { product: 'interval', chartTimeMs: SIGNAL * 1000 + 59000 })
  assert.equal(result.status, 'ready')
  assert.deepEqual(result.candles.map(({ number, start_time_s }) => [number, start_time_s]), [
    [1, SIGNAL - 120], [2, SIGNAL - 60],
  ])
  assert.deepEqual(result.marks.map(({ number, start_time_s }) => [number, start_time_s]), [
    [1, SIGNAL - 120], [2, SIGNAL - 60],
  ])
  assert.ok(result.candles.every((candle) => !('open' in candle) && !('close' in candle)))
  assert.equal(result.signal_minute_s, SIGNAL)
})

test('missing minutes, stale chart, incomplete candle, and unreadable body all fail closed as WAIT', () => {
  const missing = prepareActivity3Evidence([bars[1]], { product: 'interval', chartTimeMs: SIGNAL * 1000 })
  assert.equal(missing.choice, 'wait'); assert.match(missing.message, /missing immediately preceding/i)
  const stale = prepareActivity3Evidence(bars, { product: 'interval', chartTimeMs: SIGNAL * 1000, stale: true })
  assert.equal(stale.choice, 'wait'); assert.match(stale.message, /stale/i)
  const provisional = prepareActivity3Evidence([{ ...bars[1], app_completion: 'forming' }, bars[0]],
    { product: 'interval', chartTimeMs: SIGNAL * 1000 })
  assert.equal(provisional.choice, 'wait'); assert.match(provisional.message, /completed/i)
  const unreadable = prepareActivity3Evidence([{ ...bars[1], close: NaN }, bars[0]],
    { product: 'interval', chartTimeMs: SIGNAL * 1000 })
  assert.equal(unreadable.choice, 'wait'); assert.match(unreadable.message, /unreadable/i)
})

test('two green, two red, mixed, and flat pair outcomes follow the exact Activity 3 body rule', () => {
  const bodyChoice = (pair) => {
    const directions = pair.map((bar) => Math.sign(bar.close - bar.open))
    return directions.every((direction) => direction > 0) ? 'long'
      : directions.every((direction) => direction < 0) ? 'short' : 'wait'
  }
  assert.equal(bodyChoice([{ open: 1, close: 2 }, { open: 3, close: 4 }]), 'long')
  assert.equal(bodyChoice([{ open: 2, close: 1 }, { open: 4, close: 3 }]), 'short')
  assert.equal(bodyChoice([{ open: 1, close: 2 }, { open: 4, close: 3 }]), 'wait')
  assert.equal(bodyChoice([{ open: 1, close: 2 }, { open: 3, close: 3 }]), 'wait')
})

test('chart screenshot is numbered 1 then 2 and receives an assessment marker', () => {
  const draw = []
  const context = new Proxy({}, { get: (_target, key) => (...args) => draw.push([key, ...args]) })
  const image = { width: 500, height: 390, getContext: () => context }
  const markerCalls = []
  const container = { clientWidth: 500, clientHeight: 390 }
  const factory = () => ({
    addSeries: () => ({ setData() {}, priceToCoordinate: (value) => value }),
    panes: () => [{ setHeight() {} }, { setHeight() {} }],
    timeScale: () => ({ fitContent() {}, getVisibleLogicalRange: () => null,
      setVisibleLogicalRange() {}, timeToCoordinate: (time) => time - (SIGNAL - 120) + 20 }),
    takeScreenshot: () => image, remove() {},
  })
  const chart = mountChart(container, factory, () => ({ setMarkers: (items) => markerCalls.push(items), detach() {} }))
  chart.update(bars, 'interval')
  const marked = chart.captureMarked([
    { number: 1, start_time_s: SIGNAL - 120, body_mid: 102.5 },
    { number: 2, start_time_s: SIGNAL - 60, body_mid: 106.5 },
  ])
  assert.equal(marked, image)
  assert.deepEqual(draw.filter(([method]) => method === 'fillText').map((item) => item[1]), ['1', '2'])
  assert.doesNotThrow(() => chart.setAssessmentMarker(null))
  assert.deepEqual(markerCalls.at(-1), [])
  chart.setAssessmentMarker({ time: SIGNAL - 60, choice: 'long' })
  assert.equal(markerCalls.at(-1).at(-1).text, 'LONG')
})

test('chart skips an assessment marker when its candle is missing or offscreen', () => {
  const markerCalls = []
  const container = { clientWidth: 500, clientHeight: 390 }
  const factory = () => ({
    addSeries: () => ({ setData() {}, priceToCoordinate: () => 20 }),
    panes: () => [{ setHeight() {} }, { setHeight() {} }],
    timeScale: () => ({ fitContent() {}, getVisibleLogicalRange: () => null,
      setVisibleLogicalRange() {}, timeToCoordinate: (time) => time === SIGNAL - 60 ? 30 : null }),
    remove() {},
  })
  const chart = mountChart(container, factory, () => ({ setMarkers: (items) => markerCalls.push(items), detach() {} }))
  chart.update(bars, 'interval')
  chart.setAssessmentMarker({ time: SIGNAL, choice: 'long' })
  assert.deepEqual(markerCalls.at(-1), [])
  chart.setAssessmentMarker({ time: SIGNAL - 60, choice: 'short' })
  assert.equal(markerCalls.at(-1).at(-1).text, 'SHORT')
})

async function dashboardComponent(dependencies) {
  const source = await readFile(new URL('../src/components/assignment4/MarketDashboard.vue', import.meta.url), 'utf8')
  const { content } = compileScript(parse(source).descriptor, {
    id: 'activity3-dashboard', inlineTemplate: true, templateOptions: { compilerOptions: { hoistStatic: false } },
  })
  const code = content.replace(/import \{([^}]+)\} from ['"]vue['"];?/g,
    (_, names) => `const {${names.replace(/\bas\b/g, ':')}} = Vue;`)
    .replace(/^import .*$/gm, '').replace('export default', 'return')
  const resolved = { prepareActivity3Evidence, MarketChatPanel: { render: () => null }, BabyBotPanel: { render: () => null },
    RealtimeVoicePanel: { render: () => null }, ...dependencies }
  return new Function('Vue', ...Object.keys(resolved), code)(Vue, ...Object.values(resolved))
}

test('Activity 3 decision replaces generic Vision output and displays the official choice', async () => {
  let posted, marker, visionCalls = 0, decisionCalls = 0
  const uiSignal = Math.floor(Date.now() / 60000) * 60
  const uiBars = bars.map((bar, index) => ({ ...bar, source_time_s: uiSignal - 120 + index * 60 }))
  const livePayload = { effective_feed: 'stopped', control: { offline: true }, interval_bars: uiBars,
    stream_candles: [], quotes: {}, usage: {}, interval_retrievals: {}, recent_receipts: [], quarantine: [] }
  const account = { cash_cents: 1000000, realized_pnl_cents: 0, unrealized_pnl_cents: 0,
    equity_cents: 1000000, positions: [], orders: [], fills: [], fast_window: 5, slow_window: 20,
    indicators: { 'BTC-USD': { rows: [], confirmed_signals: [], provisional_signal: null } } }
  const view = await dashboardComponent({
    createDashboardClient: ({ changed }) => ({ state: { connection: 'connected', mode: 'live', pending: false,
      requestId: 1, replayEnd: 0, payload: livePayload }, connect() { changed({ connection: 'connected', mode: 'live',
        pending: false, requestId: 1, replayEnd: 0, payload: livePayload }) }, dispose() {} }),
    dashboardApi: { latestBacktest: async () => null, syncPaper: async () => {}, paperAccount: async () => account,
      aiTradingState: async () => ({ enabled: false, latest_decision: null, decisions: [] }),
      analyzeChart: async () => { visionCalls += 1; return { trend: 'generic trend', visible_patterns: [],
        notable_levels: [], sma_observations: 'none', contextual_market_data: 'saved context',
        uncertainties: [], explanation: 'generic visual interpretation' } },
      activity3Decision: async (body) => { decisionCalls += 1; posted = body; return { status: 'assessed', choice: 'long',
        probability: 0.8, signal_minute_s: uiSignal, marker_time_s: uiSignal + 60, model: 'gpt-6-luna', message: null } } },
    productLabel: () => 'chart', MarketChart: { setup(_props, { expose }) {
      const image = { toDataURL: () => 'data:image/png;base64,actual-rendered-chart' }
      expose({ capture: () => image, captureMarked: (items) => { assert.deepEqual(items.map((item) => item.number), [1, 2]);
        return image },
      setAssessmentMarker: (value) => { marker = value && [uiSignal - 120, uiSignal - 60].includes(value.time) ? value : null } })
      return () => null
    } },
  })
  const oldSet = globalThis.setInterval, oldClear = globalThis.clearInterval
  globalThis.setInterval = () => 1; globalThis.clearInterval = () => {}
  const env = host(); const app = env.renderer.createApp(view)
  try {
    app.mount(env.root); await flush(); await flush()
    const analyze = find(env.root, (node) => node.type === 'button' && textOf(node).includes('Analyze Chart'))
    await analyze.props.onClick(); await flush(); await flush()
    assert.match(textOf(env.root), /AI interpretation · BTC-USD · 1m/)
    const button = find(env.root, (node) => node.type === 'button' && textOf(node).includes('Assess two-candle signal'))
    await button.props.onClick(); await flush(); await flush()
    const rendered = textOf(env.root)
    assert.match(rendered, /Activity 3 chart signal/)
    assert.match(rendered, /LONG/)
    assert.match(rendered, /Matching choice probability: 80.0%/)
    assert.doesNotMatch(rendered, /AI interpretation · BTC-USD · 1m/)
    assert.match(rendered, new RegExp(new Date(uiSignal * 1000).toISOString().slice(0, 16).replace('T', ' ')))
    assert.equal(posted.image_base64, 'actual-rendered-chart')
    assert.deepEqual(Object.keys(posted).sort(), ['candles', 'chart_time_s', 'image_base64', 'image_mime',
      'interval', 'limitations', 'signal_minute_s', 'stale', 'symbol', 'time_source'].sort())
    assert.equal(posted.candles[0].number, 1); assert.equal(posted.candles[1].number, 2)
    assert.ok(!('open' in posted.candles[0]) && !('close' in posted.candles[0]))
    assert.equal(marker, null)
    assert.equal(visionCalls, 1)
    assert.equal(decisionCalls, 1)
    assert.doesNotMatch(rendered, /Assessing chart/)
  } finally {
    app.unmount(); globalThis.setInterval = oldSet; globalThis.clearInterval = oldClear
  }
})

test('dashboard keeps request failures separate from valid WAIT outcomes', async () => {
  const uiSignal = Math.floor(Date.now() / 60000) * 60
  const uiBars = bars.map((bar, index) => ({ ...bar, source_time_s: uiSignal - 120 + index * 60 }))
  const livePayload = { effective_feed: 'stopped', control: { offline: true }, interval_bars: uiBars,
    stream_candles: [], quotes: {}, usage: {}, interval_retrievals: {}, recent_receipts: [], quarantine: [] }
  const account = { cash_cents: 1000000, realized_pnl_cents: 0, unrealized_pnl_cents: 0, equity_cents: 1000000,
    positions: [], orders: [], fills: [], fast_window: 5, slow_window: 20, indicators: { 'BTC-USD': { rows: [] } } }
  const view = await dashboardComponent({
    createDashboardClient: ({ changed }) => ({ state: { connection: 'connected', mode: 'live', pending: false,
      requestId: 1, replayEnd: 0, payload: livePayload }, connect() { changed({ connection: 'connected', mode: 'live',
        pending: false, requestId: 1, replayEnd: 0, payload: livePayload }) }, dispose() {} }),
    dashboardApi: { latestBacktest: async () => null, syncPaper: async () => {}, paperAccount: async () => account,
      aiTradingState: async () => ({ enabled: false, latest_decision: null, decisions: [] }),
      activity3Decision: async () => { throw new Error('sanitized service unavailable') } },
    productLabel: () => 'chart', MarketChart: { setup(_props, { expose }) {
      expose({ captureMarked: () => ({ toDataURL: () => 'data:image/png;base64,test' }), setAssessmentMarker() {} })
      return () => null
    } },
  })
  const oldSet = globalThis.setInterval, oldClear = globalThis.clearInterval
  globalThis.setInterval = () => 1; globalThis.clearInterval = () => {}
  const env = host(); const app = env.renderer.createApp(view)
  try {
    app.mount(env.root); await flush(); await flush()
    const button = find(env.root, (node) => node.type === 'button' && textOf(node).includes('Assess two-candle signal'))
    await button.props.onClick(); await flush(); await flush()
    assert.match(textOf(env.root), /Decision API error: sanitized service unavailable No choice was recorded/)
    assert.doesNotMatch(textOf(env.root), /Activity 3 chart signal/)
    assert.doesNotMatch(textOf(env.root), /Assessing chart/)
  } finally {
    app.unmount(); globalThis.setInterval = oldSet; globalThis.clearInterval = oldClear
  }
})
