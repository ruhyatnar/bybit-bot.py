// Klien HTTP dashboard. Sesi berakhir ditangani lewat kait yang dipasang main.js, supaya modul
// ini tidak bergantung pada pembaruan langsung (menghindari impor melingkar).

let unauthorized = () => {};
export const onUnauthorized = fn => {
  unauthorized = fn;
};

export async function call(path, body) {
  const options = {signal: AbortSignal.timeout(8000)};
  if (body) {
    Object.assign(options, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    });
  }
  const r = await fetch(path, options);
  if (r.status === 401) {
    unauthorized();
    location.replace('/login');
    throw new Error('Sesi berakhir.');
  }
  if (!r.ok) {
    const detail = await r.json().then(j => j.detail, () => null);
    throw new Error(typeof detail === 'string' ? detail : `Server menjawab ${r.status}.`);
  }
  return r.json();
}
export const reason = e => (e instanceof TypeError || e.name === 'TimeoutError'
  ? 'Server dashboard tidak menjawab. Pastikan bot-web masih berjalan.' : e.message);
