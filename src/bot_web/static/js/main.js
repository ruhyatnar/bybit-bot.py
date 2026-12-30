// Titik masuk dashboard: router hash, tema, rentang grafik, logout, dan kill switch.

import {call, onUnauthorized, reason} from './api.js';
import {
  chartOptions,
  price,
  priceColors,
  result,
  resultColors,
  showPrice,
  showRange,
  showResults,
  showTradesOnChart,
} from './charts.js';
import {HASH_TO_ROUTE, ROUTES} from './constants.js';
import {$, setText} from './dom.js';
import {coin} from './format.js';
import {
  connectSse,
  initLive,
  refresh,
  startPolling,
  stopLiveUpdates,
  triggerRefresh,
} from './live.js';
import {describe, updateDocumentTitle} from './pages/overview.js';
import {state} from './state.js';

function routeFromHash(hash) {
  const clean = (hash || '').trim();
  if (!clean || clean === '#' || clean === '#/') return 'overview';
  return HASH_TO_ROUTE[clean] || 'overview';
}

function activateRoute(route, {scroll = true} = {}) {
  state.activeRoute = route;
  const meta = ROUTES[route];
  setText('page-title', meta.title);
  updateDocumentTitle(state.current ? describe(state.current).title : '');

  for (const [key, cfg] of Object.entries(ROUTES)) {
    $(cfg.view).hidden = key !== route;
  }
  for (const link of $('app-nav').querySelectorAll('a[data-route]')) {
    if (link.dataset.route === route) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }

  if (scroll) window.scrollTo({top: 0, behavior: 'auto'});

  // Pastikan grafik diukur ulang setelah kontainer kembali tampil.
  if (route === 'overview' && price.lastPayload) {
    requestAnimationFrame(() => {
      if (price.chart) price.chart._needsFit = true;
      showPrice(price.lastPayload);
    });
  } else if (route === 'trade' && result.lastData) {
    requestAnimationFrame(() => {
      showResults(result.lastData.trades, result.lastData.realized);
      result.chart?.timeScale().fitContent();
    });
  }

  triggerRefresh();
}

window.addEventListener('hashchange', () => {
  const next = routeFromHash(location.hash);
  if (next !== state.activeRoute) activateRoute(next);
});

// Kontrol tema, rentang grafik, logout, dan kill switch

const isDark = () => document.documentElement.dataset.theme !== 'light';

function applyTheme() {
  const dark = isDark();
  const label = dark ? 'Tema terang' : 'Tema gelap';
  setText('theme-label', label);
  $('theme').setAttribute('aria-label', `Ganti ke ${label.toLowerCase()}`);
  $('theme').querySelector('.icon-sun').hidden = !dark;
  $('theme').querySelector('.icon-moon').hidden = dark;

  if (price.chart) {
    price.chart.applyOptions(chartOptions(price.digits));
    priceColors();
    price.signature = '';
    showTradesOnChart();
  }
  if (result.chart) {
    result.chart.applyOptions(chartOptions());
    resultColors();
  }
}

$('theme').addEventListener('click', () => {
  const next = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('theme', next);
  applyTheme();
});

function pressRange() {
  for (const b of $('ranges').children) {
    b.setAttribute('aria-pressed', String(Number(b.dataset.bars) === price.bars));
  }
}
$('ranges').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  price.bars = Number(button.dataset.bars);
  pressRange();
  showRange();
});

$('logout').addEventListener('click', async () => {
  try {
    await call('/api/logout', {});
    stopLiveUpdates();
    location.replace('/login');
  } catch (e) {
    $('offline').hidden = false;
    setText('offline', `Gagal keluar. ${reason(e)}`);
  }
});

function killEffect() {
  if (!state.fresh) {
    return 'Keadaan bot tidak terbaca, jadi posisinya tidak diketahui. Bot yang berjalan akan menjual '
      + 'posisi terbuka dan berhenti membeli. Periksa juga posisi di Bybit.';
  }
  const held = state.current.positions.map(p => `${coin(p.amount)} ${p.pair.split('/')[0]}`).join(', ');
  if (!state.current.running) {
    return 'Bot sedang tidak berjalan, jadi tidak ada yang dijual sekarang.'
      + (held ? ` Jual sendiri ${held} di Bybit.` : ' Bot tidak akan membeli saat dinyalakan lagi.');
  }
  return held
    ? `Bot akan menjual ${held} di harga pasar dan berhenti membeli.`
    : 'Bot berhenti membeli. Tidak ada posisi yang perlu dijual.';
}

function sending(active) {
  $('kill-confirm').disabled = $('kill-cancel').disabled = active;
  setText('kill-confirm', active ? 'Menyalakan...' : 'Nyalakan kill switch');
}

$('kill').addEventListener('click', () => {
  setText('kill-effect', killEffect());
  setText('kill-error', '');
  $('kill-dialog').showModal();
});
$('kill-cancel').addEventListener('click', () => $('kill-dialog').close());
$('kill-confirm').addEventListener('click', async () => {
  sending(true);
  try {
    await call('/api/kill', {confirm: true});
    $('kill-dialog').close();
    await refresh();
    if (!$('kill-box').hidden) {
      $('kill').hidden = true;
      setText('kill-note', 'Kill switch sudah dinyalakan.');
    }
    $('headline').focus();
  } catch (e) {
    setText('kill-error', `Kill switch belum tentu menyala. ${reason(e)} Cadangan lewat terminal: uv run bot kill`);
    // Escape bisa menutup dialog saat permintaan berjalan; kegagalannya harus tetap terlihat.
    if (!$('kill-dialog').open) $('kill-dialog').showModal();
  } finally {
    sending(false);
  }
  if ($('kill-dialog').open) $('kill-cancel').focus();
});

onUnauthorized(stopLiveUpdates);
$('system-refresh').addEventListener('click', () => {
  triggerRefresh();
});
initLive();
pressRange();
applyTheme();
activateRoute(routeFromHash(location.hash), {scroll: false});
connectSse();
startPolling();
