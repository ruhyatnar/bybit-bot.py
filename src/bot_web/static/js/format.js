// Format angka, waktu, dan ukuran file. Fungsi murni tanpa akses DOM atau status.

export const number = (n, digits = 2) =>
  n.toLocaleString('id-ID', {minimumFractionDigits: digits, maximumFractionDigits: digits});
export const signed = n => {
  const text = number(Math.abs(n));
  return /[1-9]/.test(text) ? (n > 0 ? '+' : '−') + text : text;
};
export const tone = n => (signed(n)[0] === '+' ? 'up' : signed(n)[0] === '−' ? 'down' : '');
export const percent = (n, digits = 2) => number(n * 100, digits) + '%';
export const coin = n => n.toLocaleString('id-ID', {maximumFractionDigits: 8});
// Harga koin murah butuh lebih banyak desimal daripada BTC, supaya tidak tampil "0,00".
export const priceDigits = p => (!p || Math.abs(p) >= 100 ? 2 : Math.min(10, 4 - Math.floor(Math.log10(Math.abs(p)))));
export const rate = (p, digits = priceDigits(p)) => number(p, digits);
export const dateTime = date =>
  date.toLocaleString('id-ID', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'});
// Freqtrade menyimpan waktu UTC tanpa zona.
export const utc = text => new Date(text.replace(' ', 'T').replace(/(\.\d{3})\d*$/, '$1') + 'Z');
export const seconds = text => Math.floor(utc(text).getTime() / 1000);
export const ago = s => {
  if (s < 90) return `${Math.max(0, Math.round(s))} detik lalu`;
  if (s < 5400) return `${Math.round(s / 60)} menit lalu`;
  if (s < 129_600) return `${Math.round(s / 3600)} jam lalu`;
  return `${Math.round(s / 86_400)} hari lalu`;
};
export const formatBytes = bytes => {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '-';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${number(bytes / 1024, 1)} KB`;
  return `${number(bytes / (1024 * 1024), 2)} MB`;
};
