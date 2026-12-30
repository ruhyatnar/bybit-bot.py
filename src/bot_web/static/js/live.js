// Pembaruan data: pengambilan status, SSE, polling cadangan, dan visibilitas tab.

import {call, reason} from './api.js';
import {loadPrice, showResults} from './charts.js';
import {updateClocks} from './clock.js';
import {REFRESH_MS, SSE_RETRY_MS} from './constants.js';
import {$, setText} from './dom.js';
import {dateTime} from './format.js';
import {showStatus} from './pages/overview.js';
import {renderPairTotals, showMarkets} from './pages/pasar.js';
import {renderSignals} from './pages/sinyal.js';
import {showSystem} from './pages/sistem.js';
import {showTradeSummary, showTradeTable} from './pages/trade.js';
import {state} from './state.js';

let connState = 'connecting';
let eventSource = null;
let pollTimer = null;
let sseRetryTimer = null;
let debounceTimer = null;
let busy = false;
let pendingRefresh = false;

export function setConnection(next) {
  connState = next;
  const box = $('conn-box');
  box.dataset.state = next;
  const labels = {
    connecting: 'Menyambung',
    live: 'Live',
    polling: 'Polling',
    offline: 'Terputus',
  };
  setText('conn-label', labels[next] || next);
}

export async function refresh() {
  const route = state.activeRoute;
  const tasks = {status: call('/api/status')};
  if (route === 'overview' || route === 'trade' || !state.hasLoadedTrades) {
    tasks.trades = call('/api/trades');
  }
  if (route === 'markets') tasks.pairs = call('/api/pairs');
  if (route === 'signals') tasks.signals = call('/api/signals');
  if (route === 'system') tasks.system = call('/api/system');

  const entries = Object.entries(tasks);
  const settled = await Promise.allSettled(entries.map(([, p]) => p));
  const out = Object.fromEntries(entries.map(([key], i) => [key, settled[i]]));

  let firstError = null;

  if (out.status.status === 'fulfilled') {
    showStatus(out.status.value);
  } else {
    state.fresh = false;
    firstError = firstError ?? out.status.reason;
    // Kill switch hanya menulis satu file, jadi tetap ditawarkan walau keadaan tidak terbaca.
    $('kill-box').hidden = false;
    if (!state.current) {
      setText('headline', 'Keadaan bot tidak terbaca');
      setText('detail', 'Dashboard mencoba menyambung ulang secara otomatis.');
    } else {
      $('state').classList.remove('alarm');
      setText('headline', 'Keadaan bot sekarang tidak diketahui');
      setText('detail', 'Dashboard kehilangan sambungan. Angka terakhir disimpan sementara.');
    }
  }

  if (out.trades) {
    if (out.trades.status === 'fulfilled') {
      const closed = out.trades.value;
      showTradeSummary(closed, state.current?.realized);
      showTradeTable(closed);
      showResults(closed, state.current?.realized);
    } else {
      firstError = firstError ?? out.trades.reason;
      if (!state.hasLoadedTrades) {
        setText('pnl-empty', reason(out.trades.reason));
        setText('trades-empty', reason(out.trades.reason));
      }
    }
  } else if (state.hasLoadedTrades && state.current) {
    showTradeSummary(state.latestTrades, state.current.realized);
  }

  if (route === 'overview' && state.current) {
    const priceError = await loadPrice();
    if (priceError) firstError = firstError ?? priceError;
  }

  if (out.pairs) {
    if (out.pairs.status === 'fulfilled') {
      showMarkets(out.pairs.value);
    } else {
      firstError = firstError ?? out.pairs.reason;
      $('markets-error').hidden = false;
      setText('markets-error', `Gagal memuat whitelist: ${reason(out.pairs.reason)}`);
      if (!state.latestPairs) {
        setText('current-pairs-empty', reason(out.pairs.reason));
        setText('history-empty', reason(out.pairs.reason));
        if (state.current) renderPairTotals(state.current.pairs);
        else setText('pairs-empty', reason(out.pairs.reason));
      }
    }
  }

  if (out.signals) {
    if (out.signals.status === 'fulfilled') {
      state.latestSignals = out.signals.value;
      $('signals-error').hidden = true;
      renderSignals();
    } else {
      firstError = firstError ?? out.signals.reason;
      $('signals-error').hidden = false;
      setText('signals-error', `Gagal memuat jurnal sinyal: ${reason(out.signals.reason)}`);
      if (!state.latestSignals) setText('signals-empty', reason(out.signals.reason));
    }
  }

  if (out.system) {
    if (out.system.status === 'fulfilled') {
      showSystem(out.system.value);
    } else {
      firstError = firstError ?? out.system.reason;
      $('system-error').hidden = false;
      setText('system-error', `Gagal memuat data sistem: ${reason(out.system.reason)}`);
      if (!state.latestSystem) setText('system-empty', reason(out.system.reason));
    }
  }

  $('offline').hidden = !firstError;
  if (firstError) {
    const old = state.lastGoodDate ? ` Data terakhir diperbarui ${dateTime(state.lastGoodDate)}.` : '';
    setText('offline', reason(firstError) + old);
    setConnection('offline');
  } else {
    state.lastGoodDate = new Date();
    state.lastFetchedAt = Date.now();
    updateClocks();
    if (eventSource && eventSource.readyState === EventSource.OPEN) setConnection('live');
    else setConnection('polling');
  }
}

export async function triggerRefresh() {
  if (busy) {
    pendingRefresh = true;
    return;
  }
  busy = true;
  try {
    await refresh();
  } finally {
    busy = false;
    if (pendingRefresh && !document.hidden) {
      pendingRefresh = false;
      triggerRefresh();
    }
  }
}

export function scheduleRefresh() {
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => {
    if (!document.hidden) triggerRefresh();
  }, 250);
}

export function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(() => {
    if (!document.hidden) triggerRefresh();
  }, REFRESH_MS);
}

export function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}

export function scheduleSseRetry() {
  clearTimeout(sseRetryTimer);
  sseRetryTimer = setTimeout(() => {
    if (!document.hidden && !eventSource) connectSse();
  }, SSE_RETRY_MS);
}

export function connectSse() {
  clearTimeout(sseRetryTimer);
  if (!('EventSource' in window)) {
    setConnection('polling');
    startPolling();
    return;
  }
  if (eventSource) eventSource.close();
  try {
    eventSource = new EventSource('/api/events');
  } catch {
    eventSource = null;
    setConnection('polling');
    startPolling();
    scheduleSseRetry();
    return;
  }
  eventSource.addEventListener('open', () => {
    stopPolling();
    setConnection(connState === 'offline' ? 'offline' : 'live');
  });
  eventSource.addEventListener('update', () => {
    scheduleRefresh();
  });
  eventSource.addEventListener('error', () => {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (connState !== 'offline') setConnection('polling');
    startPolling();
    scheduleSseRetry();
  });
}

export function stopLiveUpdates() {
  clearTimeout(debounceTimer);
  clearTimeout(sseRetryTimer);
  stopPolling();
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
}

export function initLive() {
  setInterval(updateClocks, 1000);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      // Tutup SSE dan batalkan jadwal sambung ulang agar tab tersembunyi tidak membebani server.
      clearTimeout(sseRetryTimer);
      sseRetryTimer = null;
      if (eventSource) {
        eventSource.close();
        eventSource = null;
      }
      return;
    }
    updateClocks();
    triggerRefresh();
    if (!eventSource) connectSse();
  });
  window.addEventListener('pagehide', stopLiveUpdates);
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      connectSse();
      triggerRefresh();
    }
  });
}
