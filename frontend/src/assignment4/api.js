const BASE = '/api/assignment4'

async function post(path, body) {
  const response = await fetch(BASE + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}), signal: AbortSignal.timeout(60000),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed.')
  return data
}

async function get(path) {
  const response = await fetch(BASE + path, { signal: AbortSignal.timeout(30000) })
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed.')
  return data
}

export const dashboardApi = {
  start: (symbol = 'BTC-USD') => post('/live/start', { symbols: [symbol], seconds: 90 }),
  stop: () => post('/live/stop'),
  history: (symbol) => post('/interval/fetch', { symbol }),
  unavailable: () => post('/demo/unavailable'),
  syncPaper: () => post('/paper/sync'),
  paperAccount: () => get('/paper/account'),
  aiTradingState: () => get('/ai-trading'),
  setAiTradingMode: (enabled) => post('/ai-trading/mode', { enabled }),
  marketChat: (symbol, question) => post('/chat', { symbol, question }),
  analyzeChart: (body) => post('/chart/analysis', body),
  activity3Decision: (body) => post('/activity3/decision', body),
  createBabyBotConversation: () => post('/babybot/conversations'),
  babybotChat: (body) => post('/babybot/chat', body),
  voiceStatus: () => get('/voice/status'),
  createVoiceSession: (body) => post('/voice/session', body),
  runBacktest: (symbol) => post('/backtest', { symbol }),
  latestBacktest: (symbol) => get(`/backtest/${encodeURIComponent(symbol)}`),
}
