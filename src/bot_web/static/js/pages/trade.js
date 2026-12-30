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

export function showTradeTable(trades) {
  state.latestTrades = trades;
  state.hasLoadedTrades = true;
  $('trades').hidden = !trades.length;
  $('trades-empty').hidden = trades.length > 0;
  if (!trades.length) setText('trades-empty', 'Belum ada trade selesai.');

  const visible = trades.slice(0, state.tradeLimit);
  setText('trades-meta', trades.length ? `Menampilkan ${visible.length} dari ${trades.length} trade` : '');
  $('more').hidden = visible.length >= trades.length;
  $('trades-reset').hidden = state.tradeLimit <= ROWS_STEP || trades.length <= ROWS_STEP;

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
  state.tradeLimit += ROWS_STEP;
  showTradeTable(state.latestTrades);
});
$('trades-reset').addEventListener('click', () => {
  state.tradeLimit = ROWS_STEP;
  showTradeTable(state.latestTrades);
});
