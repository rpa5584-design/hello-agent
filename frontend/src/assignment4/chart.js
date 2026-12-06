import { createChart, CandlestickSeries, HistogramSeries, LineSeries, createSeriesMarkers } from 'lightweight-charts'
import { calculateIndicators } from './indicators.js'

export function seriesData(rows, product) {
  const values = new Map()
  for (const row of rows) {
    const time = product === 'interval' ? row.source_time_s : row.bucket_start_ms / 1000
    if (!Number.isFinite(time) || ['open', 'high', 'low', 'close'].some((k) => !Number.isFinite(row[k]))) continue
    const color = row.close >= row.open ? '#197f68' : '#cf6358'
    values.set(time, { candle: { time, open: row.open, high: row.high, low: row.low, close: row.close },
      volume: product === 'interval' && row.volume !== null && row.volume !== undefined
        ? { time, value: row.volume, color } : { time } })
  }
  const sorted = [...values.values()].sort((a, b) => a.candle.time - b.candle.time)
  return { candles: sorted.map((v) => v.candle), volume: sorted.map((v) => v.volume) }
}

export function indicatorData(rows, fastWindow, slowWindow) {
  const result = calculateIndicators(rows, fastWindow, slowWindow)
  return {
    fast: result.rows.filter((row) => row.fast_sma !== null)
      .map((row) => ({ time: row.source_time_s, value: row.fast_sma })),
    slow: result.rows.filter((row) => row.slow_sma !== null)
      .map((row) => ({ time: row.source_time_s, value: row.slow_sma })),
    markers: [...result.confirmedSignals, ...(result.provisionalSignal ? [result.provisionalSignal] : [])]
      .map((signal) => ({ time: signal.source_time_s,
        position: signal.signal === 'UP' ? 'belowBar' : 'aboveBar',
        shape: signal.signal === 'UP' ? 'arrowUp' : 'arrowDown',
        color: signal.signal_status === 'confirmed'
          ? (signal.signal === 'UP' ? '#178252' : '#b5473d') : '#b17b19',
      })),
    confirmedSignals: result.confirmedSignals,
    provisionalSignal: result.provisionalSignal,
  }
}

export function mountChart(container, factory = createChart, markerFactory = createSeriesMarkers) {
  const chart = factory(container, {
    autoSize: true, height: 390,
    layout: { background: { color: '#fffefb' }, textColor: '#485b57', attributionLogo: true },
    grid: { vertLines: { color: '#f0f1eb' }, horzLines: { color: '#edf0e9' } },
    timeScale: { timeVisible: true, secondsVisible: false },
    rightPriceScale: { borderColor: '#dbe3db' },
  })
  const candles = chart.addSeries(CandlestickSeries, {
    upColor: '#197f68', downColor: '#cf6358', borderVisible: false,
    wickUpColor: '#197f68', wickDownColor: '#cf6358',
  }, 0)
  const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' },
    lastValueVisible: false, priceLineVisible: false }, 1)
  const fast = chart.addSeries(LineSeries, { color: '#3d72a4', lineWidth: 2, title: 'SMA 5' })
  const slow = chart.addSeries(LineSeries, { color: '#8b5da7', lineWidth: 2, title: 'SMA 20' })
  const markers = markerFactory(candles, [])
  chart.panes()[0].setHeight(280)
  chart.panes()[1].setHeight(100)
  let loaded = false, removed = false, previousLength = 0, candleTimes = new Set()
  let baseMarkers = [], assessmentMarker = null
  const applyMarkers = () => markers.setMarkers(assessmentMarker
    ? [...baseMarkers, assessmentMarker] : baseMarkers)
  return {
    update(rows, product, fastWindow = 5, slowWindow = 20) {
      if (removed) return
      const data = seriesData(rows, product)
      candleTimes = new Set(data.candles.map((candle) => candle.time))
      const overlays = product === 'interval' ? indicatorData(rows, fastWindow, slowWindow) :
        { fast: [], slow: [], markers: [] }
      const range = loaded ? chart.timeScale().getVisibleLogicalRange() : null
      candles.setData(data.candles); volume.setData(data.volume)
      fast.setData(overlays.fast); slow.setData(overlays.slow)
      baseMarkers = overlays.markers
      applyMarkers()
      if (data.candles.length && !loaded) { chart.timeScale().fitContent(); loaded = true }
      else if (range) {
        const growth = data.candles.length - previousLength
        const follow = range.to >= previousLength - 1
        chart.timeScale().setVisibleLogicalRange(follow && growth > 0
          ? { from: range.from + growth, to: range.to + growth } : range)
      }
      previousLength = data.candles.length
    },
    fit() { if (!removed) chart.timeScale().fitContent() },
    capture() {
      if (removed || typeof chart.takeScreenshot !== 'function') return null
      return chart.takeScreenshot(true, false)
    },
    captureMarked(items = []) {
      if (removed || typeof chart.takeScreenshot !== 'function') return null
      const image = chart.takeScreenshot(true, false)
      const context = image?.getContext?.('2d')
      if (!context) return null
      const width = container.clientWidth || image.width
      const height = container.clientHeight || image.height
      const scaleX = image.width / width
      const scaleY = image.height / height
      const points = items.map((item) => ({
        number: item.number,
        x: chart.timeScale().timeToCoordinate(item.start_time_s),
        y: candles.priceToCoordinate(item.body_mid),
      }))
      if (points.length !== 2 || points.some((point) => !Number.isFinite(point.x) || !Number.isFinite(point.y))) return null
      context.save()
      for (const point of points) {
        const x = point.x * scaleX
        const y = Math.max(18 * scaleY, point.y * scaleY - 22 * scaleY)
        const radius = 10 * Math.max(scaleX, scaleY)
        context.beginPath()
        context.arc(x, y, radius, 0, Math.PI * 2)
        context.fillStyle = '#b66a18'
        context.fill()
        context.lineWidth = 2 * Math.max(scaleX, scaleY)
        context.strokeStyle = '#fffefb'
        context.stroke()
        context.fillStyle = '#ffffff'
        context.font = `bold ${12 * Math.max(scaleX, scaleY)}px sans-serif`
        context.textAlign = 'center'
        context.textBaseline = 'middle'
        context.fillText(String(point.number), x, y)
      }
      context.restore()
      return image
    },
    setAssessmentMarker(marker) {
      if (marker == null) {
        assessmentMarker = null
        applyMarkers()
        return
      }
      const { time, choice } = marker
      const x = Number.isFinite(time) && candleTimes.has(time)
        ? chart.timeScale().timeToCoordinate(time) : null
      const width = container.clientWidth
      if (!Number.isFinite(time) || !['long', 'short', 'wait'].includes(choice) ||
          !Number.isFinite(x) || x < 0 || (width > 0 && x > width)) {
        assessmentMarker = null
        applyMarkers()
        return
      }
      assessmentMarker = {
        time, position: choice === 'long' ? 'belowBar' : 'aboveBar',
        shape: choice === 'long' ? 'arrowUp' : choice === 'short' ? 'arrowDown' : 'circle',
        color: choice === 'long' ? '#178252' : choice === 'short' ? '#b5473d' : '#b17b19',
        text: choice.toUpperCase(), size: 2,
      }
      applyMarkers()
    },
    remove() { if (!removed) { markers.detach(); chart.remove(); removed = true } },
  }
}

export function productLabel(product) {
  return product === 'interval' ? 'Yahoo interval OHLCV · 1 minute' : 'Stream-observed candles · volume unknown'
}
