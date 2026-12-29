# Deploy: bot di VPS, dashboard lewat Cloudflare

## Kenapa tidak di Cloudflare Pages

Diperiksa 28 Des 2026. Pages menyajikan file statis, dan kode server di Pages (Functions) mengikuti
[batas Workers](https://developers.cloudflare.com/workers/platform/limits/): di paket gratis CPU 10 ms per
permintaan, memori 128 MB, dan pekerjaan dibatalkan saat pengunjung memutus koneksi. Bot ini proses Python yang
harus hidup terus, karena stop dijaga bot tiap ±5 detik, dan catatannya ada di SQLite. Dashboard juga membaca
file di komputer yang sama. Jadi keduanya tidak bisa berjalan di Pages.

Yang bisa dipakai dari Cloudflare adalah Tunnel dan Access: dashboard tetap di VPS, tetapi dibuka lewat domain
Anda sendiri setelah login email.

```
ponsel ── https://bot.domainanda.com ── Cloudflare Access ── Tunnel ── VPS: bot-web di 127.0.0.1:8080
                                                                       └─ bybit-bot, bybit-bot-watch
```

## Yang perlu disiapkan

- VPS Linux kecil yang menyala terus. Pilih lokasi yang dilayani Bybit global; hindari Singapura dan Hong Kong.
  Cek dari VPS sebelum memasang: `curl -s https://api.bybit.com/v5/market/time` harus menjawab `"retCode":0`.
- Domain yang DNS-nya dikelola Cloudflare. Alamat `*.pages.dev` tidak bisa dipakai untuk tunnel.
- `WEB_PASSWORD` di `.env`. Login dashboard tetap berlaku di belakang Access.

## 1. Bot di VPS

Ikuti `docs/OPERASI.md` dengan mode `demo`. Isi kunci langsung di terminal VPS dengan `uv run bot setup`. Jika
kunci API diikat ke IP, pakai IP VPS. Pastikan `uv run bot check` menulis "siap jalan" dan dashboard menjawab di VPS:
`curl -sI http://127.0.0.1:8080/login`.

## 2. Kunci pintunya dulu: Access

Lakukan ini sebelum tunnel dibuat, supaya dashboard tidak sempat terbuka untuk umum.

1. Di dashboard Cloudflare, buka Zero Trust dan buat organisasi jika belum ada.
2. Buat aplikasi Access jenis self-hosted untuk `bot.domainanda.com`, seluruh path.
3. Tambah satu policy Allow yang hanya berisi alamat email Anda, dengan login One-time PIN.

Panduan resmi: [Private web app](https://developers.cloudflare.com/cloudflare-one/setup/secure-private-apps/private-web-app/).

## 3. Tunnel

1. Buat tunnel di dashboard Cloudflare, lalu jalankan perintah pemasangan `cloudflared` yang ditampilkan di VPS.
   Perintah itu memuat token rahasia, jadi jangan menyalinnya ke repo atau chat.
2. Tambah hostname `bot.domainanda.com` dengan layanan `http://localhost:8080`.

Panduan resmi: [Tunnel](https://developers.cloudflare.com/tunnel/get-started/).

`WEB_ADDR` tidak perlu diubah dan port di firewall tidak perlu dibuka. `bot-web` satu-satunya tampilan web; API web
Freqtrade tidak dinyalakan, jadi tidak ada port lain untuk dipasang ke tunnel. Endpoint SSE `/api/events`
sudah mengirim header `X-Accel-Buffering: no`; jika proxy tetap menahan aliran atau memutusnya, dashboard
otomatis turun ke polling 10 detik.

## 4. Periksa

- [ ] Jendela privat ke `https://bot.domainanda.com` menampilkan login Cloudflare, bukan dashboard.
- [ ] Email lain ditolak.
- [ ] Setelah PIN dan kata sandi dashboard, grafik dan status "berjalan" muncul.
- [ ] `http://IP-VPS:8080` tidak bisa dibuka dari luar.

Langkah Cloudflare di halaman ini disusun dari dokumentasi resmi dan belum dicoba dengan akun sungguhan.
