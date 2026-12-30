// Halaman Sistem: konfigurasi, batas risiko, cadangan, dan order orphan.

import {MODES} from '../constants.js';
import {$, appendFacts, element} from '../dom.js';
import {ago, coin, dateTime, formatBytes, number, percent} from '../format.js';
import {state} from '../state.js';

export function showSystem(data) {
  state.latestSystem = data;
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

  appendFacts($('sys-config-facts'), [
    ['Mode', MODES[data.mode] || data.mode, data.mode === 'live' ? 'down' : ''],
    ['Strategi', data.strategy_name || '-', 'mono'],
    ['Timeframe', data.timeframe || '-', 'mono'],
    ['Modal', `${number(data.capital_usdt, 2)} USDT`, 'mono'],
  ]);

  appendFacts($('sys-market-facts'), [
    ['Mode pair', data.pair_mode === 'trending' ? 'Trending (dinamis)' : data.pair_mode || '-', ''],
    ['Pair konfigurasi', data.pair || '-', 'mono'],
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

  appendFacts($('sys-status-facts'), [
    ['Status', statusText, data.kill_switch ? 'down' : ''],
    ['Heartbeat terakhir', hbNode, ''],
    [
      'Kill switch',
      data.kill_switch ? `Aktif (${data.kill_reason || 'dinyalakan manual'})` : 'Mati',
      data.kill_switch ? 'down' : '',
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
