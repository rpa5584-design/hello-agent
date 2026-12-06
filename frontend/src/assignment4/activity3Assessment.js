const COMPLETED_INTERVAL_STATES = new Set(['interval_elapsed_by_app', 'interval_closed_by_app'])
const EXPLICIT_CHART_REQUEST = /\b(assess(?:ment)?|analy[sz]e|evaluate|interpret|read)\b.{0,60}\b(chart|candles?|signal)\b|\b(chart|candles?|signal)\b.{0,60}\b(assess(?:ment)?|analy[sz]e|evaluate|interpret)\b|\bcompare\b.{0,60}\b(?:previous|prior|that|old)?\s*assessments?\b|\bwhat\s+(?:does|do|is)\b.{0,60}\b(chart|candles?)\b.{0,25}\b(show|say|indicate)\b/i

export function isExplicitChartAssessmentRequest(message) {
  return EXPLICIT_CHART_REQUEST.test(String(message || ''))
}

function barTime(bar, product) {
  const seconds = product === 'interval' ? bar?.source_time_s : bar?.bucket_start_ms / 1000
  return Number.isFinite(seconds) ? Math.floor(seconds) : null
}

function readableBody(bar) {
  const values = [bar?.open, bar?.high, bar?.low, bar?.close]
  return values.every((value) => Number.isFinite(value) && value > 0) &&
    bar.high >= Math.max(bar.open, bar.close) && bar.low <= Math.min(bar.open, bar.close)
}

/** Select exactly the two minute slots before the rounded signal minute. */
export function prepareActivity3Evidence(rows, { product = 'interval', chartTimeMs, stale = false } = {}) {
  const chartTime = Number.isFinite(chartTimeMs) ? Math.floor(chartTimeMs / 60000) * 60 : null
  if (!Number.isInteger(chartTime) || chartTime < 946684800) {
    return { status: 'evidence_wait', choice: 'wait', probability: null,
      signal_minute_s: null, marker_time_s: null, candles: [], marks: [],
      message: 'A chart time is unavailable.' }
  }
  const signalMinuteS = chartTime
  const expected = [signalMinuteS - 120, signalMinuteS - 60]
  const byTime = new Map()
  for (const row of rows || []) {
    const time = barTime(row, product)
    if (time !== null) byTime.set(time, row)
  }
  const chosen = expected.map((time, index) => ({ time, number: index + 1, row: byTime.get(time) }))
  const candles = chosen.filter((item) => item.row).map(({ time, number, row }) => ({
    number,
    start_time_s: time,
    completed: product === 'interval' && COMPLETED_INTERVAL_STATES.has(row.app_completion),
    readable: readableBody(row),
  }))
  const markerTimeS = chosen[1].row ? expected[1] : null
  const marks = chosen.filter((item) => item.row && readableBody(item.row)).map(({ time, number, row }) => ({
    number, start_time_s: time, body_mid: (row.open + row.close) / 2,
  }))
  let message = null
  if (stale) message = 'The chart is stale for the selected signal minute.'
  else if (chosen.some((item) => !item.row)) {
    const missing = expected.filter((time) => !byTime.has(time))
    message = `Missing immediately preceding one-minute candle${missing.length > 1 ? 's' : ''} at ${missing.join(', ')}.`
  } else if (candles.some((item) => !item.completed)) message = 'Both immediately preceding candles must be completed one-minute candles.'
  else if (candles.some((item) => !item.readable)) message = 'A preceding candle body is unreadable.'
  if (message) return { status: 'evidence_wait', choice: 'wait', probability: null,
    signal_minute_s: signalMinuteS, marker_time_s: markerTimeS, candles, marks, message }
  return { status: 'ready', choice: null, probability: null,
    signal_minute_s: signalMinuteS, marker_time_s: markerTimeS, candles, marks, message: null }
}

export function activity3DisplayChoice(choice) {
  return choice === 'long' ? 'LONG' : choice === 'short' ? 'SHORT' : choice === 'wait' ? 'WAIT' : null
}
