const GEMINI_LIVE_WEBSOCKET = 'wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained'

function safeCode(value) {
  if (typeof value !== 'string' && !Number.isInteger(value)) return ''
  const code = String(value)
  if (/^(?:AIza|sk|ek)[_-]?/i.test(code) || /^auth_tokens\//i.test(code)) return ''
  return /^[A-Za-z0-9_.-]{1,80}$/.test(code) ? code : ''
}

function providerErrorMessage(error) {
  const details = []
  const status = safeCode(error?.status)
  const code = safeCode(error?.code)
  if (status) details.push(`status=${status}`)
  if (code) details.push(`code=${code}`)
  return `Gemini Live provider reported an error${details.length ? ` (${details.join('; ')})` : ''}. Check model/account access and provider availability.`
}

function floatPcm16Base64(samples, inputRate, btoaImpl = globalThis.btoa) {
  if (!samples?.length || !Number.isFinite(inputRate) || inputRate <= 0 || typeof btoaImpl !== 'function') return ''
  const targetRate = 16000
  const outputLength = Math.max(1, Math.floor(samples.length * targetRate / inputRate))
  const bytes = new Uint8Array(outputLength * 2)
  const view = new DataView(bytes.buffer)
  const ratio = inputRate / targetRate
  for (let index = 0; index < outputLength; index++) {
    const position = index * ratio
    const left = Math.min(Math.floor(position), samples.length - 1)
    const right = Math.min(left + 1, samples.length - 1)
    const fraction = position - left
    const value = Math.max(-1, Math.min(1, samples[left] * (1 - fraction) + samples[right] * fraction))
    view.setInt16(index * 2, value < 0 ? value * 32768 : value * 32767, true)
  }
  let binary = ''
  const chunkSize = 0x8000
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize))
  }
  return btoaImpl(binary)
}

function base64Pcm16Float32(data, atobImpl = globalThis.atob) {
  if (typeof data !== 'string' || typeof atobImpl !== 'function') return null
  const binary = atobImpl(data)
  const sampleCount = Math.floor(binary.length / 2)
  if (!sampleCount) return null
  const samples = new Float32Array(sampleCount)
  for (let index = 0; index < sampleCount; index++) {
    const value = binary.charCodeAt(index * 2) | (binary.charCodeAt(index * 2 + 1) << 8)
    const signed = value & 0x8000 ? value - 0x10000 : value
    samples[index] = signed < 0 ? signed / 32768 : signed / 32767
  }
  return samples
}

function safeFailure(message) {
  const error = new Error('Voice connection failed.')
  error.safeMessage = message
  return error
}

function frameType(data) {
  if (typeof data === 'string') return 'string'
  if (typeof Blob !== 'undefined' && data instanceof Blob) return 'Blob'
  if (data instanceof ArrayBuffer) return 'ArrayBuffer'
  if (ArrayBuffer.isView(data)) return data.constructor?.name || 'ArrayBufferView'
  return 'unsupported'
}

function frameByteLength(data, type) {
  if (type === 'string') return new TextEncoder().encode(data).byteLength
  if (type === 'Blob') return data.size
  if (type === 'ArrayBuffer') return data.byteLength
  if (ArrayBuffer.isView(data)) return data.byteLength
  return 0
}

async function decodeFrame(data) {
  const type = frameType(data)
  const byteLength = frameByteLength(data, type)
  try {
    if (type === 'string') return { text: data, type, byteLength }
    if (type === 'Blob') return { text: await data.text(), type, byteLength }
    if (type === 'ArrayBuffer') return { text: new TextDecoder('utf-8', { fatal: true }).decode(data), type, byteLength }
    if (ArrayBuffer.isView(data)) {
      return { text: new TextDecoder('utf-8', { fatal: true }).decode(data), type, byteLength }
    }
    throw new TypeError('Unsupported WebSocket frame type')
  } catch (error) {
    const failure = new Error('WebSocket frame decoding failed.')
    failure.diagnostic = { frameType: type, byteLength,
      parseErrorName: error?.name || 'Error', category: 'frame-decode' }
    throw failure
  }
}

function messageCategory(message) {
  if (!message || typeof message !== 'object' || Array.isArray(message)) return 'unknown'
  if (message.setupComplete) return 'setupComplete'
  if (message.serverContent) return 'serverContent'
  if (message.goAway) return 'goAway'
  if (message.sessionResumptionUpdate) return 'sessionResumptionUpdate'
  if (message.usageMetadata) return 'usageMetadata'
  if (message.error) return 'serverError'
  if (message.toolCall || message.toolCallCancellation) return 'toolCall'
  return 'unknown'
}

function malformedFrameMessage(diagnostic) {
  return `Gemini Live sent an unreadable WebSocket message (frame=${diagnostic.frameType}; bytes=${diagnostic.byteLength}; parse=${diagnostic.parseErrorName}; category=${diagnostic.category}).`
}

export function createRealtimeVoice({
  createSession, WebSocketImpl = globalThis.WebSocket,
  mediaDevices = globalThis.navigator?.mediaDevices,
  AudioContextImpl = globalThis.AudioContext || globalThis.webkitAudioContext,
  timers = globalThis, now = () => Date.now(), btoaImpl = globalThis.btoa,
  atobImpl = globalThis.atob,
}) {
  let current = null

  function stopPlayback(session) {
    for (const source of session.playingSources || []) {
      try { source.stop() } catch { /* source may have finished */ }
      try { source.disconnect() } catch { /* already detached */ }
    }
    session.playingSources?.clear()
    if (session.audioContext) session.nextPlayAt = session.audioContext.currentTime
  }

  function dispose(session) {
    if (!session) return
    if (session.setupTimer) timers.clearTimeout(session.setupTimer)
    session.setupTimer = null
    if (session.processor) {
      session.processor.onaudioprocess = null
      try { session.processor.disconnect() } catch { /* already detached */ }
    }
    if (session.inputSource) {
      try { session.inputSource.disconnect() } catch { /* already detached */ }
    }
    stopPlayback(session)
    for (const track of session.stream?.getTracks?.() || []) {
      try { track.onended = null; track.stop() } catch { /* already stopped */ }
    }
    if (session.socket) {
      session.socket.onopen = null
      session.socket.onmessage = null
      session.socket.onerror = null
      session.socket.onclose = null
      try {
        if (session.socket.readyState === 0 || session.socket.readyState === 1) session.socket.close(1000)
      } catch { /* already closed */ }
    }
    if (session.audioContext && session.audioContext.state !== 'closed') {
      try { Promise.resolve(session.audioContext.close()).catch(() => {}) } catch { /* already closed */ }
    }
  }

  function emitStatus(session, status) {
    if (current === session && !session.ended && session.lastStatus !== status) {
      session.lastStatus = status
      session.onStatus?.(status)
    }
  }

  function emitFailure(session, error) {
    if (current !== session || session.ended) return
    session.ended = true
    current = null
    dispose(session)
    session.onStatus?.('error')
    session.onError?.(error?.safeMessage || 'The Gemini Live voice connection failed.')
  }

  function audioRate(mimeType) {
    const match = typeof mimeType === 'string' && mimeType.match(/(?:^|;)\s*rate=(\d+)/i)
    const rate = match ? Number(match[1]) : 24000
    return Number.isInteger(rate) && rate >= 8000 && rate <= 48000 ? rate : 24000
  }

  function playAudio(session, inlineData) {
    if (!session.audioContext || !inlineData?.data) return
    let samples
    try { samples = base64Pcm16Float32(inlineData.data, atobImpl) }
    catch { throw safeFailure('Gemini Live returned unreadable audio data.') }
    if (!samples) return
    const rate = audioRate(inlineData.mimeType)
    const context = session.audioContext
    const buffer = context.createBuffer(1, samples.length, rate)
    buffer.getChannelData(0).set(samples)
    const source = context.createBufferSource()
    source.buffer = buffer
    source.connect(context.destination)
    session.playingSources.add(source)
    source.onended = () => {
      session.playingSources.delete(source)
      try { source.disconnect() } catch { /* already detached */ }
    }
    const startAt = Math.max(context.currentTime + 0.015, session.nextPlayAt || 0)
    source.start(startAt)
    session.nextPlayAt = startAt + buffer.duration
  }

  function startMicrophonePipeline(session) {
    if (!session.stream || !session.audioContext || !session.socket || session.processor) return
    try {
      session.inputSource = session.audioContext.createMediaStreamSource(session.stream)
      session.processor = session.audioContext.createScriptProcessor(4096, 1, 1)
      session.processor.onaudioprocess = (event) => {
        const output = event.outputBuffer?.getChannelData?.(0)
        output?.fill(0)
        if (current !== session || session.ended || !session.setupComplete || !session.acceptingAudio || session.socket.readyState !== 1) return
        const samples = event.inputBuffer?.getChannelData?.(0)
        if (!samples?.length) return
        const data = floatPcm16Base64(samples, session.audioContext.sampleRate, btoaImpl)
        if (!data) return
        try {
          session.socket.send(JSON.stringify({
            realtimeInput: { audio: { data, mimeType: 'audio/pcm;rate=16000' } },
          }))
        } catch {
          emitFailure(session, safeFailure('Gemini Live WebSocket could not send microphone audio.'))
        }
      }
      session.inputSource.connect(session.processor)
      session.processor.connect(session.audioContext.destination)
    } catch {
      throw safeFailure('Browser microphone audio could not be streamed to Gemini Live.')
    }
  }

  function transcript(session, role, text, final = true, replace = false) {
    if (typeof text !== 'string' || !text.trim()) return
    if (!session.turnId || session.turnComplete) {
      session.turnNumber += 1
      session.turnId = `turn-${session.turnNumber}`
      session.turnComplete = false
    }
    session.onTranscript?.({ role, itemId: `${session.turnId}-${role}`, text, final, replace })
  }

  function handleMessage(session, message) {
    if (current !== session || session.ended) return
    if (!message || typeof message !== 'object' || Array.isArray(message)) return
    const category = messageCategory(message)
    if (message.error) {
      emitFailure(session, safeFailure(providerErrorMessage(message.error)))
      return
    }
    if (message.toolCall || message.toolCallCancellation) {
      emitFailure(session, safeFailure('Gemini Live requested an unsupported tool; the read-only session was closed.'))
      return
    }
    if (message.setupComplete) {
      if (session.setupTimer) timers.clearTimeout(session.setupTimer)
      session.setupTimer = null
      session.setupComplete = true
      try { startMicrophonePipeline(session) }
      catch (error) { emitFailure(session, error); return }
      emitStatus(session, 'connected')
    }
    if (category === 'goAway') {
      session.acceptingAudio = false
      emitStatus(session, 'ending')
    }
    if (category === 'sessionResumptionUpdate') {
      session.hasResumptionUpdate = true
    }
    if (category === 'usageMetadata') {
      const totalTokens = message.usageMetadata?.totalTokenCount
      session.usageTotalTokens = Number.isInteger(totalTokens) ? totalTokens : null
    }
    const content = message.serverContent
    if (!content) return
    if (content.interrupted) stopPlayback(session)
    if (content.interimInputTranscription?.text) {
      transcript(session, 'user', content.interimInputTranscription.text, false, true)
    }
    if (content.inputTranscription?.text) transcript(session, 'user', content.inputTranscription.text, true, true)
    if (content.outputTranscription?.text) transcript(session, 'assistant', content.outputTranscription.text, true, true)
    for (const part of content.modelTurn?.parts || []) {
      if (typeof part.text === 'string') transcript(session, 'assistant', part.text, true, true)
      if (part.inlineData?.mimeType?.toLowerCase().startsWith('audio/pcm')) {
        try { playAudio(session, part.inlineData) }
        catch (error) { emitFailure(session, error); return }
      }
    }
    if (content.turnComplete) session.turnComplete = true
  }

  async function connect({ symbol, timeframe = '1m', onStatus, onTranscript, onError, onSession }) {
    disconnect()
    const session = { onStatus, onTranscript, onError, onSession, ended: false,
      lastStatus: 'connecting', playingSources: new Set(), nextPlayAt: 0,
      turnNumber: 0, turnId: null, turnComplete: false, setupComplete: false,
      acceptingAudio: true, messageQueue: Promise.resolve() }
    current = session
    onStatus?.('connecting')
    try {
      if (typeof AudioContextImpl !== 'function') {
        throw safeFailure('Browser audio playback is unavailable.')
      }
      if (!mediaDevices?.getUserMedia) {
        throw safeFailure('Microphone access is unavailable in this browser.')
      }
      try {
        session.audioContext = new AudioContextImpl()
        await session.audioContext.resume()
      } catch {
        throw safeFailure('Browser audio could not be started. Check audio permissions and device availability.')
      }
      try { session.stream = await mediaDevices.getUserMedia({ audio: true }) }
      catch (error) {
        if (error?.name === 'NotAllowedError' || error?.name === 'PermissionDeniedError') {
          throw safeFailure('Microphone permission was denied. Allow microphone access and try again.')
        }
        throw safeFailure('Microphone access failed. Check browser permission and audio input.')
      }
      if (current !== session || session.ended) {
        dispose(session)
        return
      }
      let metadata
      try { metadata = await createSession({ symbol, timeframe }) }
      catch (error) {
        if (/not configured|GEMINI_API_KEY/i.test(error?.message || '')) {
          throw safeFailure('Gemini Live is not configured. Set GEMINI_API_KEY in the backend environment and restart the service.')
        }
        throw safeFailure('Gemini Live token creation failed. Check backend configuration, model/account access, and provider availability.')
      }
      const nowEpoch = Math.floor(now() / 1000)
      const setup = metadata?.session_config
      const validSetup = setup?.model === `models/${metadata?.model}` &&
        metadata?.model === 'gemini-4-live' &&
        setup?.generationConfig?.responseModalities?.length === 1 &&
        setup.generationConfig.responseModalities[0] === 'AUDIO' &&
        (!setup.tools || setup.tools.length === 0)
      if (typeof metadata?.token !== 'string' || !metadata.token ||
          !Number.isInteger(metadata.new_session_expires_at) || metadata.new_session_expires_at <= nowEpoch ||
          !Number.isInteger(metadata.expires_at) || metadata.expires_at <= nowEpoch || !validSetup) {
        throw safeFailure('Gemini Live returned an invalid or expired session token/configuration.')
      }
      session.onSession?.({ model: metadata.model, snapshot_at: metadata.snapshot_at })
      if (current !== session || session.ended) return
      if (typeof WebSocketImpl !== 'function') {
        throw safeFailure('WebSocket is unavailable in this browser.')
      }
      const url = `${GEMINI_LIVE_WEBSOCKET}?access_token=${encodeURIComponent(metadata.token)}`
      try {
        session.socket = new WebSocketImpl(url)
        session.socket.binaryType = 'arraybuffer'
      }
      catch { throw safeFailure('Could not open the Gemini Live WebSocket connection.') }
      session.setupTimer = timers.setTimeout(() => {
        if (current === session && !session.setupComplete) {
          emitFailure(session, safeFailure('Gemini Live WebSocket setup timed out before the provider became ready.'))
        }
      }, 20000)
      session.socket.onopen = () => {
        if (current !== session || session.ended) return
        try { session.socket.send(JSON.stringify({ setup })) }
        catch { emitFailure(session, safeFailure('Gemini Live WebSocket setup could not be sent.')) }
      }
      session.socket.onmessage = (event) => {
        session.messageQueue = session.messageQueue.then(async () => {
          if (current !== session || session.ended) return
          const decoded = await decodeFrame(event.data)
          let message
          try { message = JSON.parse(decoded.text) }
          catch (error) {
            emitFailure(session, safeFailure(malformedFrameMessage({
              frameType: decoded.type, byteLength: decoded.byteLength,
              parseErrorName: error?.name || 'SyntaxError', category: 'malformed-json',
            })))
            return
          }
          handleMessage(session, message)
        }).catch((error) => {
          const diagnostic = error?.diagnostic
          emitFailure(session, safeFailure(malformedFrameMessage({
            frameType: diagnostic?.frameType || 'unsupported',
            byteLength: Number.isSafeInteger(diagnostic?.byteLength) ? diagnostic.byteLength : 0,
            parseErrorName: diagnostic?.parseErrorName || 'Error',
            category: diagnostic?.category || 'frame-decode',
          })))
        })
        return session.messageQueue
      }
      session.socket.onerror = () => emitFailure(session,
        safeFailure('Gemini Live WebSocket connection failed. Check network and model/account access.'))
      session.socket.onclose = (event) => {
        if (current !== session || session.ended) return
        const code = safeCode(event?.code)
        emitFailure(session, safeFailure(`Gemini Live WebSocket closed unexpectedly${code ? ` (code ${code})` : ''}.`))
      }
    } catch (error) {
      if (current !== session || session.ended) return
      emitFailure(session, error)
    }
  }

  function disconnect() {
    const session = current
    if (!session) return
    session.ended = true
    current = null
    dispose(session)
    session.onStatus?.('disconnected')
  }

  return { connect, disconnect, get connected() { return current !== null } }
}
