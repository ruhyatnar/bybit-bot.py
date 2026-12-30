// Halaman Pasar: whitelist aktif, ringkasan per pasar, dan riwayat whitelist.

import {loadPrice, price, priceMessage, priceTitle} from '../charts.js';
import {PAIRS_SHOWN, ROUTES} from '../constants.js';
import {$, element, replaceChanged, setText} from '../dom.js';
import {dateTime, signed, tone} from '../format.js';
import {selectedPair, state} from '../state.js';

export function goToPairChart(pair) {
  const fallbackFirst = (state.latestPairs?.totals ?? state.current?.pairs ?? [])[0]?.pair;
  state.chosen = pair === fallbackFirst ? null : pair;
  if (state.activeRoute !== 'overview') {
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

export function renderCurrentPairs(list) {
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

function currentPairTotals() {
  return state.latestPairs?.totals ?? state.current?.pairs ?? [];
}

export function renderPairTotals(pairs) {
  const list = Array.isArray(pairs) ? pairs : [];
  const raw = state.marketsFilter ?? '';
  const trimmed = raw.trim();
  const query = trimmed.toLowerCase();
  const input = $('markets-filter');
  if (input.value !== raw) input.value = raw;
  $('markets-filter-reset').hidden = !raw;

  const filtered = query
    ? list.filter(p => String(p.pair ?? '').toLowerCase().includes(query))
    : list;
  const selected = selectedPair();
  const focused = document.activeElement?.dataset.pair;
  const shown = filtered.filter((p, i) => state.showAllPairs || i < PAIRS_SHOWN || p.pair === selected);

  $('pairs').hidden = $('pairs-note').hidden = !filtered.length;
  const empty = $('pairs-empty');
  empty.hidden = filtered.length > 0;
  if (!filtered.length) {
    const msg = query
      ? `Tidak ada pasar yang cocok dengan "${trimmed}". Hapus kata kunci untuk melihat semua pasar.`
      : 'Belum ada posisi atau trade. Daftar ini terisi setelah pembelian pertama.';
    if (empty.textContent !== msg) empty.textContent = msg;
  }
  setText('markets-filter-count', `Menampilkan ${shown.length} dari ${list.length} pasar`);

  $('more-pairs').hidden = filtered.length <= PAIRS_SHOWN;
  setText(
    'more-pairs',
    state.showAllPairs
      ? `Tampilkan ${PAIRS_SHOWN} teratas`
      : query
        ? `Tampilkan semua hasil (${filtered.length})`
        : `Tampilkan semua pasar (${filtered.length})`,
  );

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

export function renderWhitelistHistory(history) {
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

export function showMarkets(data) {
  state.latestPairs = data;
  $('markets-error').hidden = true;
  renderCurrentPairs(data.current);
  renderPairTotals(data.totals ?? state.current?.pairs ?? []);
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
$('markets-filter').addEventListener('input', event => {
  state.marketsFilter = event.target.value;
  renderPairTotals(currentPairTotals());
});
$('markets-filter-reset').addEventListener('click', () => {
  const input = $('markets-filter');
  state.marketsFilter = '';
  input.value = '';
  renderPairTotals(currentPairTotals());
  input.focus();
});
$('more-pairs').addEventListener('click', () => {
  state.showAllPairs = !state.showAllPairs;
  renderPairTotals(currentPairTotals());
});

$('show-chart-pair').addEventListener('click', () => {
  goToPairChart($('show-chart-pair').dataset.other);
});
