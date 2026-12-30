// Halaman Ringkasan: keadaan bot, batas rugi, posisi terbuka, dan judul dokumen.

import {updateClocks} from '../clock.js';
import {MODES, MODE_SHORT, ROUTES} from '../constants.js';
import {$, appendFacts, element, replaceChanged, setText} from '../dom.js';
import {ago, coin, dateTime, number, percent, rate, signed, tone, utc} from '../format.js';
import {renderPairTotals} from './pasar.js';
import {state} from '../state.js';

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

export function showLimit(name, {used, limit}) {
  const ratio = limit > 0 ? Math.min(100, Math.max(0, (used / limit) * 100)) : 0;
  $(`${name}-bar`).style.width = `${ratio}%`;
  setText(`${name}-used`, `${percent(used)} terpakai`);
  setText(`${name}-limit`, `batas ${percent(limit)}`);
}

export function flashPnl(delta) {
  const card = $('pnl-card');
  const cls = delta > 0 ? 'flash-up' : 'flash-down';
  card.classList.remove('flash-up', 'flash-down');
  void card.offsetWidth;
  card.classList.add(cls);
}

export function showPositions(s) {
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
