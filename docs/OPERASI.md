# Menjalankan bot terus-menerus (Linux atau WSL 2)

Tiga layanan systemd milik pengguna biasa, tanpa root. Mode tetap diambil dari `config/bot.toml`.

| Layanan | Isi |
| --- | --- |
| `bybit-bot` | `bot run`; dinyalakan lagi otomatis jika berhenti |
| `bybit-bot-watch` | `bot watch`; peringatan detak jantung dan cadangan harian |
| `bybit-bot-web` | dashboard di http://127.0.0.1:8080 |

## Pasang

File layanan menganggap proyek ada di `~/bybit-bot.py`. Jika tidak, ubah dua baris path di `deploy/*.service`.

```bash
uv sync
uv run bot check                       # harus menulis "siap jalan"
mkdir -p ~/.config/systemd/user
cp deploy/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now bybit-bot bybit-bot-watch bybit-bot-web
sudo loginctl enable-linger "$USER"    # tetap jalan setelah logout dan setelah komputer restart
```

`sudo loginctl enable-linger "$USER"` wajib dijalankan supaya layanan tetap jalan setelah logout. Tanpa itu,
layanan berhenti saat pengguna logout. Cek statusnya dengan `loginctl show-user "$USER" -p Linger`.

WSL 2 butuh `systemd=true` di bagian `[boot]` pada `/etc/wsl.conf`, dan bot ikut mati saat Windows mati atau tidur.

Satu-satunya tampilan web adalah dashboard `bybit-bot-web`; API web Freqtrade tidak dinyalakan.

## Pasar yang ditradingkan

Live satu posisi terbuka; demo dan dryrun boleh sampai 3 (`max_open_positions`). Banyak pasar hanya di demo
(`pair_mode = "trending"` di `config/bot.toml`). Aturannya ada di `docs/ARCHITECTURE.md`, bagian "Aturan pasar".
Setelah mengubah `pair_mode` atau `max_open_positions`, restart `bybit-bot`.

## Jaringan

Bot butuh akses langsung ke `api.bybit.com` (live) atau `api-demo.bybit.com` (demo). Cek dari terminal:

```bash
getent hosts api-demo.bybit.com
curl -m 10 https://api-demo.bybit.com/v5/market/time
```

Jika nama host itu mengarah ke halaman blokir ISP atau `curl` gagal, bot tidak bisa jalan dari jaringan itu.
Freqtrade akan berhenti dengan pesan "Could not load markets" dan systemd mencoba lagi tiap 20 detik. Hentikan
layanan bot dengan `systemctl --user stop bybit-bot`, lalu jalankan bot di VPS.

## Sehari-hari

```bash
journalctl --user -u bybit-bot -f      # log bot
systemctl --user restart bybit-bot     # setelah mengubah konfigurasi
systemctl --user stop bybit-bot        # berhenti; stop TIDAK dijaga selama bot mati
```

Setelah mati mendadak, bot butuh sekitar satu menit sebelum jalan lagi, karena `bot run` menolak start selama
detak jantung lama masih terlihat baru. Selama itu stop tidak dijaga.

`bot resume` meminta bot dihentikan dulu, jadi jalankan `systemctl --user stop bybit-bot` sebelumnya.

## Peringatan

`bot watch` memeriksa tiap 30 detik. Jika `updated_at` lebih tua dari 2 menit dan ada posisi terbuka, ia mengirim
pesan Telegram, mengulanginya tiap 30 menit, dan memberi kabar saat pulih. Butuh `TELEGRAM_BOT_TOKEN` dan
`TELEGRAM_CHAT_ID`; tanpa itu peringatan hanya masuk ke log. Cek sekali: `uv run bot watch --once`.

Tanpa Telegram, peringatan hanya tercatat di `journalctl --user -u bybit-bot-watch`. Karena itu, buka
dashboard atau jalankan `uv run bot status` minimal sekali sehari, terutama saat ada posisi terbuka.

Pengawas berjalan di komputer yang sama. Jika komputernya mati atau internetnya putus, tidak ada pesan yang terkirim.

### Order orphan

Di demo dan live, bot mencocokkan order di bursa (24 jam terakhir, pair whitelist dan pair trade terakhir) dengan
database-nya tiap 5 menit. Order yang terbuka atau terisi tetapi tidak dikenal bot masuk ke log (WARNING),
Telegram, `data/orphans.<mode>.json`, dan halaman Sistem di dashboard. Bot **tidak** membatalkan atau menjualnya.
Cara menangani: buka riwayat order di Bybit, pastikan asalnya (order manual, atau order yang terkirim tepat sebelum
crash), lalu batalkan atau jual manual. Selama uji demo, jangan trading manual di akun yang sama.

Saat bot berhenti normal, order yang belum terisi dibatalkan otomatis (`cancel_open_orders_on_exit`).

## Bot mati saat masih memegang posisi

Stop spot hanya berjalan selama bot hidup, karena `stoploss_on_exchange` tidak didukung untuk spot Bybit. Saat bot mati,
posisi tidak dijaga. Dashboard menampilkan alarm merah "Bot mati saat masih memegang posisi" di Ringkasan; tanpa
Telegram, itu satu-satunya peringatan langsung.

Langkah, berurutan:

1. Cek keadaan: buka Ringkasan di dashboard atau jalankan `uv run bot status`. Catat pair, harga masuk, dan stop.
2. Nyalakan bot lagi: `systemctl --user restart bybit-bot` atau `uv run bot run`. Ini langkah utama, karena stop kembali
   dijaga dan penjualan tetap tercatat di database. Sejak 30 Des 2026, restart sekitar 7 sampai 12 detik sampai proses baru berjalan (diukur dari log); selama itu stop belum
   dijaga.
3. Jika bot tidak bisa menyala dan harga sudah dekat atau di bawah stop: jalankan `uv run bot kill`, lalu nyalakan bot.
   Kill switch membuat bot menutup posisi lewat jalurnya sendiri. Diuji di VPS 30 Des 2026 saat bot berjalan
   (`bot kill`): tiga posisi demo ditutup market dengan `exit_reason = kill_switch` dalam sekitar 10 detik, tanpa
   error. Uji saat bot mati (`bot kill`, lalu start) **lulus** di demo 30 Des 2026 22:00 WIB: tiga posisi yang tertinggal
   ditutup `kill_switch` sekitar 12 detik setelah bot dinyalakan, dan entry baru ditolak "kill switch aktif" selama
   aktif. Kill switch tetap aktif sampai pemilik menjalankan `uv run bot resume`.
4. Jika langkah 2 dan 3 tidak bisa dilakukan, jual manual di Bybit (spot), catat waktu dan harga jual, lalu beri tahu
   pemilik. Trade di database tetap terbuka. Freqtrade tidak menutupnya sendiri: ketika penjualan gagal karena saldo
   habis, ia hanya mencari ulang order (`handle_insufficient_funds`, `freqtradebot.py` baris 661 sampai 690, dipanggil
   di baris 1626 dan 2364). Jangan mengubah `data/` atau database secara langsung.

Protections (`src/bot_engine/protections.py`) hanya menahan entry baru. Tidak satu pun dari itu menjual posisi terbuka.

## Cadangan

`bot watch` membuat satu `backups/data-<waktu>.zip` per hari (UTC) dan menyimpan 14 yang terbaru. Isinya catatan
trade, keadaan bot, dan file kill switch. Lilin tidak ikut karena bisa diunduh lagi, dan `.env` tidak pernah ikut.
Salin folder `backups/` ke tempat lain secara berkala; cadangan di disk yang sama hilang bersama disknya.
Contoh dengan `rsync` ke disk lain atau komputer lain lewat SSH (`user@host:path`):

```bash
rsync -a backups/ <tujuan>/bybit-bot-backups/
```

Untuk menyalin otomatis setiap hari, tambahkan baris ini lewat `crontab -e`:

```cron
30 1 * * * rsync -a ~/bybit-bot.py/backups/ <tujuan>/
```

`.env` tidak ada di dalam cadangan dan jangan disalin bersama folder cadangan.

Memulihkan: hentikan `bybit-bot`, ekstrak zip ke `data/`, hapus `trades.<mode>.sqlite-wal` dan `-shm` yang lama jika
ada, lalu nyalakan lagi.

## Dashboard dari ponsel

Dashboard hanya mendengar di 127.0.0.1 dan butuh `WEB_PASSWORD` (minimal 12 karakter) di `.env`. Pembaruan
langsung memakai SSE (`/api/events` dengan `X-Accel-Buffering: no`, otomatis ditutup saat tab disembunyikan)
dan turun ke polling 10 detik jika aliran terputus di balik proxy. Untuk membukanya
dari ponsel, pasang Tailscale di kedua perangkat lalu jalankan `tailscale serve 8080` di komputer bot. Jangan
memakai `tailscale funnel`, karena itu membukanya ke internet. Cara lain dengan domain sendiri ada di
`docs/DEPLOY.md` (Cloudflare Tunnel dan Access).
