<script setup>
import { ref } from 'vue'
import { dashboardApi } from '../../assignment4/api.js'

const props = defineProps({ symbol: { type: String, required: true } })

const input = ref('')
const messages = ref([])
const pending = ref(false)
const error = ref('')
let nextId = 1

async function send() {
  const question = input.value.trim()
  if (!question || pending.value) return
  messages.value.push({ id: nextId++, role: 'user', text: question, citations: [] })
  pending.value = true
  error.value = ''
  try {
    const result = await dashboardApi.marketChat(props.symbol, question)
    messages.value.push({ id: nextId++, role: 'assistant', text: result.answer,
      citations: result.citations, dataStatus: result.data_status,
      unavailable: result.unavailable })
    input.value = ''
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : 'Market assistant is unavailable. Please retry.'
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <section class="market-chat" aria-labelledby="market-chat-title">
    <header>
      <div><span class="caption">WORKSTATION ASSISTANT · READ ONLY</span>
        <h2 id="market-chat-title">Ask about {{ symbol }}</h2>
        <p id="market-chat-hint">Answers use saved market observations, simulated account activity, and stored backtests. Each question is grounded in a fresh bounded snapshot; chat history stays in this page only.</p>
      </div>
    </header>
    <div class="market-chat-log" role="log" aria-label="Market assistant conversation" aria-live="polite" :aria-busy="pending">
      <p v-if="!messages.length && !pending" class="market-chat-empty">No questions yet. Ask about saved candles, SMA signals, the simulated paper account, AI decisions, orders, fills, or a stored backtest.</p>
      <article v-for="message in messages" :key="message.id" class="market-chat-message" :class="message.role">
        <strong>{{ message.role === 'user' ? 'You' : 'Market assistant' }}</strong>
        <p>{{ message.text }}</p>
        <div v-if="message.role === 'assistant'" class="market-chat-sources">
          <span v-for="source in message.citations" :key="source.id" class="market-chat-source">{{ source.title }}</span>
          <span class="market-chat-status">{{ message.dataStatus }} data</span>
          <span v-for="missing in message.unavailable" :key="missing" class="market-chat-missing">{{ missing }}</span>
        </div>
      </article>
      <p v-if="pending" class="market-chat-loading" role="status">Checking saved workstation data…</p>
    </div>
    <p v-if="error" class="notice error market-chat-error" role="alert">{{ error }} Check the connection and retry.</p>
    <form @submit.prevent="send">
      <label for="market-chat-question">Question</label>
      <textarea id="market-chat-question" v-model="input" maxlength="1000" rows="3"
        :readonly="pending" aria-describedby="market-chat-hint" placeholder="What do the latest completed candles show?" />
      <div class="market-chat-controls">
        <span>{{ input.length }}/1000 · saved data may be stale</span>
        <button class="primary" type="submit" :disabled="pending || !input.trim()">{{ pending ? 'Thinking…' : 'Ask assistant' }}</button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.market-chat { margin-top: 20px; padding: 22px 24px; border: 1px solid #dce2d4; border-radius: 13px; background: #fffefb; }
.market-chat h2 { margin-bottom: 6px; }
.market-chat header p, .market-chat-empty, .market-chat-controls span { color: #74816f; font-size: 11px; line-height: 1.6; }
.market-chat-log { display: grid; gap: 10px; max-height: 420px; overflow-y: auto; margin: 16px 0; padding: 12px; background: #f3f5ed; border-radius: 8px; }
.market-chat-message { padding: 12px 14px; border-radius: 7px; background: #fffefb; border: 1px solid #dfe5da; white-space: pre-wrap; overflow-wrap: anywhere; }
.market-chat-message.user { background: #e9f0e6; }
.market-chat-message p { margin: 6px 0; font-size: 12px; line-height: 1.65; }
.market-chat-message strong { font-size: 11px; color: #405c4c; }
.market-chat-sources { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 9px; }
.market-chat-source, .market-chat-status, .market-chat-missing { padding: 4px 7px; border-radius: 12px; background: #edf0e8; color: #65745e; font-size: 9px; }
.market-chat-status { background: #e3f0e5; color: #286b47; }
.market-chat-missing { background: #f5ebd6; color: #806730; }
.market-chat-loading { font-size: 11px; color: #637b64; }
.market-chat form { display: grid; gap: 7px; }
.market-chat label { font-size: 11px; font-weight: 600; }
.market-chat textarea { width: 100%; resize: vertical; border: 1px solid #d4ded3; border-radius: 7px; padding: 10px; color: #243e37; background: white; }
.market-chat textarea:focus-visible { outline: 3px solid #de9c36; outline-offset: 2px; }
.market-chat-controls { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
@media (max-width: 720px) { .market-chat { padding: 16px 12px; } .market-chat-controls { align-items: end; } }
</style>
