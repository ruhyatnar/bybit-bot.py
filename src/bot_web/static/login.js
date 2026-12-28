const $ = id => document.getElementById(id);

$('show').addEventListener('click', () => {
  const visible = $('password').type === 'text';
  $('password').type = visible ? 'password' : 'text';
  $('show').setAttribute('aria-pressed', String(!visible));
});

$('form').addEventListener('submit', async event => {
  event.preventDefault();
  $('error').textContent = '';
  $('submit').disabled = true;
  $('submit').textContent = 'Memeriksa…';
  try {
    const r = await fetch('/api/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password: $('password').value}),
      signal: AbortSignal.timeout(8000),
    });
    if (r.ok) { location.replace('/'); return; }
    $('error').textContent = (await r.json()).detail;
  } catch {
    $('error').textContent = 'Server dashboard tidak menjawab. Pastikan bot-web masih berjalan.';
  }
  $('submit').disabled = false;
  $('submit').textContent = 'Masuk';
  $('password').focus();
});
