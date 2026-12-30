// Halaman Ringkasan: pita status, bar batas rugi, grid posisi terbuka, dan judul dokumen.

import {call} from '../api.js';
import {price} from '../charts.js';
import {updateClocks} from '../clock.js';
import {MODES, MODE_SHORT, ROUTES} from '../constants.js';
import {$, appendFacts, element, replaceChanged, setText} from '../dom.js';
import {ago, coin, dateTime, number, percent, rate, signed, tone, utc} from '../format.js';
import {renderPairTotals} from './pasar.js';
import {state} from '../state.js';

let chartSnapshot = {pair: null, close: null, synced: false};
let candleTurn = 0;

function activeChartQuote() {
  if (chartSnapshot.synced) return chartSnapshot;
  const last = price.candles.at(-1);
  if (price.pair && Array.isArray(last) && typeof last[4] === 'number' && Number.isFinite(last[4])) {
    return {pair: price.pair, close: last[4]};
  }
  return {pair: null, close: null};
}

async function syncChartQuote() {
  const turn = ++candleTurn;
  try {
    const data = await call('/api/candles');
    if (turn !== candleTurn) return;
    const last = Array.isArray(data?.candles) && data.candles.length ? data.candles.at(-1) : null;
    const close = Array.isArray(last) && typeof last[4] === 'number' && Number.isFinite(last[4]) ? last[4] : null;
    chartSnapshot = {pair: data?.pair ?? null, close, synced: true};
    if (state.current && state.current.positions.length) showPositions(state.current);
  } catch {
    // Biarkan tampilan jujur tanpa jarak ke stop saat lilin gagal dimuat.
  }
}

export function describe(s) {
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
  if (s.daily_loss?.limit > 0 && s.daily_loss.used >= s.daily_loss.limit) {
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

export function showLimit(name, usage) {
  const track = $(`${name}-progress`);
  const bar = $(`${name}-bar`);
  const used = usage?.used;
  const limit = usage?.limit;
  const validLimit = typeof limit === 'number' && Number.isFinite(limit) && limit > 0;
  const validUsed = typeof used === 'number' && Number.isFinite(used) && used >= 0;

  if (!validLimit) {
    if (bar) bar.style.width = '0%';
    if (track) {
      track.dataset.level = 'unavailable';
      track.setAttribute('aria-valuenow', '0');
      track.setAttribute('aria-valuetext', 'Batas tidak tersedia');
    }
    setText(`${name}-used`, 'Batas tidak tersedia');
    setText(`${name}-limit`, '');
    setText(`${name}-state`, 'Batas tidak tersedia', 'limit-state muted');
    return;
  }

  const safeUsed = validUsed ? used : 0;
  const rawPct = (safeUsed / limit) * 100;
  const clampedWidth = Math.min(100, Math.max(0, rawPct));
  const ariaNow = rawPct >= 100 ? 100 : Math.min(99, Math.floor(clampedWidth));
  const shownPct = rawPct >= 100 ? rawPct : Math.min(99.9, Math.floor(rawPct * 10) / 10);
  const pctLabel = `${number(shownPct, 1)}%`;

  let level = 'ok';
  let stateText = 'Dalam batas';
  let stateClass = 'limit-state muted';
  if (rawPct >= 100) {
    level = 'reached';
    stateText = 'Batas tercapai';
    stateClass = 'limit-state down';
  } else if (rawPct >= 75) {
    level = 'warn';
    stateText = 'Mendekati batas';
    stateClass = 'limit-state warn-text';
  }

  if (bar) bar.style.width = `${clampedWidth}%`;
  if (track) {
    track.dataset.level = level;
    track.setAttribute('aria-valuenow', String(ariaNow));
    track.setAttribute(
      'aria-valuetext',
      `${percent(safeUsed)} dari batas ${percent(limit)} (${pctLabel} dari batas), ${stateText.toLowerCase()}`,
    );
  }
  setText(`${name}-used`, `${percent(safeUsed)} terpakai (${pctLabel})`);
  setText(`${name}-limit`, `batas ${percent(limit)}`);
  setText(`${name}-state`, stateText, stateClass);
}

export function flashPnl(delta) {
  const card = $('pnl-card');
  if (!card) return;
  const cls = delta > 0 ? 'flash-up' : 'flash-down';
  card.classList.remove('flash-up', 'flash-down');
  void card.offsetWidth;
  card.classList.add(cls);
}

function emptyPositions(s) {
  const box = element('div', '', {className: 'panel position-empty'});
  const lead = element('p', 'Tidak ada posisi terbuka.', {className: 'position-empty-title'});
  let step;
  if (s.kill_switch) {
    step = 'Kill switch aktif, jadi bot tidak membuka posisi baru. Setelah kondisi aman, matikan lewat terminal dengan: uv run bot resume';
  } else if (!s.started) {
    step = 'Bot belum pernah berjalan di mode ini. Jalankan uv run bot run di terminal untuk mulai memantau pasar.';
  } else if (!s.running) {
    step = 'Bot sedang berhenti. Jalankan uv run bot run di terminal agar bot kembali mencari sinyal beli.';
  } else if (s.daily_loss?.limit > 0 && s.daily_loss.used >= s.daily_loss.limit) {
    step = 'Batas rugi harian sudah tercapai. Bot baru boleh membuka posisi lagi setelah hari UTC berganti.';
  } else if (s.pair_mode === 'trending') {
    step = `Bot berjalan dan memantau pasar trending (${s.timeframe}) untuk sinyal beli. Pantau evaluasi terbaru di halaman Sinyal.`;
  } else {
    step = `Bot berjalan dan menunggu sinyal beli pada ${s.pair} (${s.timeframe}). Pantau evaluasi terbaru di halaman Sinyal.`;
  }
  box.append(lead, element('p', step, {className: 'muted small'}));
  return box;
}

export function showPositions(s) {
  setText('positions-count', s.positions.length ? `${s.positions.length} terbuka` : '0 terbuka');
  if (!s.positions.length) {
    replaceChanged($('position'), emptyPositions(s));
    return;
  }
  const quote = activeChartQuote();
  replaceChanged($('position'), ...s.positions.map(p => {
    const card = element('article', '', {className: 'panel position-card'});
    const head = element('div', '', {className: 'position-head'});
    head.append(
      element('h3', p.pair, {className: 'position-pair mono'}),
      element('span', `${coin(p.amount)} ${p.pair.split('/')[0]}`, {className: 'position-amount mono muted small'}),
    );

    const hasStop = typeof p.stop_loss === 'number' && Number.isFinite(p.stop_loss);
    let distanceText;
    let distanceClass = 'muted small';
    if (!hasStop) {
      distanceText = 'tidak tersedia (tanpa stop)';
    } else if (quote.pair === p.pair && typeof quote.close === 'number' && Number.isFinite(quote.close) && quote.close > 0) {
      const dist = (quote.close - p.stop_loss) / quote.close;
      if (dist <= 0) {
        distanceText = `${signed(dist * 100)}% (di atau bawah stop)`;
        distanceClass = 'mono down';
      } else {
        distanceText = percent(dist);
        distanceClass = 'mono';
      }
    } else {
      distanceText = 'jarak ke stop tidak tersedia, harga terkini hanya untuk pair grafik';
    }

    const list = element('dl', '', {className: 'facts position-facts'});
    appendFacts(list, [
      ['Waktu buka', dateTime(utc(p.open_date)), ''],
      ['Harga masuk', rate(p.open_rate), 'mono'],
      ['Stop', hasStop ? rate(p.stop_loss) : 'tanpa stop', hasStop ? 'mono' : 'muted'],
      ['Jarak ke stop', distanceText, distanceClass],
      [
        'Hasil jika kena stop',
        p.result_at_stop === null ? 'belum diketahui' : `${signed(p.result_at_stop)} USDT`,
        p.result_at_stop === null ? 'muted' : `mono ${tone(p.result_at_stop)}`,
      ],
    ]);
    card.append(head, list);
    return card;
  }));
}

function showStatusStrip(s) {
  setText('status-mode', MODES[s.mode] || s.mode, s.live_trading ? 'status-val is-live' : 'status-val');

  if (s.running) {
    setText('status-running', 'Berjalan', 'status-val status-state is-up');
  } else if (!s.started) {
    setText('status-running', 'Belum mulai', 'status-val status-state is-muted');
  } else {
    setText('status-running', 'Berhenti', 'status-val status-state is-down');
  }

  if (s.kill_switch) {
    const reasonText = s.kill_reason ? `Aktif (${s.kill_reason})` : 'Aktif';
    setText('status-kill', reasonText, 'status-val status-state is-down');
  } else {
    setText('status-kill', 'Mati', 'status-val status-state');
  }

  const hbTime = $('heartbeat-time');
  if (hbTime) {
    if (typeof s.updated_at === 'number' && Number.isFinite(s.updated_at)) {
      hbTime.hidden = false;
      setText('heartbeat-time', dateTime(new Date(s.updated_at * 1000)));
    } else {
      hbTime.hidden = true;
      setText('heartbeat-time', '');
    }
  }
}

export function showStatus(s) {
  state.current = s;
  state.fresh = true;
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

  if (state.lastPnl !== null && Math.abs(s.pnl_after_tax - state.lastPnl) > 1e-9) {
    flashPnl(s.pnl_after_tax - state.lastPnl);
  }
  state.lastPnl = s.pnl_after_tax;

  showStatusStrip(s);

  setText('pnl', `${signed(s.pnl_after_tax)} USDT`, `status-pnl-value mono ${tone(s.pnl_after_tax)}`);
  const floating = s.positions.length ? `, posisi terbuka ${signed(s.pnl_after_tax - s.realized)}` : '';
  setText('pnl-parts', `Trade selesai ${signed(s.realized)}${floating}. Modal ${number(s.capital_usdt, 0)} USDT, `
    + `pajak jual ${percent(s.sell_tax_rate)}.`);

  showLimit('daily', s.daily_loss);
  showLimit('total', s.total_loss);
  const reset = new Date();
  reset.setUTCHours(24, 0, 0, 0);
  setText('daily-note', 'Di garis batas, bot berhenti membeli sampai pukul '
    + `${reset.toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'})} waktu perangkat ini.`);

  updateClocks();
  showPositions(s);
  if (s.positions.length) syncChartQuote();
  $('overview-body').hidden = false;

  if (!state.latestPairs) renderPairTotals(s.pairs);
}

export function updateDocumentTitle(headlineText) {
  const page = ROUTES[state.activeRoute].title;
  if (state.activeRoute === 'overview' && headlineText) {
    document.title = `${headlineText} | Bot Bybit`;
  } else {
    document.title = `${page} | Bot Bybit`;
  }
}
