// Konstanta tampilan yang dipakai bersama: label, rute, dan ukuran halaman.

export const REFRESH_MS = 10_000;
export const SSE_RETRY_MS = 30_000;
export const NARROW = matchMedia('(max-width: 639px)').matches;
export const ROWS_STEP = NARROW ? 5 : 10;
export const SIGNAL_STEP = NARROW ? 8 : 15;
export const PAIRS_SHOWN = 5;

export const MODES = {
  demo: 'Demo (uang virtual)',
  dryrun: 'Simulasi di komputer ini',
  live: 'LIVE (uang sungguhan)',
};
export const MODE_SHORT = {
  demo: 'Demo',
  dryrun: 'Simulasi',
  live: 'LIVE',
};
export const REASONS = {
  exit_signal: 'Sinyal jual',
  stop_loss: 'Kena stop',
  trailing_stop_loss: 'Kena stop',
  kill_switch: 'Kill switch',
  emergency_exit: 'Jual darurat',
  force_exit: 'Ditutup manual',
};
export const ROUTES = {
  overview: {hash: '#/', title: 'Ringkasan', view: 'view-overview'},
  trade: {hash: '#/trade', title: 'Trade', view: 'view-trade'},
  markets: {hash: '#/pasar', title: 'Pasar', view: 'view-markets'},
  signals: {hash: '#/sinyal', title: 'Sinyal', view: 'view-signals'},
  system: {hash: '#/sistem', title: 'Sistem', view: 'view-system'},
};
export const HASH_TO_ROUTE = Object.fromEntries(Object.entries(ROUTES).map(([key, cfg]) => [cfg.hash, key]));
