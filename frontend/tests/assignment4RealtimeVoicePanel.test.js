import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import { host, flush, find, textOf } from './helpers/assignment3Presentation.js'

async function voicePanel(dashboardApi, createRealtimeVoice) {
  const source = await readFile(new URL('../src/components/assignment4/RealtimeVoicePanel.vue', import.meta.url), 'utf8')
  const { content } = compileScript(parse(source).descriptor, {
    id: 'assignment4-voice-panel', inlineTemplate: true,
    templateOptions: { compilerOptions: { hoistStatic: false } },
  })
  const code = content.replace(/import \{([^}]+)\} from ['"]vue['"];?/g,
    (_, names) => `const {${names.replace(/\bas\b/g, ':')}} = Vue;`)
    .replace(/^import .*$/gm, '').replace('export default', 'return')
  return new Function('Vue', 'dashboardApi', 'createRealtimeVoice', code)(Vue, dashboardApi, createRealtimeVoice)
}

test('voice panel clearly reports missing API configuration and never offers Connect', async () => {
  const component = await voicePanel({ voiceStatus: async () => ({ configured: false }) }, () => ({
    connect() { throw new Error('not used') }, disconnect() {},
  }))
  const env = host(); const app = env.renderer.createApp(component, { symbol: 'BTC-USD' })
  app.mount(env.root); await flush()
  assert.match(textOf(env.root), /Live voice is not configured/)
  assert.match(textOf(env.root), /GEMINI_API_KEY/)
  assert.equal(find(env.root, (node) => node.type === 'button' && textOf(node).includes('Connect')), undefined)
  app.unmount()
})

test('voice panel exposes connection, snapshot, transcript, and disconnect states', async () => {
  let connectOptions, disconnects = 0
  const api = { voiceStatus: async () => ({ configured: true }),
    createVoiceSession: async () => ({}) }
  const createVoice = () => ({
    async connect(options) {
      connectOptions = options
      options.onStatus('connecting'); options.onSession({ model: 'gemini-4-live', snapshot_at: '2026-12-03T12:00:00Z' })
      options.onStatus('connected')
      options.onTranscript({ role: 'user', itemId: 'one', text: 'How is BTC?', final: true })
      options.onTranscript({ role: 'assistant', itemId: 'two', text: 'Here is the saved snapshot.', final: true })
    },
    disconnect() { disconnects++; connectOptions?.onStatus('disconnected') },
  })
  const component = await voicePanel(api, createVoice)
  const env = host(); const app = env.renderer.createApp(component, { symbol: 'BTC-USD', timeframe: '1m' })
  app.mount(env.root); await flush()
  assert.match(textOf(env.root), /disconnected/)
  find(env.root, (node) => node.type === 'button' && textOf(node).includes('Connect')).props.onClick()
  await flush()
  assert.deepEqual([connectOptions.symbol, connectOptions.timeframe], ['BTC-USD', '1m'])
  assert.match(textOf(env.root), /connected/)
  assert.match(textOf(env.root), /snapshot: 2026-12-03T12:00:00Z/)
  assert.match(textOf(env.root), /gemini-4-live/)
  assert.match(textOf(env.root), /sent to Gemini/)
  assert.match(textOf(env.root), /How is BTC\?/)
  assert.match(textOf(env.root), /Here is the saved snapshot/)
  find(env.root, (node) => node.type === 'button' && textOf(node).includes('Disconnect')).props.onClick()
  await flush()
  assert.equal(disconnects, 1)
  assert.match(textOf(env.root), /disconnected/)
  app.unmount()
})

test('voice panel keeps the session controls active while Gemini announces goAway', async () => {
  const component = await voicePanel({ voiceStatus: async () => ({ configured: true }) }, () => ({
    async connect(options) { options.onStatus('connected'); options.onStatus('ending') },
    disconnect() {},
  }))
  const env = host(); const app = env.renderer.createApp(component, { symbol: 'BTC-USD' })
  app.mount(env.root); await flush()
  find(env.root, (node) => node.type === 'button' && textOf(node).includes('Connect')).props.onClick()
  await flush()
  assert.match(textOf(env.root), /closing this session/)
  assert.equal(find(env.root, (node) => node.type === 'button' && textOf(node).includes('Connect')).props.disabled, true)
  assert.equal(find(env.root, (node) => node.type === 'button' && textOf(node).includes('Disconnect')).props.disabled, false)
  app.unmount()
})
