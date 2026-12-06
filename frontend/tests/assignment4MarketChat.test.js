import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import * as Vue from 'vue'
import { parse, compileScript } from '@vue/compiler-sfc'
import { host, flush, find, textOf } from './helpers/assignment3Presentation.js'

async function chatComponent(dashboardApi) {
  const source = await readFile(new URL('../src/components/assignment4/MarketChatPanel.vue', import.meta.url), 'utf8')
  const { content } = compileScript(parse(source).descriptor, {
    id: 'assignment4-market-chat', inlineTemplate: true,
    templateOptions: { compilerOptions: { hoistStatic: false } },
  })
  const code = content.replace(/import \{([^}]+)\} from ['"]vue['"];?/g,
    (_, names) => `const {${names.replace(/\bas\b/g, ':')}} = Vue;`)
    .replace(/^import .*$/gm, '').replace('export default', 'return')
  return new Function('Vue', 'dashboardApi', code)(Vue, dashboardApi)
}

test('market chat shows empty state, loading state, answer history, and evidence citation', async () => {
  const savedDocument = globalThis.Document
  const savedShadowRoot = globalThis.ShadowRoot
  globalThis.Document ||= class {}
  globalThis.ShadowRoot ||= class {}
  let finish
  const dashboardApi = { marketChat: async () => new Promise((resolve) => { finish = resolve }) }
  const component = await chatComponent(dashboardApi)
  const env = host(); const app = env.renderer.createApp(component, { symbol: 'ETH-USD' })
  app.mount(env.root); await flush()
  assert.match(textOf(env.root), /No questions yet/)
  const textarea = find(env.root, (node) => node.type === 'textarea')
  textarea.props['onUpdate:modelValue']('What is the latest saved candle?')
  await flush()
  const form = find(env.root, (node) => node.type === 'form')
  form.props.onSubmit({ preventDefault() {} })
  await flush()
  assert.match(textOf(env.root), /Checking saved workstation data/)
  assert.equal(find(env.root, (node) => node.type === 'div' && node.props.role === 'log').props['aria-busy'], true)
  finish({ answer: 'No saved ETH-USD candle is available.',
    citations: [{ id: 'workstation.availability', title: 'Workstation data availability · ETH-USD' }],
    data_status: 'unavailable', unavailable: ['No completed intervals.'] })
  await flush()
  assert.match(textOf(env.root), /What is the latest saved candle\?/)
  assert.match(textOf(env.root), /No saved ETH-USD candle is available/)
  assert.match(textOf(env.root), /Workstation data availability · ETH-USD/)
  assert.match(textOf(env.root), /unavailable data/)
  app.unmount()
  if (savedDocument === undefined) delete globalThis.Document
  if (savedShadowRoot === undefined) delete globalThis.ShadowRoot
})

test('market chat shows safe error and retains the question for retry', async () => {
  const savedDocument = globalThis.Document
  const savedShadowRoot = globalThis.ShadowRoot
  globalThis.Document ||= class {}
  globalThis.ShadowRoot ||= class {}
  const dashboardApi = { marketChat: async () => { throw new Error('Market assistant is unavailable.') } }
  const component = await chatComponent(dashboardApi)
  const env = host(); const app = env.renderer.createApp(component, { symbol: 'BTC-USD' })
  app.mount(env.root); await flush()
  const textarea = find(env.root, (node) => node.type === 'textarea')
  textarea.props['onUpdate:modelValue']('Explain my simulated account.')
  await flush()
  find(env.root, (node) => node.type === 'form').props.onSubmit({ preventDefault() {} })
  await flush()
  assert.match(textOf(env.root), /Market assistant is unavailable\. Check the connection and retry\./)
  assert.equal(textarea.props.readonly, false)
  assert.match(textOf(env.root), /Explain my simulated account\./)
  app.unmount()
  if (savedDocument === undefined) delete globalThis.Document
  if (savedShadowRoot === undefined) delete globalThis.ShadowRoot
})
