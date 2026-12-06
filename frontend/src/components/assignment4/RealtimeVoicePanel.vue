<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { dashboardApi } from '../../assignment4/api.js'
import { createRealtimeVoice } from '../../assignment4/realtimeVoice.js'

const props = defineProps({ symbol: { type: String, required: true }, timeframe: { type: String, default: '1m' } })
const configured = ref(null)
const status = ref('disconnected')
const pendingStatus = ref(true)
const statusError = ref('')
const connectionError = ref('')
const snapshotAt = ref('')
const sessionModel = ref('gemini-4-live')
const sessionSymbol = ref(props.symbol)
const transcript = ref([])
const connected = computed(() => status.value === 'connected')
const active = computed(() => status.value === 'connected' || status.value === 'connecting' || status.value === 'ending')
const voice = createRealtimeVoice({
  createSession: dashboardApi.createVoiceSession,
})

onMounted(async () => {
  try {
    const result = await dashboardApi.voiceStatus()
    configured.value = result.configured === true
  } catch (error) { statusError.value = error.message || 'Voice configuration status is unavailable.' }
  finally { pendingStatus.value = false }
})
onUnmounted(() => voice.disconnect())

function addTranscript(message) {
  const id = `${message.role}:${message.itemId}`
  const existing = transcript.value.find((item) => item.id === id)
  if (existing) {
    existing.text = message.final || message.replace ? message.text : existing.text + message.text
    existing.final = message.final
  } else transcript.value.push({ id, role: message.role, text: message.text, final: message.final })
  if (transcript.value.length > 100) transcript.value.splice(0, transcript.value.length - 100)
}

async function connect() {
  if (status.value === 'connecting' || connected.value || configured.value !== true) return
  connectionError.value = ''
  snapshotAt.value = ''
  sessionSymbol.value = props.symbol
  transcript.value = []
  await voice.connect({
    symbol: props.symbol,
    timeframe: props.timeframe,
    onStatus: (value) => { status.value = value },
    onError: (message) => { connectionError.value = message },
    onTranscript: addTranscript,
    onSession: (value) => { snapshotAt.value = value.snapshot_at; sessionModel.value = value.model },
  })
}

function disconnect() { voice.disconnect() }
</script>

<template>
  <section class="voice-panel" aria-label="Live voice assistant">
    <div class="voice-heading">
      <div>
        <span class="caption">LIVE AI VOICE SESSION</span>
        <h2>Voice Assistant</h2>
        <p>Ask about the workstation aloud. The assistant uses a timestamped saved snapshot and cannot trade or change settings.</p>
      </div>
      <span class="voice-status" :class="status" role="status">{{ status }}</span>
    </div>

    <p v-if="pendingStatus" class="voice-empty" role="status">Checking voice configuration…</p>
    <p v-else-if="configured === false" class="voice-empty" role="status">
      Gemini Live voice is not configured. Set <code>GEMINI_API_KEY</code> in the backend environment and restart the backend. The key is never sent to this browser.
    </p>
    <p v-else-if="statusError" class="notice error" role="alert">{{ statusError }}</p>
    <template v-else>
      <div class="voice-controls">
        <button class="primary" :disabled="active" @click="connect">{{ status === 'connecting' ? 'Connecting…' : 'Connect' }}</button>
        <button :disabled="!active" @click="disconnect">Disconnect</button>
        <span>Session instrument {{ sessionSymbol }} · {{ timeframe }} · {{ sessionModel }} · simulated data only</span>
      </div>
      <p v-if="connectionError" class="notice error" role="alert">{{ connectionError }}</p>
      <p v-if="snapshotAt" class="voice-snapshot" role="status">Workstation snapshot: {{ snapshotAt }} · may be stale; not guaranteed live.</p>
      <p v-if="!transcript.length" class="voice-empty">{{ status === 'ending' ? 'Gemini Live is closing this session. Disconnect to release the microphone.' : connected ? 'Speak naturally. Your voice and the assistant audio stream in real time.' : 'Connect to request microphone access and begin speech-to-speech conversation.' }}</p>
      <div v-else class="voice-transcript" role="log" aria-label="Voice transcript" aria-live="polite">
        <p v-for="item in transcript" :key="item.id" :class="item.role">
          <strong>{{ item.role === 'user' ? 'You' : 'Assistant' }}</strong> {{ item.text }}
          <span v-if="!item.final" class="transcript-live"> · live</span>
        </p>
      </div>
      <p class="voice-disclosure">Live Gemini AI speech-to-speech session over WebSocket. Microphone audio is sent to Gemini while connected. The assistant has no trading tools.</p>
    </template>
  </section>
</template>

<style scoped>
.voice-panel { margin-top: 20px; padding: 22px 24px; border: 1px solid #dce2d4; border-radius: 13px; background: #fffefb; }
.voice-heading { display: flex; justify-content: space-between; align-items: start; gap: 16px; }
.voice-heading h2 { margin: 5px 0 7px; }
.voice-heading p, .voice-empty, .voice-snapshot, .voice-disclosure, .voice-controls span { color: #74816f; font-size: 11px; line-height: 1.6; }
.voice-status { text-transform: capitalize; padding: 5px 10px; border-radius: 14px; background: #edf0e8; color: #61705b; font-size: 10px; }
.voice-status.connecting { background: #fff1d1; color: #85620c; }
.voice-status.connected { background: #e3f0e5; color: #286b47; }
.voice-status.error { background: #f7e6de; color: #914d3d; }
.voice-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin: 14px 0 8px; }
.voice-transcript { display: grid; gap: 4px; max-height: 280px; overflow-y: auto; margin: 12px 0; padding: 12px; border-radius: 8px; background: #f3f5ed; }
.voice-transcript p { margin: 0; padding: 8px; border-radius: 6px; background: white; font-size: 12px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.voice-transcript p.user { background: #e9f0e6; }
.voice-transcript strong { color: #405c4c; }
.transcript-live { color: #9a6a12; font-size: 9px; }
.voice-disclosure { margin-bottom: 0; }
@media (max-width: 720px) { .voice-panel { padding: 16px 12px; } .voice-heading { align-items: center; } }
</style>
