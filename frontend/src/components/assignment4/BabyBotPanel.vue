<script setup>
import { onMounted, ref } from 'vue'
import { dashboardApi } from '../../assignment4/api.js'
import { isExplicitChartAssessmentRequest } from '../../assignment4/activity3Assessment.js'

const props = defineProps({
  symbol: { type: String, required: true },
  captureSnapshot: { type: Function, required: true },
  isSnapshotCurrent: { type: Function, required: true },
  onAssessment: { type: Function, required: true },
})

const conversationId = ref('')
const messages = ref([])
const input = ref('')
const pending = ref(false)
const error = ref('')
const starting = ref(false)
let nextId = 1
let generation = 0

async function newChat() {
  generation += 1
  starting.value = true
  pending.value = false
  conversationId.value = ''
  messages.value = []
  input.value = ''
  error.value = ''
  try {
    const result = await dashboardApi.createBabyBotConversation()
    conversationId.value = result.conversation_id
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : 'Could not start a new BabyBot conversation.'
  } finally {
    starting.value = false
  }
}

async function send() {
  const question = input.value.trim()
  if (!question || pending.value || !conversationId.value) return
  const requestGeneration = generation
  const requestConversation = conversationId.value
  const requestSymbol = props.symbol
  messages.value.push({ id: nextId++, role: 'user', text: question })
  input.value = ''
  pending.value = true
  error.value = ''
  try {
    const snapshot = isExplicitChartAssessmentRequest(question)
      ? await props.captureSnapshot() : null
    const result = await dashboardApi.babybotChat({
      conversation_id: requestConversation,
      message: question,
      chart_snapshot: snapshot?.request || null,
    })
    if (requestGeneration !== generation || requestConversation !== conversationId.value) return
    let oldSnapshot = false
    if (result.assessment) {
      oldSnapshot = !snapshot || !props.isSnapshotCurrent(snapshot)
      if (!oldSnapshot) props.onAssessment(result.assessment, snapshot)
    }
    messages.value.push({ id: nextId++, role: 'assistant', text: result.response,
      toolCalls: result.tool_calls || [], assessment: result.assessment || null,
      oldSnapshot: oldSnapshot || requestSymbol !== props.symbol })
  } catch (failure) {
    if (requestGeneration === generation && requestConversation === conversationId.value) {
      error.value = failure instanceof Error ? failure.message : 'BabyBot is unavailable. Please retry.'
    }
  } finally {
    if (requestGeneration === generation) pending.value = false
  }
}

function pretty(value) { return JSON.stringify(value, null, 2) }
function chartTime(value) { return value == null ? 'Unavailable' : new Date(value * 1000).toISOString().replace('T', ' ').replace('.000Z', ' UTC') }
function choiceProbability(value) { return value == null ? 'Unavailable' : `${(value * 100).toFixed(1)}%` }

onMounted(newChat)
</script>

<template>
  <section class="babybot" aria-labelledby="babybot-title">
    <header class="babybot-heading">
      <div>
        <span class="caption">OPENAI AGENT · READ ONLY</span>
        <h2 id="babybot-title">BabyBot</h2>
        <p>Ask about Activity 3 rules or explicitly request an assessment of the displayed chart. Chart assessments use the saved snapshot shown in each result.</p>
      </div>
      <button type="button" @click="newChat" :disabled="starting">New chat</button>
    </header>
    <p v-if="conversationId" class="babybot-conversation">Conversation {{ conversationId }}</p>
    <div class="babybot-log" role="log" aria-label="BabyBot conversation" aria-live="polite" :aria-busy="pending || starting">
      <p v-if="!messages.length && !pending" class="babybot-empty">
        {{ starting ? 'Starting a new conversation…' : 'No messages yet. Ask “What does WAIT mean?” or explicitly ask BabyBot to assess the chart.' }}
      </p>
      <article v-for="message in messages" :key="message.id" class="babybot-message" :class="message.role">
        <strong>{{ message.role === 'user' ? 'You' : 'BabyBot' }}</strong>
        <p>{{ message.text }}</p>
        <section v-if="message.assessment" class="babybot-assessment" aria-label="Actual chart assessment result">
          <strong>{{ message.assessment.ticker || 'Ticker unavailable' }} · {{ chartTime(message.assessment.chart_time_s) }}</strong>
          <span v-if="message.assessment.choice">{{ message.assessment.choice.toUpperCase() }} · probability {{ choiceProbability(message.assessment.probability) }}</span>
          <span v-else>{{ message.assessment.status }} · {{ message.assessment.message || 'No assessment result available.' }}</span>
          <small v-if="message.oldSnapshot">This belongs to the captured chart; it was not applied to the currently displayed chart.</small>
        </section>
        <details v-if="message.role === 'assistant'" class="babybot-trace">
          <summary>Tool calls and actual results ({{ message.toolCalls?.length || 0 }})</summary>
          <p v-if="!message.toolCalls?.length">No tool was called for this response.</p>
          <section v-for="(call, index) in message.toolCalls" :key="`${call.name}-${index}`">
            <h3>{{ call.name }}</h3>
            <strong>Arguments</strong>
            <pre>{{ pretty(call.arguments) }}</pre>
            <strong>Returned result</strong>
            <pre>{{ pretty(call.result) }}</pre>
          </section>
        </details>
      </article>
      <p v-if="pending" class="babybot-loading" role="status">BabyBot is checking the request…</p>
    </div>
    <p v-if="error" role="alert" class="notice error">{{ error }}</p>
    <form @submit.prevent="send">
      <label for="babybot-question">Message BabyBot</label>
      <textarea id="babybot-question" v-model="input" rows="3" maxlength="2000"
        :readonly="pending || starting" placeholder="What does WAIT mean?" />
      <div class="babybot-controls">
        <span>Chat history is held in backend memory for this conversation.</span>
        <button class="primary" type="submit" :disabled="pending || starting || !conversationId || !input.trim()">
          {{ pending ? 'Thinking…' : 'Send' }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.babybot { margin-top: 20px; padding: 22px 24px; border: 1px solid #dce2d4; border-radius: 13px; background: #fffefb; }
.babybot-heading { display: flex; align-items: start; justify-content: space-between; gap: 14px; }
.babybot h2 { margin: 5px 0 6px; }
.babybot-heading p,.babybot-conversation,.babybot-empty,.babybot-controls span { color: #74816f; font-size: 11px; line-height: 1.6; }
.babybot-log { display: grid; gap: 10px; max-height: 470px; overflow-y: auto; margin: 14px 0; padding: 12px; background: #f3f5ed; border-radius: 8px; }
.babybot-message { padding: 12px 14px; border: 1px solid #dfe5da; border-radius: 7px; background: #fffefb; white-space: pre-wrap; overflow-wrap: anywhere; }
.babybot-message.user { background: #e9f0e6; }
.babybot-message > p { margin: 6px 0; font-size: 12px; line-height: 1.6; }
.babybot-assessment { display: grid; gap: 4px; padding: 10px; margin-top: 9px; border-left: 3px solid #74856b; background: #f6f7ef; font-size: 11px; }
.babybot-assessment small { color: #8c6433; }
.babybot-trace { margin-top: 9px; font-size: 11px; }
.babybot-trace summary { cursor: pointer; color: #526c58; }
.babybot-trace section { margin: 9px 0; padding: 10px; background: #f4f5ef; }
.babybot-trace h3 { margin: 0 0 6px; }
.babybot-trace pre { max-height: 180px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 10px; }
.babybot form { display: grid; gap: 7px; }
.babybot label { font-size: 11px; font-weight: 600; }
.babybot textarea { width: 100%; resize: vertical; border: 1px solid #d4ded3; border-radius: 7px; padding: 10px; color: #243e37; background: white; }
.babybot textarea:focus-visible { outline: 3px solid #de9c36; outline-offset: 2px; }
.babybot-controls { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
@media (max-width: 720px) { .babybot { padding: 16px 12px; } .babybot-heading { align-items: center; } .babybot-controls { align-items: end; } }
</style>
