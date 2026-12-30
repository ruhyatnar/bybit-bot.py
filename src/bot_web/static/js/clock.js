// Jam relatif ("diperbarui ... lalu") yang berdetak tiap detik.

import {$, setText} from './dom.js';
import {ago} from './format.js';
import {state} from './state.js';

export function updateClocks() {
  if (document.hidden) return;
  if (state.lastFetchedAt !== null) {
    setText('updated-ago', `Diperbarui ${ago((Date.now() - state.lastFetchedAt) / 1000)}`);
  }
  if (state.current?.updated_at) {
    setText('heartbeat-ago', ago(Date.now() / 1000 - state.current.updated_at));
  } else if (state.current) {
    setText('heartbeat-ago', 'Belum tercatat');
  }
  const sysHb = $('sys-heartbeat-ago');
  if (sysHb && state.latestSystem?.updated_at) {
    const next = ` (${ago(Date.now() / 1000 - state.latestSystem.updated_at)})`;
    if (sysHb.textContent !== next) sysHb.textContent = next;
  }
}
