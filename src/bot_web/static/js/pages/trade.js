// Halaman Trade: ringkasan dan tabel trade selesai.

import {result} from '../charts.js';
import {REASONS, ROWS_STEP} from '../constants.js';
import {$, element, replaceChanged, setText} from '../dom.js';
import {dateTime, number, percent, rate, signed, tone, utc} from '../format.js';
import {state} from '../state.js';

export function showTradeSummary(trades, realized) {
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

const SORT_COLUMNS = {
  close_date: {defaultDir: 'desc', type: 'date'},
  pair: {defaultDir: 'asc', type: 'text'},
  profit_after_tax: {defaultDir: 'desc', type: 'number'},
  exit_reason: {defaultDir: 'asc', type: 'text'},
  open_rate: {defaultDir: 'asc', type: 'number'},
  close_rate: {defaultDir: 'asc', type: 'number'},
};
const SORT_INDICATORS = {asc: '▲', desc: '▼'};

let tradeSort = {key: 'close_date', dir: 'desc'};

function reasonLabel(trade) {
  return REASONS[trade.exit_reason] || trade.exit_reason || 'tidak tercatat';
}

function timestampValue(value) {
  if (value == null || value === '') return null;
  const parsed = utc(value);
  if (parsed instanceof Date) {
    const ms = parsed.getTime();
    return Number.isFinite(ms) ? ms : null;
  }
  if (typeof parsed === 'number') return Number.isFinite(parsed) ? parsed : null;
  const ms = Date.parse(String(parsed));
  return Number.isFinite(ms) ? ms : null;
}

function toFiniteNumber(value) {
  if (value == null || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

function compareNumbers(a, b, factor) {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return (a - b) * factor;
}

function sortValue(trade, key) {
  if (key === 'close_date') return timestampValue(trade.close_date);
  if (key === 'pair') return String(trade.pair || '');
  if (key === 'exit_reason') return reasonLabel(trade);
  return toFiniteNumber(trade[key]);
}

function compareBy(a, b, key, dir) {
  const factor = dir === 'asc' ? 1 : -1;
  const av = sortValue(a, key);
  const bv = sortValue(b, key);
  if (SORT_COLUMNS[key].type === 'text') {
    return av.localeCompare(bv, 'id', {numeric: true, sensitivity: 'base'}) * factor;
  }
  return compareNumbers(av, bv, factor);
}

function sortedTrades(trades) {
  const {key, dir} = tradeSort;
  return [...trades].sort((a, b) => {
    const primary = compareBy(a, b, key, dir);
    if (primary !== 0 || key === 'close_date') return primary;
    return compareBy(a, b, 'close_date', 'desc');
  });
}

function syncSortControls() {
  const {key, dir} = tradeSort;
  const ariaValue = dir === 'asc' ? 'ascending' : 'descending';
  document.querySelectorAll('#trades thead th[aria-sort]').forEach(th => {
    const button = th.querySelector('button[data-sort]');
    if (!button) return;
    const active = button.dataset.sort === key;
    th.setAttribute('aria-sort', active ? ariaValue : 'none');
    const indicator = button.querySelector('.sort-indicator');
    if (indicator) indicator.textContent = active ? SORT_INDICATORS[dir] : '';
  });
  const select = $('trades-sort');
  if (select) {
    const value = `${key}:${dir}`;
    if (select.value !== value) select.value = value;
  }
}

function applySort(key, dir) {
  if (!SORT_COLUMNS[key]) return;
  const nextDir = dir === 'asc' || dir === 'desc'
    ? dir
    : (tradeSort.key === key
      ? (tradeSort.dir === 'asc' ? 'desc' : 'asc')
      : SORT_COLUMNS[key].defaultDir);
  tradeSort = {key, dir: nextDir};
  state.tradeLimit = ROWS_STEP;
  syncSortControls();
  if (state.hasLoadedTrades) showTradeTable(state.latestTrades);
}

export function showTradeTable(trades) {
  state.latestTrades = trades;
  state.hasLoadedTrades = true;
  const hasTrades = trades.length > 0;
  $('trades').hidden = !hasTrades;
  const sortWrap = $('trades-sort-wrap');
  if (sortWrap) sortWrap.hidden = !hasTrades;
  $('trades-empty').hidden = hasTrades;
  if (!hasTrades) setText('trades-empty', 'Belum ada trade selesai.');

  syncSortControls();
  const ordered = sortedTrades(trades);
  const visible = ordered.slice(0, state.tradeLimit);
  setText('trades-meta', hasTrades ? `Menampilkan ${visible.length} dari ${trades.length} trade` : '');
  $('more').hidden = visible.length >= trades.length;
  $('trades-reset').hidden = state.tradeLimit <= ROWS_STEP || trades.length <= ROWS_STEP;

  replaceChanged($('rows'), ...visible.map(t => {
    const row = element('tr', '');
    const cells = [
      ['Ditutup', dateTime(utc(t.close_date)), 'mono'],
      ['Pasar', t.pair, 'mono'],
      ['Hasil (USDT)', signed(t.profit_after_tax), `num result ${tone(t.profit_after_tax)}`],
      ['Alasan', reasonLabel(t), ''],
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

document.querySelectorAll('#trades thead button[data-sort]').forEach(button => {
  button.addEventListener('click', () => applySort(button.dataset.sort));
});

const sortSelect = $('trades-sort');
if (sortSelect) {
  sortSelect.addEventListener('change', () => {
    const [key, dir] = sortSelect.value.split(':');
    applySort(key, dir);
  });
}

$('more').addEventListener('click', () => {
  state.tradeLimit += ROWS_STEP;
  showTradeTable(state.latestTrades);
});
$('trades-reset').addEventListener('click', () => {
  state.tradeLimit = ROWS_STEP;
  showTradeTable(state.latestTrades);
});
