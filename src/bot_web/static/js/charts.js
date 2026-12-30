// Grafik Lightweight Charts: harga bersama transaksi bot, dan laba/rugi kumulatif.
// Pustaka dimuat sebagai skrip biasa (defer) sebelum modul ini di index.html.

import {call, reason} from './api.js';
import {NARROW} from './constants.js';
import {$, element, setText} from './dom.js';
import {dateTime, number, priceDigits, rate, seconds, signed} from './format.js';
import {selectedPair, state} from './state.js';

export const LC = LightweightCharts;

export const color = name => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
export const axisTime = (time, type) => new Date(time * 1000).toLocaleString('id-ID',
  type >= 3 ? {hour: '2-digit', minute: '2-digit'}
    : type === 2 ? {day: 'numeric', month: 'short'}
      : type === 1 ? {month: 'short'} : {year: 'numeric'});

export function chartOptions(digits = 2) {
  return {
    autoSize: true,
    layout: {
      background: {color: 'transparent'},
      textColor: color('muted'),
      fontFamily: '"Fira Sans", system-ui, sans-serif',
    },
    grid: {vertLines: {visible: false}, horzLines: {color: color('track')}},
    rightPriceScale: {borderColor: color('line')},
    timeScale: {
      borderColor: color('line'),
      timeVisible: true,
      secondsVisible: false,
      rightOffset: RIGHT_PAD,
      tickMarkFormatter: axisTime,
    },
    localization: {
      priceFormatter: n => number(n, digits),
      timeFormatter: t => dateTime(new Date(t * 1000)),
    },
    // Roda mouse dan geser vertikal tetap menggulir halaman.
    handleScroll: {mouseWheel: false, vertTouchDrag: false},
    handleScale: {mouseWheel: false},
  };
}

export const DEFAULT_LABELS = ['EMA cepat', 'EMA lambat'];
const MIN_VISIBLE_BARS = 10;
const ZOOM_IN_FACTOR = 0.7;
const ZOOM_OUT_FACTOR = 1 / ZOOM_IN_FACTOR;
const ZOOM_EPS = 1e-3;
// Sama dengan showRange: tepi kanan berjarak 3 lilin dari lilin terakhir.
const RIGHT_PAD = 3;
const maxSpan = n => n + RIGHT_PAD + 0.5;
let zoomBound = false;
export const price = {
  chart: null,
  pair: null,
  candles: [],
  digits: 2,
  bars: NARROW ? 72 : 200,
  lines: [],
  signature: '',
  labels: DEFAULT_LABELS,
  lastPayload: null,
};
export const result = {chart: null, signature: '', lastData: null};

export function priceColors() {
  const [up, down, bg] = [color('up'), color('down'), color('bg')];
  price.series.applyOptions({
    upColor: bg,
    borderUpColor: up,
    wickUpColor: up,
    downColor: down,
    borderDownColor: down,
    wickDownColor: down,
  });
  price.fast.applyOptions({color: color('text')});
  price.slow.applyOptions({color: color('muted')});
}

export function createPriceChart() {
  price.chart = LC.createChart($('price-chart'), chartOptions(price.digits));
  const quiet = {lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false};
  price.fast = price.chart.addSeries(LC.LineSeries, quiet);
  price.slow = price.chart.addSeries(LC.LineSeries, {...quiet, lineStyle: LC.LineStyle.Dashed});
  price.series = price.chart.addSeries(LC.CandlestickSeries, {priceLineVisible: false, lastValueVisible: false});
  price.markers = LC.createSeriesMarkers(price.series, []);
  priceColors();
  price.chart.subscribeCrosshairMove(p => showLegend(price.candles.find(c => c[0] === p.time)));
  price.chart.timeScale().subscribeVisibleLogicalRangeChange(range => updateZoomButtons(range));
  bindZoomControls();
}

export function showLegend(candle = price.candles.at(-1)) {
  if (!candle) return;
  const [time, open, high, low, close, fast, slow] = candle;
  const show = value => rate(value, price.digits);
  const ema = (value, name, className) => {
    const el = element('span', `${name} ${show(value)}`);
    el.prepend(element('span', '', {className}));
    return el;
  };
  $('legend').replaceChildren(
    element('strong', dateTime(new Date(time * 1000))),
    element('span', `Buka ${show(open)}`),
    element('span', `Tertinggi ${show(high)}`),
    element('span', `Terendah ${show(low)}`),
    element('span', `Tutup ${show(close)}`),
    ema(fast, price.labels[0], 'key'),
    ema(slow, price.labels[1], 'key slow'),
  );
}

export function updateZoomButtons(range) {
  const zoomIn = $('zoom-in');
  const zoomOut = $('zoom-out');
  const zoomReset = $('zoom-reset');
  if (!zoomIn || !zoomOut || !zoomReset) return;
  const n = price.candles.length;
  const visible = range ?? price.chart?.timeScale().getVisibleLogicalRange();
  const span = visible ? visible.to - visible.from : NaN;
  if (!price.chart || !n || !Number.isFinite(span)) {
    zoomIn.disabled = zoomOut.disabled = zoomReset.disabled = true;
    return;
  }
  zoomIn.disabled = span <= MIN_VISIBLE_BARS + ZOOM_EPS;
  zoomOut.disabled = span >= maxSpan(n) - 0.5;
  zoomReset.disabled = false;
}

export function zoomPrice(factor) {
  const n = price.candles.length;
  if (!price.chart || !n) return;
  const range = price.chart.timeScale().getVisibleLogicalRange();
  if (!range) return;
  const currentSpan = range.to - range.from;
  if (!Number.isFinite(currentSpan) || currentSpan <= 0) return;
  if (factor < 1 && currentSpan <= MIN_VISIBLE_BARS + ZOOM_EPS) return;
  if (factor > 1 && currentSpan >= maxSpan(n) - 0.5) return;
  const minSpan = Math.min(MIN_VISIBLE_BARS, n);
  const nextSpan = Math.min(maxSpan(n), Math.max(minSpan, currentSpan * factor));
  const center = (range.from + range.to) / 2;
  const minBound = -0.5;
  const maxBound = n + RIGHT_PAD;
  let from = center - nextSpan / 2;
  let to = center + nextSpan / 2;
  if (from < minBound) {
    to += minBound - from;
    from = minBound;
  }
  if (to > maxBound) {
    from -= to - maxBound;
    to = maxBound;
  }
  from = Math.max(minBound, from);
  price.chart.timeScale().setVisibleLogicalRange({from, to});
  updateZoomButtons();
}

export function resetZoom() {
  showRange();
}

function bindZoomControls() {
  if (zoomBound) return;
  zoomBound = true;
  $('zoom-in')?.addEventListener('click', () => zoomPrice(ZOOM_IN_FACTOR));
  $('zoom-out')?.addEventListener('click', () => zoomPrice(ZOOM_OUT_FACTOR));
  $('zoom-reset')?.addEventListener('click', resetZoom);
}

export function showRange() {
  const n = price.candles.length;
  if (!price.chart || !n) {
    updateZoomButtons();
    return;
  }
  if (!price.bars || price.bars >= n) price.chart.timeScale().fitContent();
  else price.chart.timeScale().setVisibleLogicalRange({from: n - price.bars, to: n + 3});
  updateZoomButtons();
}

export function showTradesOnChart() {
  const candles = price.candles;
  if (!candles.length || !state.current || !price.chart) return;
  const positions = state.current.positions.filter(p => p.pair === price.pair);
  const trades = state.latestTrades.filter(t => t.pair === price.pair);
  const signature = JSON.stringify([price.pair, positions, trades.length, trades[0]?.close_date, candles.at(-1)[0]]);
  if (signature === price.signature) return;
  price.signature = signature;
  const step = candles.length > 1 ? candles[1][0] - candles[0][0] : 0;
  const events = [
    ...trades.flatMap(t => [[t.open_date, 'buy'], [t.close_date, 'sell']]),
    ...positions.map(p => [p.open_date, 'buy']),
  ];
  const known = new Set(candles.map(c => c[0]));
  const last = candles.at(-1)[0];
  const markers = events.map(([date, side]) => {
    // Transaksi di lilin berjalan ditempel ke lilin terakhir yang sudah tutup.
    const time = step ? Math.min(Math.floor(seconds(date) / step) * step, last) : last;
    return side === 'buy'
      ? {time, position: 'belowBar', shape: 'arrowUp', color: color('text'), text: 'Beli'}
      : {time, position: 'aboveBar', shape: 'arrowDown', color: color('text'), text: 'Jual'};
  }).filter(m => known.has(m.time)).sort((a, b) => a.time - b.time);
  price.markers.setMarkers(markers);

  price.lines.forEach(line => price.series.removePriceLine(line));
  const line = (value, title, name) => price.series.createPriceLine({
    price: value,
    title,
    color: color(name),
    lineWidth: 1,
    lineStyle: LC.LineStyle.Dotted,
  });
  price.lines = positions.flatMap(p => [
    line(p.open_rate, 'beli', 'text'),
    ...(p.stop_loss ? [line(p.stop_loss, 'stop', 'down')] : []),
  ]);
}

export const priceTitle = pair => setText('price-title', pair ? `Harga ${pair} dan transaksi bot` : 'Harga dan transaksi bot');

export function priceMessage(text, other) {
  price.pair = null;
  price.candles = [];
  price.lastPayload = null;
  $('price-body').hidden = $('ranges').hidden = $('zoom').hidden = true;
  updateZoomButtons();
  $('price-empty').hidden = false;
  setText('price-empty', text);
  $('show-chart-pair').hidden = !other;
  if (other) {
    $('show-chart-pair').dataset.other = other;
    setText('show-chart-pair', `Lihat grafik ${other}`);
  }
}

export function showPrice(payload) {
  price.lastPayload = payload;
  const {pair = selectedPair(), candles, lines, chart_pair} = payload;
  priceTitle(pair);
  if (!candles.length) {
    priceMessage(chart_pair
      ? `Grafik ${pair} tidak tersedia. Bot hanya menulis lilin satu pasar, sekarang ${chart_pair}.`
      : 'Belum ada lilin. Grafik terisi setelah bot berjalan dan membaca lilin pertama.', chart_pair);
    return;
  }
  const isNew = pair !== price.pair || candles.at(-1)[0] !== price.candles.at(-1)?.[0]
    || candles.length !== price.candles.length;
  $('price-body').hidden = $('ranges').hidden = $('zoom').hidden = false;
  $('price-empty').hidden = $('show-chart-pair').hidden = true;
  price.pair = pair;
  price.candles = candles;
  price.labels = lines ?? DEFAULT_LABELS;
  price.digits = priceDigits(candles.at(-1)[4]);

  // Hindari inisialisasi grafik saat tab Ringkasan tersembunyi (ukuran 0x0).
  if (state.activeRoute !== 'overview') return;

  if (!price.chart) createPriceChart();
  if (isNew || price.chart._needsFit) {
    price.chart._needsFit = false;
    price.chart.applyOptions(chartOptions(price.digits));
    const priceFormat = {type: 'price', precision: price.digits, minMove: 10 ** -price.digits};
    for (const series of [price.series, price.fast, price.slow]) series.applyOptions({priceFormat});
    price.series.setData(candles.map(([time, open, high, low, close]) => ({time, open, high, low, close})));
    price.fast.setData(candles.map(c => ({time: c[0], value: c[5]})));
    price.slow.setData(candles.map(c => ({time: c[0], value: c[6]})));
    showRange();
    showLegend();
    const last = candles.at(-1);
    $('price-chart').setAttribute('aria-label', `Grafik lilin ${pair}. Tutup terakhir `
      + `${rate(last[4], price.digits)} pada ${dateTime(new Date(last[0] * 1000))}.`);
  }
  showTradesOnChart();
  updateZoomButtons();
}

export let priceTurn = 0;
export async function loadPrice() {
  const turn = ++priceTurn;
  const pair = selectedPair();
  try {
    const data = await call(pair ? `/api/candles?pair=${encodeURIComponent(pair)}` : '/api/candles');
    if (turn === priceTurn) showPrice(data);
  } catch (e) {
    if (turn === priceTurn && !(price.pair && price.pair === pair)) priceMessage(reason(e));
    return e;
  }
}

export function resultColors() {
  const [up, down, upSoft, downSoft] = [color('up'), color('down'), color('up-soft'), color('down-soft')];
  result.series.applyOptions({
    topLineColor: up,
    topFillColor1: upSoft,
    topFillColor2: 'transparent',
    bottomLineColor: down,
    bottomFillColor1: 'transparent',
    bottomFillColor2: downSoft,
  });
}

export function showResults(trades, realized) {
  const totalValue = typeof realized === 'number'
    ? realized
    : trades.reduce((sum, t) => sum + t.profit_after_tax, 0);
  result.lastData = {trades, realized: totalValue};

  $('pnl-chart').hidden = !trades.length;
  $('pnl-empty').hidden = trades.length > 0;
  if (!trades.length) {
    setText('pnl-empty', 'Belum ada trade selesai. Garis pertama muncul setelah bot menjual.');
    return;
  }
  if (state.activeRoute !== 'trade') return;

  const signature = `${trades.length}|${trades[0].close_date}|${totalValue}`;
  if (signature === result.signature && result.chart) return;
  result.signature = signature;
  if (!result.chart) {
    result.chart = LC.createChart($('pnl-chart'), chartOptions());
    result.series = result.chart.addSeries(LC.BaselineSeries, {
      baseValue: {type: 'price', price: 0},
      lineWidth: 2,
      lineType: LC.LineType.WithSteps,
      priceLineVisible: false,
    });
    result.series.createPriceLine({price: 0, color: color('control'), lineWidth: 1, axisLabelVisible: false});
    resultColors();
  }
  // Server hanya mengirim trade terbaru, jadi garis dimulai dari jumlah trade yang lebih lama.
  let total = totalValue - trades.reduce((sum, t) => sum + t.profit_after_tax, 0);
  const ordered = trades.toReversed();
  const points = new Map([[seconds(ordered[0].open_date), total]]);
  for (const t of ordered) points.set(seconds(t.close_date), total += t.profit_after_tax);
  result.series.setData([...points].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value})));
  result.chart.timeScale().fitContent();
  $('pnl-chart').setAttribute('aria-label', `Laba/rugi kumulatif ${signed(totalValue)} USDT dari trade selesai.`);
}
