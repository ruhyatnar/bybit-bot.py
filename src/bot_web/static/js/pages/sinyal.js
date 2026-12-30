// Halaman Sinyal: jurnal keputusan entry.

import {SIGNAL_STEP} from '../constants.js';
import {$, element, replaceChanged, setText} from '../dom.js';
import {dateTime, number, rate} from '../format.js';
import {state} from '../state.js';

export function updateSignalFilterButtons(items) {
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
    btn.setAttribute('aria-pressed', String(key === state.signalFilter));
  }
}

export function renderSignals() {
  if (!state.latestSignals) return;
  const items = Array.isArray(state.latestSignals.items) ? state.latestSignals.items : [];
  const totalRecorded = typeof state.latestSignals.total === 'number' ? state.latestSignals.total : items.length;
  updateSignalFilterButtons(items);

  const filtered = state.signalFilter === 'allowed'
    ? items.filter(i => i.allowed)
    : state.signalFilter === 'blocked'
      ? items.filter(i => !i.allowed)
      : items;
  const visible = filtered.slice(0, state.signalLimit);

  $('signals-table').hidden = !visible.length;
  $('signals-empty').hidden = visible.length > 0;
  if (!items.length) {
    setText('signals-empty', 'Belum ada sinyal yang tercatat di jurnal.');
  } else if (!filtered.length) {
    const filterName = state.signalFilter === 'allowed' ? 'diterima' : 'ditolak';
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
  state.signalFilter = btn.dataset.filter;
  state.signalLimit = SIGNAL_STEP;
  renderSignals();
});
$('more-signals').addEventListener('click', () => {
  state.signalLimit += SIGNAL_STEP;
  renderSignals();
});
