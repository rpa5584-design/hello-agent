import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRealtimeVoice } from '../src/assignment4/realtimeVoice.js'

function pcmBase64(samples) {
  const bytes = new Uint8Array(samples.length * 2)
  const view = new DataView(bytes.buffer)
  samples.forEach((sample, index) => view.setInt16(index * 2, sample, true))
  return btoa(String.fromCharCode(...bytes))
}

function harness(options = {}) {
  const calls = [], statuses = [], errors = [], transcript = []
  const tracks = [{ stopCount: 0, stop() { this.stopCount++ } }]
  const timers = { next: 1, callbacks: new Map(), cleared: [],
    setTimeout(callback) { const id = this.next++; this.callbacks.set(id, callback); return id },
    clearTimeout(id) { this.cleared.push(id); this.callbacks.delete(id) } }
  let permissionCalls = 0

  class FakeSource {
    constructor() { this.startCalls = []; this.stops = 0; this.connections = [] }
    connect(node) { this.connections.push(node) }
    disconnect() { this.disconnected = true }
    start(time) { this.startCalls.push(time) }
    stop() { this.stops++ }
  }

  class FakeAudioContext {
    static instances = []
    constructor() {
      this.sampleRate = options.sampleRate || 16000
      this.currentTime = 0
      this.state = 'running'
      this.destination = { destination: true }
      this.closed = 0
      this.buffers = []
      this.sources = []
      this.processor = null
      FakeAudioContext.instances.push(this)
    }
    async resume() { this.resumed = true }
    async close() { this.closed++; this.state = 'closed' }
    createMediaStreamSource(stream) {
      this.mediaSource = { stream, connect: (node) => { this.mediaTarget = node }, disconnect() { this.disconnected = true } }
      return this.mediaSource
    }
    createScriptProcessor(size, inputs, outputs) {
      this.processor = { size, inputs, outputs, onaudioprocess: null,
        connect: (node) => { this.processorTarget = node }, disconnect() { this.disconnected = true } }
      return this.processor
    }
    createBuffer(channels, length, sampleRate) {
      const samples = Array.from({ length: channels }, () => new Float32Array(length))
      const buffer = { duration: length / sampleRate,
        getChannelData: (channel) => samples[channel], sampleRate }
      this.buffers.push(buffer)
      return buffer
    }
    createBufferSource() {
      const source = new FakeSource()
      this.sources.push(source)
      return source
    }
  }

  class FakeWebSocket {
    static instances = []
    constructor(url) {
      if (options.webSocketConstructorFails) throw new Error('internal fake error')
      this.url = url
      this.readyState = 0
      this.sent = []
      this.closeCalls = []
      FakeWebSocket.instances.push(this)
    }
    send(value) { this.sent.push(value) }
    open() { this.readyState = 1; this.onopen?.() }
    message(value) { return this.onmessage?.({ data: JSON.stringify(value) }) }
    frame(data) { return this.onmessage?.({ data }) }
    fail() { this.onerror?.({}) }
    close(code = 1000) { this.closeCalls.push(code); this.readyState = 3 }
    providerClose(code = 1011, reason = 'private provider detail') {
      this.readyState = 3
      this.onclose?.({ code, reason })
    }
  }

  const createSession = options.createSession || (async (body) => {
    calls.push(['session', body])
    return { token: 'ephemeral-test-token', expires_at: 1900000000,
      new_session_expires_at: 1899999000, model: 'gemini-4-live',
      snapshot_at: '2026-12-03T12:00:00+00:00', session_config: {
        model: 'models/gemini-4-live', generationConfig: { responseModalities: ['AUDIO'] },
        systemInstruction: { parts: [{ text: 'trusted read-only snapshot' }] },
        sessionResumption: {}, inputAudioTranscription: {}, outputAudioTranscription: {},
      } }
  })
  const voice = createRealtimeVoice({
    createSession,
    WebSocketImpl: FakeWebSocket,
    AudioContextImpl: FakeAudioContext,
    mediaDevices: { async getUserMedia() {
      permissionCalls++
      if (options.permissionDenied) throw Object.assign(new Error('private permission detail'), { name: 'NotAllowedError' })
      if (options.microphoneFails) throw new Error('private device detail')
      return { getTracks: () => tracks }
    } },
    timers,
  })
  const connect = () => voice.connect({ symbol: 'BTC-USD', timeframe: '1m',
    onStatus: (value) => statuses.push(value), onError: (value) => errors.push(value),
    onTranscript: (value) => transcript.push(value),
    onSession: (value) => calls.push(['session-metadata', value]) })
  const openAndSetup = () => {
    const socket = FakeWebSocket.instances.at(-1)
    socket.open()
    return socket
  }
  return { voice, connect, openAndSetup, statuses, errors, transcript, calls, tracks, timers,
    FakeAudioContext, FakeWebSocket, get permissionCalls() { return permissionCalls } }
}

test('microphone permission is requested only after Connect and denial is clear', async () => {
  const h = harness({ permissionDenied: true })
  assert.equal(h.permissionCalls, 0)
  await h.connect()
  assert.equal(h.permissionCalls, 1)
  assert.deepEqual(h.statuses, ['connecting', 'error'])
  assert.match(h.errors[0], /Microphone permission was denied/)
  assert.equal(h.calls.some((call) => call[0] === 'session'), false)
  assert.equal(h.FakeAudioContext.instances[0].closed, 1)
})

test('Gemini WebSocket receives locked setup, streams mic PCM, plays model PCM and transcripts', async () => {
  const h = harness()
  await h.connect()
  assert.deepEqual(h.statuses, ['connecting'])
  assert.deepEqual(h.calls.find((call) => call[0] === 'session')[1], { symbol: 'BTC-USD', timeframe: '1m' })
  assert.deepEqual(h.calls.find((call) => call[0] === 'session-metadata')[1], {
    model: 'gemini-4-live', snapshot_at: '2026-12-03T12:00:00+00:00',
  })
  const socket = h.openAndSetup()
  assert.equal(socket.binaryType, 'arraybuffer')
  assert.match(socket.url, /^wss:\/\/generativelanguage\.googleapis\.com\/ws\/google\.ai\.generativelanguage\.v1beta\.GenerativeService\.BidiGenerateContentConstrained\?access_token=/)
  assert.match(socket.url, /ephemeral-test-token/)
  assert.doesNotMatch(socket.url, /GEMINI_API_KEY|server-key/)
  const setupMessage = JSON.parse(socket.sent[0])
  assert.equal(setupMessage.setup.model, 'models/gemini-4-live')
  assert.deepEqual(setupMessage.setup.generationConfig.responseModalities, ['AUDIO'])
  await socket.message({ setupComplete: {} })
  assert.deepEqual(h.statuses, ['connecting', 'connected'])

  const context = h.FakeAudioContext.instances[0]
  context.processor.onaudioprocess({
    inputBuffer: { getChannelData: () => new Float32Array([0, 0.5, -0.5, 1]) },
    outputBuffer: { getChannelData: () => new Float32Array(4) },
  })
  const audioInput = JSON.parse(socket.sent.at(-1))
  assert.equal(audioInput.realtimeInput.audio.mimeType, 'audio/pcm;rate=16000')
  assert.equal(atob(audioInput.realtimeInput.audio.data).length, 8)

  await socket.message({ serverContent: { interimInputTranscription: { text: 'What is the latest?' } } })
  await socket.message({ serverContent: { inputTranscription: { text: 'What is the latest saved candle?' } } })
  await socket.message({ serverContent: {
    outputTranscription: { text: 'Hello from Gemini.' },
    modelTurn: { parts: [{ inlineData: { mimeType: 'audio/pcm;rate=24000', data: pcmBase64([12000, -12000]) } }] },
  } })
  assert.deepEqual(h.transcript.map((item) => [item.role, item.text]), [
    ['user', 'What is the latest?'], ['user', 'What is the latest saved candle?'],
    ['assistant', 'Hello from Gemini.'],
  ])
  assert.equal(h.transcript[0].replace, true)
  assert.equal(context.buffers.at(-1).sampleRate, 24000)
  const playedSamples = [...context.buffers.at(-1).getChannelData(0)]
  assert.ok(Math.abs(playedSamples[0] - 12000 / 32767) < 1e-6)
  assert.ok(Math.abs(playedSamples[1] + 12000 / 32768) < 1e-6)
  assert.deepEqual(context.sources.at(-1).startCalls, [0.015])
  assert.equal(h.tracks[0].stopCount, 0)
  h.voice.disconnect()
})

test('expired ephemeral token is rejected before opening a provider WebSocket', async () => {
  const h = harness({ createSession: async () => ({ token: 'expired-token', expires_at: 1,
    new_session_expires_at: 1, model: 'gemini-4-live', session_config: {
      model: 'models/gemini-4-live', generationConfig: { responseModalities: ['AUDIO'] },
    } }) })
  await h.connect()
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /invalid or expired session token/)
  assert.equal(h.FakeWebSocket.instances.length, 0)
  assert.equal(h.tracks[0].stopCount, 1)
})

test('expired one-use session-start window is rejected even if the connection token is still valid', async () => {
  const h = harness({ createSession: async () => ({ token: 'expired-start-window', expires_at: 1900000000,
    new_session_expires_at: 1, model: 'gemini-4-live', session_config: {
      model: 'models/gemini-4-live', generationConfig: { responseModalities: ['AUDIO'] },
    } }) })
  await h.connect()
  assert.match(h.errors[0], /invalid or expired session token/)
  assert.equal(h.FakeWebSocket.instances.length, 0)
  assert.equal(h.tracks[0].stopCount, 1)
})

test('token provider failure cleans microphone and audio context without leaking details', async () => {
  const h = harness({ createSession: async () => { throw new Error('private provider response and key') } })
  await h.connect()
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /Gemini Live token creation failed/)
  assert.doesNotMatch(h.errors[0], /private|key/)
  assert.equal(h.tracks[0].stopCount, 1)
  assert.equal(h.FakeAudioContext.instances[0].closed, 1)
  assert.equal(h.FakeWebSocket.instances.length, 0)
})

test('WebSocket construction failure is distinct and releases resources', async () => {
  const h = harness({ webSocketConstructorFails: true })
  await h.connect()
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /Could not open the Gemini Live WebSocket/)
  assert.equal(h.tracks[0].stopCount, 1)
  assert.equal(h.FakeAudioContext.instances[0].closed, 1)
})

test('provider WebSocket errors show safe code only and clean up', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup()
  await socket.message({ error: { code: 'MODEL_ACCESS_DENIED', message: 'private provider credential value' } })
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /Gemini Live provider reported an error/)
  assert.match(h.errors[0], /code=MODEL_ACCESS_DENIED/)
  assert.doesNotMatch(h.errors[0], /private|credential/)
  assert.equal(h.tracks[0].stopCount, 1)
  assert.equal(h.FakeAudioContext.instances[0].closed, 1)
})

test('WebSocket transport errors are distinct and do not show native error details', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup()
  socket.fail()
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /Gemini Live WebSocket connection failed/)
  assert.doesNotMatch(h.errors[0], /private|ephemeral-test-token/)
  assert.equal(h.tracks[0].stopCount, 1)
})

test('unexpected WebSocket disconnection is reported separately from mic errors', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  socket.providerClose(1011)
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /Gemini Live WebSocket closed unexpectedly \(code 1011\)/)
  assert.doesNotMatch(h.errors[0], /private provider detail/)
  assert.equal(h.tracks[0].stopCount, 1)
  assert.equal(h.FakeAudioContext.instances[0].closed, 1)
})

test('manual disconnect stops audio playback and releases mic, processor, context and socket', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  const context = h.FakeAudioContext.instances[0]
  await socket.message({ serverContent: { modelTurn: { parts: [{ inlineData: {
    mimeType: 'audio/pcm;rate=24000', data: pcmBase64([4000, 8000]),
  } }] } } })
  const source = context.sources[0]
  h.voice.disconnect(); h.voice.disconnect()
  assert.equal(h.statuses.at(-1), 'disconnected')
  assert.equal(h.tracks[0].stopCount, 1)
  assert.equal(context.processor.disconnected, true)
  assert.equal(context.mediaSource.disconnected, true)
  assert.equal(context.closed, 1)
  assert.equal(source.stops, 1)
  assert.deepEqual(socket.closeCalls, [1000])
})

test('provider interruption clears queued audio for natural turn-taking', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  const context = h.FakeAudioContext.instances[0]
  await socket.message({ serverContent: { modelTurn: { parts: [{ inlineData: {
    mimeType: 'audio/pcm;rate=24000', data: pcmBase64([4000, 8000]),
  } }] } } })
  const source = context.sources[0]
  await socket.message({ serverContent: { interrupted: true } })
  assert.equal(source.stops, 1)
  assert.equal(h.statuses.at(-1), 'connected')
  h.voice.disconnect()
})

test('setupComplete works from a Blob frame and gates microphone streaming', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup()
  const context = h.FakeAudioContext.instances[0]
  assert.equal(context.processor, null)
  const payload = new Blob([JSON.stringify({ setupComplete: {} })], { type: 'application/json' })
  await socket.frame(payload)
  assert.deepEqual(h.statuses, ['connecting', 'connected'])
  assert.ok(context.processor)
  h.voice.disconnect()
})

test('ArrayBuffer JSON frames decode and unknown valid server events are ignored safely', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup()
  const bytes = new TextEncoder().encode(JSON.stringify({ serverReady: { revision: 4 } }))
  await socket.frame(bytes.buffer)
  assert.deepEqual(h.errors, [])
  assert.deepEqual(h.statuses, ['connecting'])
  await socket.frame(new Uint8Array(new TextEncoder().encode(JSON.stringify({ setupComplete: {} }))).buffer)
  assert.equal(h.statuses.at(-1), 'connected')
  h.voice.disconnect()
})

test('one model turn processes every text and audio part', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  const context = h.FakeAudioContext.instances[0]
  await socket.message({ serverContent: { modelTurn: { parts: [
    { text: 'First part.' },
    { inlineData: { mimeType: 'audio/pcm;rate=24000', data: pcmBase64([3000]) } },
    { text: 'Second part.' },
    { inlineData: { mimeType: 'audio/pcm;rate=24000', data: pcmBase64([-3000]) } },
  ] }, turnComplete: true } })
  assert.deepEqual(h.transcript.map(({ text }) => text), ['First part.', 'Second part.'])
  assert.equal(context.sources.length, 2)
  assert.equal(context.buffers[0].sampleRate, 24000)
  h.voice.disconnect()
})

test('audio-only output plays PCM without requiring transcription text', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  await socket.message({ serverContent: { modelTurn: { parts: [
    { inlineData: { mimeType: 'audio/pcm;rate=24000', data: pcmBase64([2500, -2500]) } },
  ] } } })
  assert.equal(h.transcript.length, 0)
  assert.equal(h.FakeAudioContext.instances[0].buffers[0].sampleRate, 24000)
  assert.deepEqual(h.errors, [])
  h.voice.disconnect()
})

test('malformed JSON reports only sanitized frame diagnostics', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup()
  const raw = '{"private":"never expose this"'
  await socket.frame(raw)
  assert.equal(h.statuses.at(-1), 'error')
  assert.match(h.errors[0], /frame=string; bytes=\d+; parse=SyntaxError; category=malformed-json/)
  assert.doesNotMatch(h.errors[0], /private|never expose|token|audio|base64/i)
  assert.equal(h.tracks[0].stopCount, 1)
})

test('goAway stops mic input while resumption and usage events remain valid', async () => {
  const h = harness(); await h.connect()
  const socket = h.openAndSetup(); await socket.message({ setupComplete: {} })
  await socket.message({ sessionResumptionUpdate: { newHandle: 'private-handle' } })
  await socket.message({ usageMetadata: { totalTokenCount: 17 } })
  assert.deepEqual(h.errors, [])
  await socket.message({ goAway: { timeLeft: '1s' } })
  assert.equal(h.statuses.at(-1), 'ending')
  const processor = h.FakeAudioContext.instances[0].processor
  processor.onaudioprocess({ inputBuffer: { getChannelData: () => new Float32Array([0.5]) },
    outputBuffer: { getChannelData: () => new Float32Array(1) } })
  assert.equal(socket.sent.length, 1)
  h.voice.disconnect()
})
