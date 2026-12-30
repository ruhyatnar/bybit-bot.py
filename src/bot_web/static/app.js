const REFRESH_MS = 10_000;
const SSE_RETRY_MS = 30_000;
const NARROW = matchMedia('(max-width: 639px)').matches;
const ROWS_STEP = NARROW ? 5 : 10;
const SIGNAL_STEP = NARROW ? 8 : 15;
const PAIRS_SHOWN = 5;
const LC = LightweightCharts;
const $ = id => document.getElementById(id);

const MODES = {
  demo: 'Demo (uang virtual)',
  dryrun: 'Simulasi di komputer ini',
  live: 'LIVE (uang sungguhan)',
};
const MODE_SHORT = {
  demo: 'Demo',
  dryrun: 'Simulasi',
  live: 'LIVE',
};
const REASONS = {
  exit_signal: 'Sinyal jual',
  stop_loss: 'Kena stop',
  trailing_stop_loss: 'Kena stop',
  kill_switch: 'Kill switch',
  emergency_exit: 'Jual darurat',
  force_exit: 'Ditutup manual',
};
const ROUTES = {
  overview: {hash: '#/', title: 'Ringkasan', view: 'view-overview'},
  trade: {hash: '#/trade', title: 'Trade', view: 'view-trade'},
  markets: {hash: '#/pasar', title: 'Pasar', view: 'view-markets'},
  signals: {hash: '#/sinyal', title: 'Sinyal', view: 'view-signals'},
  system: {hash: '#/sistem', title: 'Sistem', view: 'view-system'},
};
const HASH_TO_ROUTE = Object.fromEntries(Object.entries(ROUTES).map(([key, cfg]) => [cfg.hash, key]));

// Format angka, waktu, dan ukuran file

const number = (n, digits = 2) =>
  n.toLocaleString('id-ID', {minimumFractionDigits: digits, maximumFractionDigits: digits});
const signed = n => {
  const text = number(Math.abs(n));
  return /[1-9]/.test(text) ? (n > 0 ? '+' : '−') + text : text;
};
const tone = n => (signed(n)[0] === '+' ? 'up' : signed(n)[0] === '−' ? 'down' : '');
const percent = (n, digits = 2) => number(n * 100, digits) + '%';
const coin = n => n.toLocaleString('id-ID', {maximumFractionDigits: 8});
// Harga koin murah butuh lebih banyak desimal daripada BTC, supaya tidak tampil "0,00".
const priceDigits = p => (!p || Math.abs(p) >= 100 ? 2 : Math.min(10, 4 - Math.floor(Math.log10(Math.abs(p)))));
const rate = (p, digits = priceDigits(p)) => number(p, digits);
const dateTime = date =>
  date.toLocaleString('id-ID', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'});
// Freqtrade menyimpan waktu UTC tanpa zona.
const utc = text => new Date(text.replace(' ', 'T').replace(/(\.\d{3})\d*$/, '$1') + 'Z');
const seconds = text => Math.floor(utc(text).getTime() / 1000);
const ago = s => {
  if (s < 90) return `${Math.max(0, Math.round(s))} detik lalu`;
  if (s < 5400) return `${Math.round(s / 60)} menit lalu`;
  if (s < 129_600) return `${Math.round(s / 3600)} jam lalu`;
  return `${Math.round(s / 86_400)} hari lalu`;
};
const formatBytes = bytes => {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '-';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${number(bytes / 1024, 1)} KB`;
  return `${number(bytes / (1024 * 1024), 2)} MB`;
};

function setText(id, text, className) {
  const el = $(id);
  if (!el) return;
  if (el.textContent !== text) el.textContent = text;
  if (className !== undefined && el.className !== className) el.className = className;
}
function element(tag, text, props = {}) {
  return Object.assign(document.createElement(tag), {textContent: text}, props);
}
// Isi yang sama tidak diganti supaya seleksi teks dan posisi pembaca layar tidak hilang saat update langsung.
function replaceChanged(el, ...nodes) {
  if (nodes.length === el.childNodes.length && nodes.every((n, i) => n.isEqualNode(el.childNodes[i]))) return;
  el.replaceChildren(...nodes);
}

function appendFacts(container, items) {
  const nodes = items.flatMap(([k, v, className]) => {
    const dt = element('dt', k);
    const dd = element('dd', '', className ? {className} : {});
    if (v instanceof Node) dd.append(v);
    else dd.textContent = v;
    return [dt, dd];
  });
  replaceChanged(container, ...nodes);
}

// Klien HTTP

async function call(path, body) {
  const options = {signal: AbortSignal.timeout(8000)};
  if (body) {
    Object.assign(options, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    });
  }
  const r = await fetch(path, options);
  if (r.status === 401) {
    stopLiveUpdates();
    location.replace('/login');
    throw new Error('Sesi berakhir.');
  }
  if (!r.ok) {
    const detail = await r.json().then(j => j.detail, () => null);
    throw new Error(typeof detail === 'string' ? detail : `Server menjawab ${r.status}.`);
  }
  return r.json();
}
const reason = e => (e instanceof TypeError || e.name === 'TimeoutError'
  ? 'Server dashboard tidak menjawab. Pastikan bot-web masih berjalan.' : e.message);

// Status bersama

let activeRoute = 'overview';
let current = null;
let fresh = false;
let lastFetchedAt = null;
let lastGoodDate = null;
let lastPnl = null;
let latestTrades = [];
let hasLoadedTrades = false;
let latestPairs = null;
let latestSignals = null;
let latestSystem = null;
let chosen = null;
let showAllPairs = false;
let tradeLimit = ROWS_STEP;
let signalLimit = SIGNAL_STEP;
let signalFilter = 'all';

const selectedPair = () => chosen ?? current?.pairs[0]?.pair ?? null;

function describe(s) {
  const open = s.positions.length > 0;
  const held = s.positions.map(p => `${coin(p.amount)} ${p.pair.split('/')[0]}`).join(', ');
  const seen = s.updated_at ? `Kabar terakhir ${ago(Date.now() / 1000 - s.updated_at)}.` : '';
  if (!s.running && open) {
    return {
      alarm: true,
      short: 'Mati (ada posisi)',
      title: 'Bot mati saat masih memegang posisi',
      detail: `${seen} Stop tidak dijaga untuk ${held}. Nyalakan bot lagi, atau jual sendiri di Bybit.`,
    };
  }
  if (s.kill_switch) {
    return {
      alarm: true,
      short: 'Kill switch aktif',
      title: open ? 'Kill switch aktif, posisi sedang dijual' : 'Kill switch aktif',
      detail: `Alasan: ${s.kill_reason}. Bot tidak membuka posisi baru. Setelah bot dihentikan, matikan `
        + 'lewat terminal dengan: uv run bot resume',
    };
  }
  if (!s.started) {
    return {
      short: 'Belum mulai',
      title: 'Bot belum pernah berjalan di mode ini',
      detail: 'Jalankan di terminal: uv run bot run',
    };
  }
  if (!s.running) {
    return {
      short: 'Tidak berjalan',
      title: 'Bot tidak berjalan',
      detail: `${seen} Tidak ada posisi terbuka. Jalankan di terminal: uv run bot run`,
    };
  }
  if (s.daily_loss.used >= s.daily_loss.limit) {
    return {
      short: 'Batas harian penuh',
      title: 'Batas rugi harian tercapai',
      detail: 'Bot berjalan, tapi baru boleh membeli lagi besok (hari UTC).',
    };
  }
  if (open) {
    return {
      short: 'Berjalan (posisi terbuka)',
      title: `Bot berjalan, memegang ${held}`,
      detail: 'Bot menjaga stop dan menunggu sinyal jual.',
    };
  }
  if (s.pair_mode === 'trending') {
    return {
      short: 'Berjalan',
      title: 'Bot berjalan, mencari sinyal beli di pasar yang sedang naik',
      detail: 'Tidak ada posisi terbuka. Bot memantau beberapa pasar USDT dan memegang paling banyak satu posisi.',
    };
  }
  return {
    short: 'Berjalan',
    title: `Bot berjalan, menunggu sinyal beli ${s.pair}`,
    detail: 'Tidak ada posisi terbuka.',
  };
}

function showLimit(name, {used, limit}) {
  const ratio = limit > 0 ? Math.min(100, Math.max(0, (used / limit) * 100)) : 0;
  $(`${name}-bar`).style.width = `${ratio}%`;
  setText(`${name}-used`, `${percent(used)} terpakai`);
  setText(`${name}-limit`, `batas ${percent(limit)}`);
}

function flashPnl(delta) {
  const card = $('pnl-card');
  const cls = delta > 0 ? 'flash-up' : 'flash-down';
  card.classList.remove('flash-up', 'flash-down');
  void card.offsetWidth;
  card.classList.add(cls);
}

function showPositions(s) {
  if (!s.positions.length) {
    replaceChanged($('position'), element('p', 'Tidak ada posisi terbuka.', {className: 'empty muted'}));
    return;
  }
  replaceChanged($('position'), ...s.positions.map(p => {
    const list = element('dl', '', {className: 'facts'});
    const facts = [
      ['Pasar', p.pair, 'mono'],
      ['Waktu buka', dateTime(utc(p.open_date)), ''],
      ['Jumlah', `${coin(p.amount)} ${p.pair.split('/')[0]}`, 'mono'],
      ['Harga beli', rate(p.open_rate), 'mono'],
      ['Stop loss', p.stop_loss ? rate(p.stop_loss) : 'belum ada', 'mono'],
      [
        'Hasil jika kena stop',
        p.result_at_stop === null ? 'belum diketahui' : `${signed(p.result_at_stop)} USDT`,
        p.result_at_stop === null ? '' : `mono ${tone(p.result_at_stop)}`,
      ],
    ];
    appendFacts(list, facts);
    return list;
  }));
}

function showStatus(s) {
  current = s;
  fresh = true;
  const view = describe(s);
  $('state').classList.toggle('alarm', Boolean(view.alarm));
  setText('headline', view.title);
  setText('detail', view.detail);
  updateDocumentTitle(view.title);

  const marketLabel = `${s.pair_mode === 'trending' ? 'Pasar trending' : s.pair} ${s.timeframe}`;
  setText('market', marketLabel);
  setText('sidebar-market', marketLabel);

  const modeBadge = $('mode');
  modeBadge.textContent = MODE_SHORT[s.mode] || s.mode;
  modeBadge.className = s.live_trading ? 'badge is-live' : 'badge';
  modeBadge.title = MODES[s.mode] || s.mode;
  modeBadge.setAttribute('aria-label', `Mode: ${MODES[s.mode] || s.mode}`);

  $('kill-box').hidden = s.kill_switch;
  $('kill').hidden = false;
  setText('kill-note', s.running
    ? 'Menjual posisi yang terbuka dan menghentikan pembelian baru.'
    : 'Bot tidak berjalan, jadi tombol ini hanya mencegah pembelian saat bot dinyalakan lagi.');

  if (lastPnl !== null && Math.abs(s.pnl_after_tax - lastPnl) > 1e-9) {
    flashPnl(s.pnl_after_tax - lastPnl);
  }
  lastPnl = s.pnl_after_tax;

  setText('pnl', `${signed(s.pnl_after_tax)} USDT`, `kpi-value mono ${tone(s.pnl_after_tax)}`);
  const floating = s.positions.length ? `, posisi terbuka ${signed(s.pnl_after_tax - s.realized)}` : '';
  setText('pnl-parts', `Trade selesai ${signed(s.realized)}${floating}. Modal ${number(s.capital_usdt, 0)} USDT, `
    + `pajak jual ${percent(s.sell_tax_rate)}.`);

  showLimit('daily', s.daily_loss);
  showLimit('total', s.total_loss);
  const reset = new Date();
  reset.setUTCHours(24, 0, 0, 0);
  setText('daily-note', 'Di garis batas, bot berhenti membeli sampai pukul '
    + `${reset.toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'})} waktu perangkat ini.`);

  setText('bot-status-label', view.short, view.alarm ? 'kpi-status down' : 'kpi-status');
  setText('status-pair-meta', `${s.pair_mode === 'trending' ? 'Trending' : 'Tetap'} (${s.timeframe})`);
  updateClocks();
  showPositions(s);
  $('overview-body').hidden = false;

  if (!latestPairs) renderPairTotals(s.pairs);
}

// Halaman Pasar

function goToPairChart(pair) {
  const fallbackFirst = (latestPairs?.totals ?? current?.pairs ?? [])[0]?.pair;
  chosen = pair === fallbackFirst ? null : pair;
  if (activeRoute !== 'overview') {
    location.hash = ROUTES.overview.hash;
  } else {
    loadPrice();
  }
  if (pair !== price.pair) {
    priceTitle(pair);
    priceMessage(`Memuat grafik ${pair}...`);
  }
  requestAnimationFrame(() => $('price-title').focus());
}

function renderCurrentPairs(list) {
  const container = $('current-pairs');
  const empty = $('current-pairs-empty');
  if (!Array.isArray(list) || !list.length) {
    container.hidden = true;
    empty.hidden = false;
    setText('current-pairs-count', '');
    setText('current-pairs-empty', 'Belum ada whitelist aktif yang tercatat.');
    return;
  }
  setText('current-pairs-count', `${list.length} pasar aktif`);
  container.hidden = false;
  empty.hidden = true;
  replaceChanged(container, ...list.map(pair => {
    const btn = element('button', pair, {type: 'button', className: 'pair-chip'});
    btn.dataset.chipPair = pair;
    btn.title = `Lihat grafik ${pair} di Ringkasan`;
    return btn;
  }));
}

function renderPairTotals(pairs) {
  const list = Array.isArray(pairs) ? pairs : [];
  $('pairs').hidden = $('pairs-note').hidden = !list.length;
  $('pairs-empty').hidden = list.length > 0;
  if (!list.length) {
    setText('pairs-empty', 'Belum ada posisi atau trade. Daftar ini terisi setelah pembelian pertama.');
  }
  $('more-pairs').hidden = list.length <= PAIRS_SHOWN;
  setText('more-pairs', showAllPairs ? `Tampilkan ${PAIRS_SHOWN} teratas` : `Tampilkan semua pasar (${list.length})`);
  const selected = selectedPair();
  const focused = document.activeElement?.dataset.pair;
  const shown = list.filter((p, i) => showAllPairs || i < PAIRS_SHOWN || p.pair === selected);
  replaceChanged($('pair-rows'), ...shown.map(p => {
    const row = element('tr', '');
    const name = element('th', '', {scope: 'row'});
    const button = element('button', '', {type: 'button'});
    const [base, quote] = p.pair.split('/');
    button.append(`${base}/`, document.createElement('wbr'), quote);
    button.dataset.pair = p.pair;
    button.setAttribute('aria-pressed', String(p.pair === selected));
    name.append(button);
    if (p.open) name.append(element('span', 'posisi terbuka', {className: 'muted pair-state'}));
    row.append(
      name,
      element('td', `${p.wins} dari ${p.trades}`, {className: 'num'}),
      element('td', signed(p.pnl), {className: `num ${tone(p.pnl)}`}),
    );
    return row;
  }));
  if (focused) $('pair-rows').querySelector(`[data-pair="${focused}"]`)?.focus();
}

function renderWhitelistHistory(history) {
  const list = Array.isArray(history) ? history : [];
  $('history-table').hidden = !list.length;
  $('history-empty').hidden = list.length > 0;
  if (!list.length) {
    setText('history-empty', 'Belum ada catatan perubahan whitelist.');
    return;
  }
  replaceChanged($('history-rows'), ...list.map(entry => {
    const row = element('tr', '');
    const cells = [
      ['Waktu', dateTime(new Date(entry.ts_ms)), 'mono'],
      ['Timeframe', entry.timeframe || '-', 'mono'],
      ['Daftar pasar', Array.isArray(entry.pairs) && entry.pairs.length ? entry.pairs.join(', ') : '-', 'mono'],
    ];
    row.append(...cells.map(([label, text, className]) => {
      const td = element('td', text, {className});
      td.dataset.label = label;
      return td;
    }));
    return row;
  }));
}

function showMarkets(data) {
  latestPairs = data;
  $('markets-error').hidden = true;
  renderCurrentPairs(data.current);
  renderPairTotals(data.totals ?? current?.pairs ?? []);
  renderWhitelistHistory(data.history);
}

$('current-pairs').addEventListener('click', event => {
  const btn = event.target.closest('button[data-chip-pair]');
  if (btn) goToPairChart(btn.dataset.chipPair);
});
$('pair-rows').addEventListener('click', event => {
  const btn = event.target.closest('button[data-pair]');
  if (btn) goToPairChart(btn.dataset.pair);
});
$('more-pairs').addEventListener('click', () => {
  showAllPairs = !showAllPairs;
  renderPairTotals(latestPairs?.totals ?? current?.pairs ?? []);
});

// Grafik Lightweight Charts

const color = name => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
const axisTime = (time, type) => new Date(time * 1000).toLocaleString('id-ID',
  type >= 3 ? {hour: '2-digit', minute: '2-digit'}
    : type === 2 ? {day: 'numeric', month: 'short'}
      : type === 1 ? {month: 'short'} : {year: 'numeric'});

function chartOptions(digits = 2) {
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

const DEFAULT_LABELS = ['EMA cepat', 'EMA lambat'];
const price = {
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
const result = {chart: null, signature: '', lastData: null};

function priceColors() {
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

function createPriceChart() {
  price.chart = LC.createChart($('price-chart'), chartOptions(price.digits));
  const quiet = {lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false};
  price.fast = price.chart.addSeries(LC.LineSeries, quiet);
  price.slow = price.chart.addSeries(LC.LineSeries, {...quiet, lineStyle: LC.LineStyle.Dashed});
  price.series = price.chart.addSeries(LC.CandlestickSeries, {priceLineVisible: false, lastValueVisible: false});
  price.markers = LC.createSeriesMarkers(price.series, []);
  priceColors();
  price.chart.subscribeCrosshairMove(p => showLegend(price.candles.find(c => c[0] === p.time)));
}

function showLegend(candle = price.candles.at(-1)) {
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

function showRange() {
  const n = price.candles.length;
  if (!price.chart || !n) return;
  if (!price.bars || price.bars >= n) price.chart.timeScale().fitContent();
  else price.chart.timeScale().setVisibleLogicalRange({from: n - price.bars, to: n + 3});
}

function showTradesOnChart() {
  const candles = price.candles;
  if (!candles.length || !current || !price.chart) return;
  const positions = current.positions.filter(p => p.pair === price.pair);
  const trades = latestTrades.filter(t => t.pair === price.pair);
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

const priceTitle = pair => setText('price-title', pair ? `Harga ${pair} dan transaksi bot` : 'Harga dan transaksi bot');

function priceMessage(text, other) {
  price.pair = null;
  price.candles = [];
  price.lastPayload = null;
  $('price-body').hidden = $('ranges').hidden = true;
  $('price-empty').hidden = false;
  setText('price-empty', text);
  $('show-chart-pair').hidden = !other;
  if (other) {
    $('show-chart-pair').dataset.other = other;
    setText('show-chart-pair', `Lihat grafik ${other}`);
  }
}

function showPrice(payload) {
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
  $('price-body').hidden = $('ranges').hidden = false;
  $('price-empty').hidden = $('show-chart-pair').hidden = true;
  price.pair = pair;
  price.candles = candles;
  price.labels = lines ?? DEFAULT_LABELS;
  price.digits = priceDigits(candles.at(-1)[4]);

  // Hindari inisialisasi grafik saat tab Ringkasan tersembunyi (ukuran 0x0).
  if (activeRoute !== 'overview') return;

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
}

let priceTurn = 0;
async function loadPrice() {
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

$('show-chart-pair').addEventListener('click', () => {
  goToPairChart($('show-chart-pair').dataset.other);
});

function resultColors() {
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

function showTradeSummary(trades, realized) {
  const count = trades.length;
  const wins = trades.filter(t => t.profit_after_tax > 0).length;
  const losses = count - wins;
  const total = typeof realized === 'number'
    ? realized
    : trades.reduce((sum, t) => sum + t.profit_after_tax, 0);

  setText('trade-count', number(count, 0));
  setText('trade-wl', `${wins} / ${losses}`);
  setText('trade-winrate', count > 0 ? percent(wins / count, 1) : '-');
  setText('trade-winrate-note', count > 0
    ? `${wins} untung dari ${count} trade selesai`
    : 'Dihitung jika ada trade selesai');
  setText('trade-total-pnl', `${signed(total)} USDT`, `kpi-value mono ${tone(total)}`);
}

function showResults(trades, realized) {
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
  if (activeRoute !== 'trade') return;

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

// Tabel trade selesai

function showTradeTable(trades) {
  latestTrades = trades;
  hasLoadedTrades = true;
  $('trades').hidden = !trades.length;
  $('trades-empty').hidden = trades.length > 0;
  if (!trades.length) setText('trades-empty', 'Belum ada trade selesai.');

  const visible = trades.slice(0, tradeLimit);
  setText('trades-meta', trades.length ? `Menampilkan ${visible.length} dari ${trades.length} trade` : '');
  $('more').hidden = visible.length >= trades.length;
  $('trades-reset').hidden = tradeLimit <= ROWS_STEP || trades.length <= ROWS_STEP;

  replaceChanged($('rows'), ...visible.map(t => {
    const row = element('tr', '');
    const cells = [
      ['Ditutup', dateTime(utc(t.close_date)), 'mono'],
      ['Pasar', t.pair, 'mono'],
      ['Hasil (USDT)', signed(t.profit_after_tax), `num result ${tone(t.profit_after_tax)}`],
      ['Alasan', REASONS[t.exit_reason] || t.exit_reason || 'tidak tercatat', ''],
      ['Beli', rate(t.open_rate), 'num'],
      ['Jual', rate(t.close_rate), 'num'],
    ];
    row.setAttribute('role', 'row');
    row.append(...cells.map(([label, text, className]) => {
      const cell = element('td', '', {className});
      cell.append(element('span', text));
      cell.dataset.label = label;
      cell.setAttribute('role', 'cell');
      return cell;
    }));
    return row;
  }));
}

$('more').addEventListener('click', () => {
  tradeLimit += ROWS_STEP;
  showTradeTable(latestTrades);
});
$('trades-reset').addEventListener('click', () => {
  tradeLimit = ROWS_STEP;
  showTradeTable(latestTrades);
});

// Halaman Sinyal

function updateSignalFilterButtons(items) {
  const allowedCount = items.filter(i => i.allowed).length;
  const blockedCount = items.length - allowedCount;
  const labels = {
    all: `Semua (${items.length})`,
    allowed: `Diterima (${allowedCount})`,
    blocked: `Ditolak (${blockedCount})`,
  };
  for (const btn of $('signal-filters').children) {
    const key = btn.dataset.filter;
    btn.textContent = labels[key];
    btn.setAttribute('aria-pressed', String(key === signalFilter));
  }
}

function renderSignals() {
  if (!latestSignals) return;
  const items = Array.isArray(latestSignals.items) ? latestSignals.items : [];
  const totalRecorded = typeof latestSignals.total === 'number' ? latestSignals.total : items.length;
  updateSignalFilterButtons(items);

  const filtered = signalFilter === 'allowed'
    ? items.filter(i => i.allowed)
    : signalFilter === 'blocked'
      ? items.filter(i => !i.allowed)
      : items;
  const visible = filtered.slice(0, signalLimit);

  $('signals-table').hidden = !visible.length;
  $('signals-empty').hidden = visible.length > 0;
  if (!items.length) {
    setText('signals-empty', 'Belum ada sinyal yang tercatat di jurnal.');
  } else if (!filtered.length) {
    const filterName = signalFilter === 'allowed' ? 'diterima' : 'ditolak';
    setText('signals-empty', `Tidak ada sinyal dengan keputusan ${filterName}.`);
  }

  setText('signals-meta', items.length
    ? `Menampilkan ${visible.length} dari ${filtered.length} (${totalRecorded} tercatat)`
    : `${totalRecorded} tercatat`);
  $('more-signals').hidden = visible.length >= filtered.length;

  replaceChanged($('signal-rows'), ...visible.map(item => {
    const row = element('tr', '');
    const decisionBadge = element(
      'span',
      item.allowed ? 'Diterima' : 'Ditolak',
      {className: `decision ${item.allowed ? 'allowed' : 'blocked'}`},
    );
    const shadowText = typeof item.shadow_p_up === 'number' && Number.isFinite(item.shadow_p_up)
      ? number(item.shadow_p_up, 4)
      : '-';
    const cells = [
      ['Waktu', dateTime(new Date(item.ts_ms)), 'mono'],
      ['Pair', item.pair || '-', 'mono'],
      ['Keputusan', decisionBadge, ''],
      ['Alasan', item.reason || '-', ''],
      ['Stake (USDT)', typeof item.stake_usdt === 'number' && Number.isFinite(item.stake_usdt) ? number(item.stake_usdt, 2) : '-', 'num'],
      ['Harga', typeof item.rate === 'number' && Number.isFinite(item.rate) && item.rate > 0 ? rate(item.rate) : '-', 'num'],
      ['Stop', typeof item.stop === 'number' && Number.isFinite(item.stop) && item.stop > 0 ? rate(item.stop) : '-', 'num'],
      ['shadow_p_up', shadowText, 'num'],
    ];
    row.append(...cells.map(([label, value, className]) => {
      const td = element('td', '', {className});
      if (value instanceof Node) td.append(value);
      else td.textContent = value;
      td.dataset.label = label;
      return td;
    }));
    return row;
  }));
}

$('signal-filters').addEventListener('click', event => {
  const btn = event.target.closest('button[data-filter]');
  if (!btn) return;
  signalFilter = btn.dataset.filter;
  signalLimit = SIGNAL_STEP;
  renderSignals();
});
$('more-signals').addEventListener('click', () => {
  signalLimit += SIGNAL_STEP;
  renderSignals();
});

// Halaman Sistem

function showSystem(data) {
  latestSystem = data;
  $('system-error').hidden = true;
  $('system-empty').hidden = true;
  $('system-body').hidden = false;

  const statusText = data.kill_switch
    ? 'Kill switch aktif'
    : !data.started
      ? 'Belum mulai'
      : data.running ? 'Berjalan' : 'Tidak berjalan';

  const hbNode = element('span', '');
  if (data.updated_at) {
    const dtText = dateTime(new Date(data.updated_at * 1000));
    const rel = element('span', ` (${ago(Date.now() / 1000 - data.updated_at)})`, {
      id: 'sys-heartbeat-ago',
      className: 'muted',
    });
    hbNode.append(dtText, rel);
  } else {
    hbNode.textContent = 'Belum ada kabar';
  }

  appendFacts($('sys-status-facts'), [
    ['Mode', MODES[data.mode] || data.mode, data.mode === 'live' ? 'down' : ''],
    ['Status', statusText, data.kill_switch ? 'down' : ''],
    ['Heartbeat terakhir', hbNode, ''],
    [
      'Kill switch',
      data.kill_switch ? `Aktif (${data.kill_reason || 'dinyalakan manual'})` : 'Mati',
      data.kill_switch ? 'down' : '',
    ],
  ]);

  appendFacts($('sys-config-facts'), [
    ['Strategi', data.strategy_name || '-', 'mono'],
    ['Timeframe', data.timeframe || '-', 'mono'],
    ['Mode pair', data.pair_mode === 'trending' ? 'Trending (dinamis)' : data.pair_mode || '-', ''],
    ['Pair konfigurasi', data.pair || '-', 'mono'],
    ['Modal', `${number(data.capital_usdt, 2)} USDT`, 'mono'],
  ]);

  const risk = data.risk || {};
  appendFacts($('sys-risk-facts'), [
    ['Risiko per trade', typeof risk.risk_per_trade === 'number' ? percent(risk.risk_per_trade) : '-', 'mono'],
    ['Batas rugi harian', typeof risk.max_daily_loss === 'number' ? percent(risk.max_daily_loss) : '-', 'mono'],
    [
      'Batas rugi total',
      typeof risk.max_total_drawdown === 'number' ? percent(risk.max_total_drawdown) : '-',
      'mono',
    ],
    [
      'Maks posisi terbuka',
      typeof risk.max_open_positions === 'number' ? number(risk.max_open_positions, 0) : '-',
      'mono',
    ],
    ['Biaya transaksi', typeof risk.fee_rate === 'number' ? percent(risk.fee_rate, 3) : '-', 'mono'],
    [
      'Pajak penjualan',
      typeof risk.sell_tax_rate === 'number' ? `${percent(risk.sell_tax_rate, 2)} (PMK 50/2025)` : '-',
      'mono',
    ],
  ]);

  if (data.last_backup) {
    $('sys-backup-facts').hidden = false;
    $('sys-backup-empty').hidden = true;
    const b = data.last_backup;
    appendFacts($('sys-backup-facts'), [
      ['Nama file', b.name || '-', 'mono'],
      ['Ukuran', formatBytes(b.size_bytes), 'mono'],
      ['Waktu diubah', typeof b.modified_at === 'number' ? dateTime(new Date(b.modified_at * 1000)) : '-', ''],
    ]);
  } else {
    $('sys-backup-facts').hidden = true;
    $('sys-backup-empty').hidden = false;
  }

  const o = data.orphans;
  const orphanFacts = o
    ? [
        ['Pemeriksaan terakhir', dateTime(new Date(o.checked_at * 1000)), ''],
        ['Jumlah', number(o.orphans.length, 0), o.orphans.length ? 'down' : ''],
        ...o.orphans.map(x => [
          x.pair || '-',
          `${x.side} ${x.status}, terisi ${coin(x.filled)} (id ${x.id})`,
          'mono down',
        ]),
      ]
    : [['Pemeriksaan terakhir', 'Belum ada (demo/live saja, tiap 5 menit)', '']];
  appendFacts($('sys-orphan-facts'), orphanFacts);
}

$('system-refresh').addEventListener('click', () => {
  triggerRefresh();
});

// Router (hash)

function updateDocumentTitle(headlineText) {
  const page = ROUTES[activeRoute].title;
  if (activeRoute === 'overview' && headlineText) {
    document.title = `${headlineText} | Bot Bybit`;
  } else {
    document.title = `${page} | Bot Bybit`;
  }
}

function routeFromHash(hash) {
  const clean = (hash || '').trim();
  if (!clean || clean === '#' || clean === '#/') return 'overview';
  return HASH_TO_ROUTE[clean] || 'overview';
}

function activateRoute(route, {scroll = true} = {}) {
  activeRoute = route;
  const meta = ROUTES[route];
  setText('page-title', meta.title);
  updateDocumentTitle(current ? describe(current).title : '');

  for (const [key, cfg] of Object.entries(ROUTES)) {
    $(cfg.view).hidden = key !== route;
  }
  for (const link of $('app-nav').querySelectorAll('a[data-route]')) {
    if (link.dataset.route === route) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }

  if (scroll) window.scrollTo({top: 0, behavior: 'auto'});

  // Pastikan grafik diukur ulang setelah kontainer kembali tampil.
  if (route === 'overview' && price.lastPayload) {
    requestAnimationFrame(() => {
      if (price.chart) price.chart._needsFit = true;
      showPrice(price.lastPayload);
    });
  } else if (route === 'trade' && result.lastData) {
    requestAnimationFrame(() => {
      showResults(result.lastData.trades, result.lastData.realized);
      result.chart?.timeScale().fitContent();
    });
  }

  triggerRefresh();
}

window.addEventListener('hashchange', () => {
  const next = routeFromHash(location.hash);
  if (next !== activeRoute) activateRoute(next);
});

// Pembaruan data dan koneksi SSE / polling

let connState = 'connecting';
let eventSource = null;
let pollTimer = null;
let sseRetryTimer = null;
let debounceTimer = null;
let busy = false;
let pendingRefresh = false;

function setConnection(state) {
  connState = state;
  const box = $('conn-box');
  box.dataset.state = state;
  const labels = {
    connecting: 'Menyambung',
    live: 'Live',
    polling: 'Polling',
    offline: 'Terputus',
  };
  setText('conn-label', labels[state] || state);
}

function updateClocks() {
  if (document.hidden) return;
  if (lastFetchedAt !== null) {
    setText('updated-ago', `Diperbarui ${ago((Date.now() - lastFetchedAt) / 1000)}`);
  }
  if (current?.updated_at) {
    setText('heartbeat-ago', `Heartbeat ${ago(Date.now() / 1000 - current.updated_at)}`);
  } else if (current) {
    setText('heartbeat-ago', 'Belum ada heartbeat');
  }
  const sysHb = $('sys-heartbeat-ago');
  if (sysHb && latestSystem?.updated_at) {
    const next = ` (${ago(Date.now() / 1000 - latestSystem.updated_at)})`;
    if (sysHb.textContent !== next) sysHb.textContent = next;
  }
}

async function refresh() {
  const route = activeRoute;
  const tasks = {status: call('/api/status')};
  if (route === 'overview' || route === 'trade' || !hasLoadedTrades) {
    tasks.trades = call('/api/trades');
  }
  if (route === 'markets') tasks.pairs = call('/api/pairs');
  if (route === 'signals') tasks.signals = call('/api/signals');
  if (route === 'system') tasks.system = call('/api/system');

  const entries = Object.entries(tasks);
  const settled = await Promise.allSettled(entries.map(([, p]) => p));
  const out = Object.fromEntries(entries.map(([key], i) => [key, settled[i]]));

  let firstError = null;

  if (out.status.status === 'fulfilled') {
    showStatus(out.status.value);
  } else {
    fresh = false;
    firstError = firstError ?? out.status.reason;
    // Kill switch hanya menulis satu file, jadi tetap ditawarkan walau keadaan tidak terbaca.
    $('kill-box').hidden = false;
    if (!current) {
      setText('headline', 'Keadaan bot tidak terbaca');
      setText('detail', 'Dashboard mencoba menyambung ulang secara otomatis.');
    } else {
      $('state').classList.remove('alarm');
      setText('headline', 'Keadaan bot sekarang tidak diketahui');
      setText('detail', 'Dashboard kehilangan sambungan. Angka terakhir disimpan sementara.');
    }
  }

  if (out.trades) {
    if (out.trades.status === 'fulfilled') {
      const closed = out.trades.value;
      showTradeSummary(closed, current?.realized);
      showTradeTable(closed);
      showResults(closed, current?.realized);
    } else {
      firstError = firstError ?? out.trades.reason;
      if (!hasLoadedTrades) {
        setText('pnl-empty', reason(out.trades.reason));
        setText('trades-empty', reason(out.trades.reason));
      }
    }
  } else if (hasLoadedTrades && current) {
    showTradeSummary(latestTrades, current.realized);
  }

  if (route === 'overview' && current) {
    const priceError = await loadPrice();
    if (priceError) firstError = firstError ?? priceError;
  }

  if (out.pairs) {
    if (out.pairs.status === 'fulfilled') {
      showMarkets(out.pairs.value);
    } else {
      firstError = firstError ?? out.pairs.reason;
      $('markets-error').hidden = false;
      setText('markets-error', `Gagal memuat whitelist: ${reason(out.pairs.reason)}`);
      if (!latestPairs) {
        setText('current-pairs-empty', reason(out.pairs.reason));
        setText('history-empty', reason(out.pairs.reason));
        if (current) renderPairTotals(current.pairs);
        else setText('pairs-empty', reason(out.pairs.reason));
      }
    }
  }

  if (out.signals) {
    if (out.signals.status === 'fulfilled') {
      latestSignals = out.signals.value;
      $('signals-error').hidden = true;
      renderSignals();
    } else {
      firstError = firstError ?? out.signals.reason;
      $('signals-error').hidden = false;
      setText('signals-error', `Gagal memuat jurnal sinyal: ${reason(out.signals.reason)}`);
      if (!latestSignals) setText('signals-empty', reason(out.signals.reason));
    }
  }

  if (out.system) {
    if (out.system.status === 'fulfilled') {
      showSystem(out.system.value);
    } else {
      firstError = firstError ?? out.system.reason;
      $('system-error').hidden = false;
      setText('system-error', `Gagal memuat data sistem: ${reason(out.system.reason)}`);
      if (!latestSystem) setText('system-empty', reason(out.system.reason));
    }
  }

  $('offline').hidden = !firstError;
  if (firstError) {
    const old = lastGoodDate ? ` Data terakhir diperbarui ${dateTime(lastGoodDate)}.` : '';
    setText('offline', reason(firstError) + old);
    setConnection('offline');
  } else {
    lastGoodDate = new Date();
    lastFetchedAt = Date.now();
    updateClocks();
    if (eventSource && eventSource.readyState === EventSource.OPEN) setConnection('live');
    else setConnection('polling');
  }
}

async function triggerRefresh() {
  if (busy) {
    pendingRefresh = true;
    return;
  }
  busy = true;
  try {
    await refresh();
  } finally {
    busy = false;
    if (pendingRefresh && !document.hidden) {
      pendingRefresh = false;
      triggerRefresh();
    }
  }
}

function scheduleRefresh() {
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => {
    if (!document.hidden) triggerRefresh();
  }, 250);
}

function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(() => {
    if (!document.hidden) triggerRefresh();
  }, REFRESH_MS);
}

function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}

function scheduleSseRetry() {
  clearTimeout(sseRetryTimer);
  sseRetryTimer = setTimeout(() => {
    if (!document.hidden && !eventSource) connectSse();
  }, SSE_RETRY_MS);
}

function connectSse() {
  clearTimeout(sseRetryTimer);
  if (!('EventSource' in window)) {
    setConnection('polling');
    startPolling();
    return;
  }
  if (eventSource) eventSource.close();
  try {
    eventSource = new EventSource('/api/events');
  } catch {
    eventSource = null;
    setConnection('polling');
    startPolling();
    scheduleSseRetry();
    return;
  }
  eventSource.addEventListener('open', () => {
    stopPolling();
    setConnection(connState === 'offline' ? 'offline' : 'live');
  });
  eventSource.addEventListener('update', () => {
    scheduleRefresh();
  });
  eventSource.addEventListener('error', () => {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (connState !== 'offline') setConnection('polling');
    startPolling();
    scheduleSseRetry();
  });
}

function stopLiveUpdates() {
  clearTimeout(debounceTimer);
  clearTimeout(sseRetryTimer);
  stopPolling();
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
}

setInterval(updateClocks, 1000);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    // Tutup SSE dan batalkan jadwal sambung ulang agar tab tersembunyi tidak membebani server.
    clearTimeout(sseRetryTimer);
    sseRetryTimer = null;
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    return;
  }
  updateClocks();
  triggerRefresh();
  if (!eventSource) connectSse();
});
window.addEventListener('pagehide', stopLiveUpdates);
window.addEventListener('pageshow', event => {
  if (event.persisted) {
    connectSse();
    triggerRefresh();
  }
});

// Kontrol tema, rentang grafik, logout, dan kill switch

const isDark = () => document.documentElement.dataset.theme !== 'light';

function applyTheme() {
  const dark = isDark();
  const label = dark ? 'Tema terang' : 'Tema gelap';
  setText('theme-label', label);
  $('theme').setAttribute('aria-label', `Ganti ke ${label.toLowerCase()}`);
  $('theme').querySelector('.icon-sun').hidden = !dark;
  $('theme').querySelector('.icon-moon').hidden = dark;

  if (price.chart) {
    price.chart.applyOptions(chartOptions(price.digits));
    priceColors();
    price.signature = '';
    showTradesOnChart();
  }
  if (result.chart) {
    result.chart.applyOptions(chartOptions());
    resultColors();
  }
}

$('theme').addEventListener('click', () => {
  const next = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('theme', next);
  applyTheme();
});

function pressRange() {
  for (const b of $('ranges').children) {
    b.setAttribute('aria-pressed', String(Number(b.dataset.bars) === price.bars));
  }
}
$('ranges').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  price.bars = Number(button.dataset.bars);
  pressRange();
  showRange();
});

$('logout').addEventListener('click', async () => {
  try {
    await call('/api/logout', {});
    stopLiveUpdates();
    location.replace('/login');
  } catch (e) {
    $('offline').hidden = false;
    setText('offline', `Gagal keluar. ${reason(e)}`);
  }
});

function killEffect() {
  if (!fresh) {
    return 'Keadaan bot tidak terbaca, jadi posisinya tidak diketahui. Bot yang berjalan akan menjual '
      + 'posisi terbuka dan berhenti membeli. Periksa juga posisi di Bybit.';
  }
  const held = current.positions.map(p => `${coin(p.amount)} ${p.pair.split('/')[0]}`).join(', ');
  if (!current.running) {
    return 'Bot sedang tidak berjalan, jadi tidak ada yang dijual sekarang.'
      + (held ? ` Jual sendiri ${held} di Bybit.` : ' Bot tidak akan membeli saat dinyalakan lagi.');
  }
  return held
    ? `Bot akan menjual ${held} di harga pasar dan berhenti membeli.`
    : 'Bot berhenti membeli. Tidak ada posisi yang perlu dijual.';
}

function sending(active) {
  $('kill-confirm').disabled = $('kill-cancel').disabled = active;
  setText('kill-confirm', active ? 'Menyalakan...' : 'Nyalakan kill switch');
}

$('kill').addEventListener('click', () => {
  setText('kill-effect', killEffect());
  setText('kill-error', '');
  $('kill-dialog').showModal();
});
$('kill-cancel').addEventListener('click', () => $('kill-dialog').close());
$('kill-confirm').addEventListener('click', async () => {
  sending(true);
  try {
    await call('/api/kill', {confirm: true});
    $('kill-dialog').close();
    await refresh();
    if (!$('kill-box').hidden) {
      $('kill').hidden = true;
      setText('kill-note', 'Kill switch sudah dinyalakan.');
    }
    $('headline').focus();
  } catch (e) {
    setText('kill-error', `Kill switch belum tentu menyala. ${reason(e)} Cadangan lewat terminal: uv run bot kill`);
    // Escape bisa menutup dialog saat permintaan berjalan; kegagalannya harus tetap terlihat.
    if (!$('kill-dialog').open) $('kill-dialog').showModal();
  } finally {
    sending(false);
  }
  if ($('kill-dialog').open) $('kill-cancel').focus();
});

pressRange();
applyTheme();
activateRoute(routeFromHash(location.hash), {scroll: false});
connectSse();
startPolling();
