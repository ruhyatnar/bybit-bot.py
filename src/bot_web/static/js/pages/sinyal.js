// Halaman Sinyal: jurnal keputusan entry.

import {SIGNAL_STEP} from '../constants.js';
import {$, element, replaceChanged, setText} from '../dom.js';
import {dateTime, number, percent, rate} from '../format.js';
import {state} from '../state.js';

const REASONS_SHOWN = 5;
const SIGNALS_API_LIMIT = 200; // Cocok dengan JOURNAL_SHOWN di app.py.
const EMPTY_REASON_LABEL = 'Tanpa alasan';
const EMPTY_REASONS_MESSAGE = 'Belum ada sinyal yang ditolak. Sinyal ditolak muncul di sini setelah bot mengevaluasi pasar.';

export function renderReasons() {
  if (!state.latestSignals) return;
  const items = Array.isArray(state.latestSignals.items) ? state.latestSignals.items : [];
  const totalRecorded = typeof state.latestSignals.total === 'number' ? state.latestSignals.total : items.length;
  const rejected = items.filter(i => i.allowed === false);

  const scopeText = totalRecorded > items.length
    ? `Dari ${number(rejected.length, 0)} sinyal ditolak yang dimuat (hanya ${number(items.length, 0)} terbaru dari ${number(totalRecorded, 0)} tercatat; batas API ${number(SIGNALS_API_LIMIT, 0)})`
    : `Dari ${number(rejected.length, 0)} sinyal ditolak yang dimuat (maks. ${number(SIGNALS_API_LIMIT, 0)} sinyal terbaru dari API)`;
  setText('signal-reasons-scope', scopeText);

  const list = $('signal-reasons-list');
  const more = $('signal-reasons-more');
  const empty = $('signal-reasons-empty');

  if (!rejected.length) {
    list.hidden = true;
    replaceChanged(list);
    more.hidden = true;
    setText('signal-reasons-more', '');
    empty.hidden = false;
    setText('signal-reasons-empty', EMPTY_REASONS_MESSAGE);
    return;
  }

  const counts = new Map();
  for (const item of rejected) {
    const raw = typeof item.reason === 'string' ? item.reason.trim() : '';
    const label = raw || EMPTY_REASON_LABEL;
    counts.set(label, (counts.get(label) || 0) + 1);
  }
  const ranked = [...counts.entries()].sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'id-ID'),
  );
  const top = ranked.slice(0, REASONS_SHOWN);
  const hiddenCount = ranked.length - top.length;

  empty.hidden = true;
  list.hidden = false;
  replaceChanged(list, ...top.map(([reason, count]) => {
    const share = count / rejected.length;
    const widthPct = Math.min(100, Math.max(0, share * 100));

    const li = element('li', '');
    const row = element('div', '', {className: 'signal-reason-row'});
    const label = element('span', reason, {className: 'signal-reason-label'});
    const stat = element('span', '', {className: 'signal-reason-stat'});
    const countEl = element('span', number(count, 0), {className: 'signal-reason-count'});
    const pctEl = element('span', ` (${percent(share, 1)})`, {className: 'signal-reason-pct'});
    stat.append(countEl, pctEl);
    row.append(label, stat);

    const bar = element('div', '', {className: 'signal-reason-bar'});
    bar.setAttribute('aria-hidden', 'true');
    const fill = element('span', '', {className: 'signal-reason-fill'});
    fill.style.width = `${widthPct.toFixed(2)}%`;
    bar.append(fill);

    li.append(row, bar);
    return li;
  }));

  if (hiddenCount > 0) {
    setText('signal-reasons-more', `dan ${number(hiddenCount, 0)} alasan lain`);
    more.hidden = false;
  } else {
    setText('signal-reasons-more', '');
    more.hidden = true;
  }
}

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
  renderReasons();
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
