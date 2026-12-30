// Status bersama antar halaman. Modul ES tidak boleh mengisi ulang variabel impor, jadi semua
// nilai yang berubah disimpan sebagai properti satu objek. Modul ini tidak mengimpor modul lain
// selain konstanta.

import {ROWS_STEP, SIGNAL_STEP} from './constants.js';

export const state = {
  activeRoute: 'overview',
  current: null,
  fresh: false,
  lastFetchedAt: null,
  lastGoodDate: null,
  lastPnl: null,
  latestTrades: [],
  hasLoadedTrades: false,
  latestPairs: null,
  latestSignals: null,
  latestSystem: null,
  chosen: null,
  showAllPairs: false,
  marketsFilter: '',
  tradeLimit: ROWS_STEP,
  signalLimit: SIGNAL_STEP,
  signalFilter: 'all',
};

export const selectedPair = () => state.chosen ?? state.current?.pairs[0]?.pair ?? null;
