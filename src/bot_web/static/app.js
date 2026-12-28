const REFRESH_MS = 10_000;
const NARROW = matchMedia('(max-width: 639px)').matches;
const ROWS = NARROW ? 5 : 10;
const LC = LightweightCharts;
const $ = id => document.getElementById(id);

const MODES = {demo: 'Demo (uang virtual)', dryrun: 'Simulasi di komputer ini', live: 'LIVE (uang sungguhan)'};
const REASONS = {
  exit_signal: 'Sinyal jual', stop_loss: 'Kena stop', trailing_stop_loss: 'Kena stop',
  kill_switch: 'Kill switch', emergency_exit: 'Jual darurat', force_exit: 'Ditutup manual',
};

// --- Format ---

const number = (n, digits = 2) =>
  n.toLocaleString('id-ID', {minimumFractionDigits: digits, maximumFractionDigits: digits});
const signed = n => {
  const text = number(Math.abs(n));
  return /[1-9]/.test(text) ? (n > 0 ? '+' : '−') + text : text;
};
const tone = n => (signed(n)[0] === '+' ? 'up' : signed(n)[0] === '−' ? 'down' : '');
const percent = n => number(n * 100) + '%';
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

function setText(id, text, className) {
  const el = $(id);
  if (el.textContent !== text) el.textContent = text;
  if (className !== undefined) el.className = className;
}
function element(tag, text, props = {}) {
  return Object.assign(document.createElement(tag), {textContent: text}, props);
}
// Isi yang sama tidak diganti, supaya teks yang dipilih dan posisi pembaca layar tidak hilang tiap 10 detik.
function replaceChanged(el, ...nodes) {
  if (nodes.length === el.childNodes.length && nodes.every((n, i) => n.isEqualNode(el.childNodes[i]))) return;
  el.replaceChildren(...nodes);
}

// --- Server ---

async function call(path, body) {
  const options = {signal: AbortSignal.timeout(8000)};
  if (body) Object.assign(options, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  const r = await fetch(path, options);
  if (r.status === 401) { location.replace('/login'); throw new Error('Sesi berakhir.'); }
  if (!r.ok) {
    const detail = await r.json().then(j => j.detail, () => null);
    throw new Error(typeof detail === 'string' ? detail : `Server menjawab ${r.status}.`);
  }
  return r.json();
}
const reason = e => (e instanceof TypeError || e.name === 'TimeoutError'
  ? 'Server dashboard tidak menjawab. Pastikan bot-web masih berjalan.' : e.message);

// --- Keadaan bot ---

let current = null;
let fresh = false; // false jika pembacaan status terakhir gagal

function describe(s) {
  const open = s.positions.length > 0;
  const held = s.positions.map(p => `${coin(p.amount)} ${p.pair.split('/')[0]}`).join(', ');
  const seen = s.updated_at ? `Kabar terakhir ${ago(Date.now() / 1000 - s.updated_at)}.` : '';
  if (!s.running && open) return {
    alarm: true, title: 'Bot mati saat masih memegang posisi',
    detail: `${seen} Stop tidak dijaga untuk ${held}. Nyalakan bot lagi, atau jual sendiri di Bybit.`,
  };
  if (s.kill_switch) return {
    title: open ? 'Kill switch aktif, posisi sedang dijual' : 'Kill switch aktif',
    detail: `Alasan: ${s.kill_reason}. Bot tidak membuka posisi baru. Setelah bot dihentikan, matikan `
      + 'lewat terminal dengan: uv run bot resume',
  };
  if (!s.started) return {
    title: 'Bot belum pernah berjalan di mode ini', detail: 'Jalankan di terminal: uv run bot run',
  };
  if (!s.running) return {
    title: 'Bot tidak berjalan', detail: `${seen} Tidak ada posisi terbuka. Jalankan di terminal: uv run bot run`,
  };
  if (s.daily_loss.used >= s.daily_loss.limit) return {
    title: 'Batas rugi harian tercapai', detail: 'Bot berjalan, tapi baru boleh membeli lagi besok (hari UTC).',
  };
  if (open) return {title: `Bot berjalan, memegang ${held}`, detail: 'Bot menjaga stop dan menunggu sinyal jual.'};
  if (s.pair_mode === 'trending') return {
    title: 'Bot berjalan, mencari sinyal beli di pasar yang sedang naik',
    detail: 'Tidak ada posisi terbuka. Bot memantau beberapa pasar USDT dan memegang paling banyak satu posisi.',
  };
  return {title: `Bot berjalan, menunggu sinyal beli ${s.pair}`, detail: 'Tidak ada posisi terbuka.'};
}

function showLimit(name, {used, limit}) {
  $(`${name}-bar`).style.width = `${Math.min(100, used / limit * 100)}%`;
  setText(`${name}-used`, `${percent(used)} terpakai`);
  setText(`${name}-limit`, `batas ${percent(limit)}`);
}

function showPositions(s) {
  if (!s.positions.length) {
    replaceChanged($('position'), element('p', 'Tidak ada.', {className: 'muted'}));
    return;
  }
  replaceChanged($('position'), ...s.positions.map(p => {
    const list = element('dl', '', {className: 'facts'});
    const facts = [
      ['Pasar', p.pair],
      ['Jumlah', `${coin(p.amount)} ${p.pair.split('/')[0]}`],
      ['Harga beli', rate(p.open_rate)],
      ['Stop', p.stop_loss ? rate(p.stop_loss) : 'belum ada'],
      ['Hasil jika kena stop', p.result_at_stop === null ? 'belum diketahui' : `${signed(p.result_at_stop)} USDT`],
      ['Dibeli', dateTime(utc(p.open_date))],
    ];
    list.append(...facts.flatMap(([k, v]) => [element('dt', k), element('dd', v)]));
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
  document.title = `${view.title} | Bot Bybit`;
  setText('market', `${s.pair_mode === 'trending' ? 'Pasar trending' : s.pair} ${s.timeframe}`);
  setText('mode', MODES[s.mode] || s.mode, s.live_trading ? 'down' : 'muted');
  $('kill-box').hidden = s.kill_switch;
  $('kill').hidden = false;
  setText('kill-note', s.running ? 'Menjual posisi yang terbuka dan menghentikan pembelian baru.'
    : 'Bot tidak berjalan, jadi tombol ini hanya mencegah pembelian saat bot dinyalakan lagi.');

  setText('pnl', `${signed(s.pnl_after_tax)} USDT`, `value ${tone(s.pnl_after_tax)}`);
  const floating = s.positions.length ? `, posisi terbuka ${signed(s.pnl_after_tax - s.realized)}` : '';
  setText('pnl-parts', `Trade selesai ${signed(s.realized)}${floating}. Modal ${number(s.capital_usdt, 0)} USDT, `
    + `pajak jual ${percent(s.sell_tax_rate)}.`);
  showLimit('daily', s.daily_loss);
  showLimit('total', s.total_loss);
  const reset = new Date();
  reset.setUTCHours(24, 0, 0, 0);
  setText('daily-note', 'Di garis batas, bot berhenti membeli sampai pukul '
    + `${reset.toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'})} waktu perangkat ini.`);
  showPositions(s);
  showPairs(s.pairs);
  $('content').hidden = false;
}

// --- Daftar pasar ---

const PAIRS_SHOWN = 5;
let chosen = null; // pilihan pemilik; null = ikuti posisi terbuka, lalu trade terbaru
let showAllPairs = false;
// null jika belum ada posisi maupun trade: grafiknya mengikuti pair yang ditulis bot.
const selectedPair = () => chosen ?? current?.pairs[0]?.pair ?? null;

function showPairs(pairs) {
  $('pairs').hidden = $('pairs-note').hidden = !pairs.length;
  $('pairs-empty').hidden = pairs.length > 0;
  $('more-pairs').hidden = pairs.length <= PAIRS_SHOWN;
  setText('more-pairs', showAllPairs ? `Tampilkan ${PAIRS_SHOWN} teratas` : `Tampilkan semua pasar (${pairs.length})`);
  const selected = selectedPair();
  const focused = document.activeElement?.dataset.pair;
  const shown = pairs.filter((p, i) => showAllPairs || i < PAIRS_SHOWN || p.pair === selected);
  replaceChanged($('pair-rows'), ...shown.map(p => {
    const row = element('tr', '');
    const name = element('th', '', {scope: 'row'});
    const button = element('button', '', {type: 'button'});
    const [base, quote] = p.pair.split('/');
    button.append(`${base}/`, document.createElement('wbr'), quote); // di layar sempit patah di garis miring
    button.dataset.pair = p.pair;
    button.setAttribute('aria-pressed', String(p.pair === selected));
    name.append(button);
    if (p.open) name.append(element('span', 'posisi terbuka', {className: 'muted small'}));
    row.append(name, element('td', `${p.wins} dari ${p.trades}`, {className: 'num'}),
      element('td', signed(p.pnl), {className: `num ${tone(p.pnl)}`}));
    return row;
  }));
  // Baris yang diganti tidak boleh membuang fokus keyboard.
  if (focused) $('pair-rows').querySelector(`[data-pair="${focused}"]`)?.focus();
}

function choose(pair) {
  chosen = pair === current.pairs[0]?.pair ? null : pair;
  showPairs(current.pairs);
  // Lilin pair lama tidak boleh tampil di bawah judul pair baru selama memuat.
  if (pair !== price.pair) {
    priceTitle(pair);
    priceMessage(`Memuat grafik ${pair}…`);
  }
  loadPrice();
}
$('pair-rows').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button) choose(button.dataset.pair);
});
$('more-pairs').addEventListener('click', () => { showAllPairs = !showAllPairs; showPairs(current.pairs); });

// --- Grafik ---

const color = name => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
const axisTime = (time, type) => new Date(time * 1000).toLocaleString('id-ID',
  type >= 3 ? {hour: '2-digit', minute: '2-digit'} : type === 2 ? {day: 'numeric', month: 'short'}
    : type === 1 ? {month: 'short'} : {year: 'numeric'});

function chartOptions(digits = 2) {
  return {
    autoSize: true,
    layout: {background: {color: 'transparent'}, textColor: color('muted'), fontFamily: '"Fira Sans", sans-serif'},
    grid: {vertLines: {visible: false}, horzLines: {color: color('track')}},
    rightPriceScale: {borderColor: color('line')},
    timeScale: {borderColor: color('line'), timeVisible: true, secondsVisible: false, tickMarkFormatter: axisTime},
    localization: {priceFormatter: n => number(n, digits), timeFormatter: t => dateTime(new Date(t * 1000))},
    // Roda mouse dan geser vertikal tetap menggulir halaman.
    handleScroll: {mouseWheel: false, vertTouchDrag: false},
    handleScale: {mouseWheel: false},
  };
}

const DEFAULT_LABELS = ['EMA cepat', 'EMA lambat'];
// `pair` adalah pemilik lilin yang sedang tampil; null jika tidak ada grafik.
const price = {chart: null, pair: null, candles: [], digits: 2, bars: NARROW ? 72 : 200, lines: [], signature: '',
  labels: DEFAULT_LABELS};
const result = {chart: null, signature: ''};

function priceColors() {
  const [up, down, bg] = [color('up'), color('down'), color('bg')];
  price.series.applyOptions({
    upColor: bg, borderUpColor: up, wickUpColor: up, downColor: down, borderDownColor: down, wickDownColor: down,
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
    element('span', `Buka ${show(open)}`), element('span', `Tertinggi ${show(high)}`),
    element('span', `Terendah ${show(low)}`), element('span', `Tutup ${show(close)}`),
    ema(fast, price.labels[0], 'key'), ema(slow, price.labels[1], 'key slow'),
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
  if (!candles.length) return;
  // Hanya transaksi milik pair yang lilinnya tampil.
  const positions = current.positions.filter(p => p.pair === price.pair);
  const trades = shownTrades.filter(t => t.pair === price.pair);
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
    // Transaksi di lilin yang masih berjalan ditempel ke lilin terakhir yang sudah tutup.
    const time = step ? Math.min(Math.floor(seconds(date) / step) * step, last) : last;
    return side === 'buy'
      ? {time, position: 'belowBar', shape: 'arrowUp', color: color('text'), text: 'Beli'}
      : {time, position: 'aboveBar', shape: 'arrowDown', color: color('text'), text: 'Jual'};
  }).filter(m => known.has(m.time)).sort((a, b) => a.time - b.time);
  price.markers.setMarkers(markers);

  price.lines.forEach(line => price.series.removePriceLine(line));
  const line = (value, title, name) => price.series.createPriceLine(
    {price: value, title, color: color(name), lineWidth: 1, lineStyle: LC.LineStyle.Dotted});
  price.lines = positions.flatMap(p => [
    line(p.open_rate, 'beli', 'text'), ...(p.stop_loss ? [line(p.stop_loss, 'stop', 'down')] : []),
  ]);
}

const priceTitle = pair => setText('price-title', pair ? `Harga ${pair} dan transaksi bot` : 'Harga dan transaksi bot');

// Ganti grafik dengan pesan. `other` = pair yang lilinnya tersedia, ditawarkan lewat tombol.
function priceMessage(text, other) {
  price.pair = null;
  price.candles = [];
  $('price-body').hidden = $('ranges').hidden = true;
  $('price-empty').hidden = false;
  setText('price-empty', text);
  $('show-chart-pair').hidden = !other;
  if (other) {
    $('show-chart-pair').dataset.other = other;
    setText('show-chart-pair', `Lihat grafik ${other}`);
  }
}

function showPrice({pair = selectedPair(), candles, lines, chart_pair}) {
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
  if (!price.chart) createPriceChart();
  if (isNew) {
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
// Mengembalikan error jika gagal. Jawaban yang sudah kedaluwarsa (pilihan berganti) diabaikan.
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
  choose($('show-chart-pair').dataset.other);
  $('price-title').focus();
});

function resultColors() {
  const [up, down] = [color('up'), color('down')];
  result.series.applyOptions({
    topLineColor: up, topFillColor1: 'transparent', topFillColor2: 'transparent',
    bottomLineColor: down, bottomFillColor1: 'transparent', bottomFillColor2: 'transparent',
  });
}

function showResults(trades, realized) {
  $('pnl-chart').hidden = !trades.length;
  $('pnl-empty').hidden = trades.length > 0;
  if (!trades.length) {
    setText('pnl-empty', 'Belum ada trade selesai. Garis pertama muncul setelah bot menjual.');
    return;
  }
  const signature = `${trades.length}|${trades[0].close_date}|${realized}`;
  if (signature === result.signature) return;
  result.signature = signature;
  if (!result.chart) {
    result.chart = LC.createChart($('pnl-chart'), chartOptions());
    result.series = result.chart.addSeries(LC.BaselineSeries, {
      baseValue: {type: 'price', price: 0}, lineWidth: 2, lineType: LC.LineType.WithSteps, priceLineVisible: false,
    });
    result.series.createPriceLine({price: 0, color: color('control'), lineWidth: 1, axisLabelVisible: false});
    resultColors();
  }
  // Server hanya mengirim trade terbaru, jadi garis dimulai dari jumlah trade yang lebih lama.
  let total = realized - trades.reduce((sum, t) => sum + t.profit_after_tax, 0);
  const ordered = trades.toReversed();
  const points = new Map([[seconds(ordered[0].open_date), total]]);
  for (const t of ordered) points.set(seconds(t.close_date), total += t.profit_after_tax);
  result.series.setData([...points].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value})));
  result.chart.timeScale().fitContent();
  $('pnl-chart').setAttribute('aria-label', `Laba/rugi kumulatif ${signed(realized)} USDT dari trade selesai.`);
}

// --- Tabel ---

let showAll = false;
let shownTrades = [];

function showTable(trades) {
  shownTrades = trades;
  $('trades').hidden = !trades.length;
  $('trades-empty').hidden = trades.length > 0;
  setText('trades-empty', 'Belum ada trade selesai.');
  $('more').hidden = trades.length <= ROWS;
  setText('more', showAll ? `Tampilkan ${ROWS} terbaru` : `Tampilkan semua (${trades.length})`);
  replaceChanged($('rows'), ...(showAll ? trades : trades.slice(0, ROWS)).map(t => {
    const row = element('tr', '');
    const cells = [
      ['Ditutup', dateTime(utc(t.close_date)), ''],
      ['Pasar', t.pair, ''],
      ['Hasil (USDT)', signed(t.profit_after_tax), `num result ${tone(t.profit_after_tax)}`],
      ['Alasan', REASONS[t.exit_reason] || t.exit_reason || 'tidak tercatat', ''],
      ['Beli', rate(t.open_rate), 'num'], ['Jual', rate(t.close_rate), 'num'],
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
$('more').addEventListener('click', () => { showAll = !showAll; showTable(shownTrades); });

// --- Pembaruan berkala ---

let lastGood = null;

async function refresh() {
  const [status, trades] = await Promise.allSettled(['/api/status', '/api/trades'].map(path => call(path)));

  if (status.status === 'fulfilled') showStatus(status.value);
  else {
    fresh = false;
    // Kill switch hanya menulis satu file, jadi tetap ditawarkan walau keadaan tidak terbaca.
    $('kill-box').hidden = false;
  }
  if (status.status === 'rejected' && !current) {
    setText('headline', 'Keadaan bot tidak terbaca');
    setText('detail', 'Halaman ini mencoba lagi tiap 10 detik.');
  } else if (status.status === 'rejected') {
    // Jangan biarkan kalimat "berjalan" yang lama terlihat seperti keadaan sekarang.
    $('state').classList.remove('alarm');
    setText('headline', 'Keadaan bot sekarang tidak diketahui');
    setText('detail', 'Dashboard kehilangan sambungan. Halaman ini mencoba lagi tiap 10 detik.');
  }
  const closed = trades.status === 'fulfilled' ? trades.value : null;
  if (current && closed) { showResults(closed, current.realized); showTable(closed); }
  else if (current && !shownTrades.length) {
    setText('pnl-empty', reason(trades.reason));
    setText('trades-empty', reason(trades.reason));
  }
  // Setelah trade, karena penanda di grafik dibuat dari daftar trade itu.
  const priceError = current ? await loadPrice() : undefined;
  const failed = status.reason ?? trades.reason ?? priceError;
  $('offline').hidden = !failed;
  if (failed) {
    const old = lastGood ? ` Angka di bawah terakhir diperbarui ${dateTime(lastGood)}.` : '';
    setText('offline', reason(failed) + old);
  } else lastGood = new Date();
}

let busy = false;
async function tick() {
  if (busy || document.hidden) return;
  busy = true;
  try { await refresh(); } finally { busy = false; }
}
setInterval(tick, REFRESH_MS);
document.addEventListener('visibilitychange', tick);

// --- Kontrol ---

const systemDark = matchMedia('(prefers-color-scheme: dark)');
const isDark = () => (document.documentElement.dataset.theme ?? (systemDark.matches ? 'dark' : 'light')) === 'dark';

function applyTheme() {
  setText('theme', isDark() ? 'Tema terang' : 'Tema gelap');
  if (price.chart) {
    price.chart.applyOptions(chartOptions(price.digits));
    priceColors();
    price.signature = '';
    showTradesOnChart();
  }
  if (result.chart) { result.chart.applyOptions(chartOptions()); resultColors(); }
}
$('theme').addEventListener('click', () => {
  const next = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('theme', next);
  applyTheme();
});
systemDark.addEventListener('change', applyTheme);

function pressRange() {
  for (const b of $('ranges').children) b.setAttribute('aria-pressed', String(Number(b.dataset.bars) === price.bars));
}
$('ranges').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  price.bars = Number(button.dataset.bars);
  pressRange();
  showRange();
});

$('logout').addEventListener('click', async () => {
  try { await call('/api/logout', {}); location.replace('/login'); }
  catch (e) { $('offline').hidden = false; setText('offline', `Gagal keluar. ${reason(e)}`); }
});

function killEffect() {
  if (!fresh) return 'Keadaan bot tidak terbaca, jadi posisinya tidak diketahui. Bot yang berjalan akan menjual '
    + 'posisi terbuka dan berhenti membeli. Periksa juga posisi di Bybit.';
  const held = current.positions.map(p => `${coin(p.amount)} ${p.pair.split('/')[0]}`).join(', ');
  if (!current.running) return 'Bot sedang tidak berjalan, jadi tidak ada yang dijual sekarang.'
    + (held ? ` Jual sendiri ${held} di Bybit.` : ' Bot tidak akan membeli saat dinyalakan lagi.');
  return held ? `Bot akan menjual ${held} di harga pasar dan berhenti membeli.`
    : 'Bot berhenti membeli. Tidak ada posisi yang perlu dijual.';
}

// Selama permintaan berjalan, "Batal" dimatikan karena tidak bisa membatalkan apa pun.
function sending(active) {
  $('kill-confirm').disabled = $('kill-cancel').disabled = active;
  setText('kill-confirm', active ? 'Menyalakan…' : 'Nyalakan kill switch');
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
    // Kotaknya masih tampak berarti keadaan baru tidak terbaca: konfirmasi di sini.
    if (!$('kill-box').hidden) {
      $('kill').hidden = true;
      setText('kill-note', 'Kill switch sudah dinyalakan.');
    }
    $('headline').focus();
  } catch (e) {
    setText('kill-error', `Kill switch belum tentu menyala. ${reason(e)} Cadangan lewat terminal: uv run bot kill`);
    // Escape bisa menutup dialog saat permintaan berjalan; kegagalannya harus tetap terlihat.
    if (!$('kill-dialog').open) $('kill-dialog').showModal();
  } finally { sending(false); }
  if ($('kill-dialog').open) $('kill-cancel').focus();
});

pressRange();
applyTheme();
tick();
