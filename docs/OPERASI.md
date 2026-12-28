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

WSL 2 butuh `systemd=true` di bagian `[boot]` pada `/etc/wsl.conf`, dan bot ikut mati saat Windows mati atau tidur.

Satu-satunya tampilan web adalah dashboard `bybit-bot-web`; API web Freqtrade tidak dinyalakan.

## Pasar yang ditradingkan

Satu posisi terbuka; banyak pasar hanya di demo (`pair_mode = "trending"` di `config/bot.toml`). Aturannya ada
di `docs/ARCHITECTURE.md`, bagian "Aturan pasar". Setelah mengubah `pair_mode`, restart `bybit-bot`.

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

Pengawas berjalan di komputer yang sama. Jika komputernya mati atau internetnya putus, tidak ada pesan yang terkirim.

## Cadangan

`bot watch` membuat satu `backups/data-<waktu>.zip` per hari (UTC) dan menyimpan 14 yang terbaru. Isinya catatan
trade, keadaan bot, dan file kill switch. Lilin tidak ikut karena bisa diunduh lagi, dan `.env` tidak pernah ikut.
Salin folder `backups/` ke tempat lain; cadangan di disk yang sama hilang bersama disknya.

Memulihkan: hentikan `bybit-bot`, ekstrak zip ke `data/`, hapus `trades.<mode>.sqlite-wal` dan `-shm` yang lama jika
ada, lalu nyalakan lagi.

## Dashboard dari ponsel

Dashboard hanya mendengar di 127.0.0.1 dan butuh `WEB_PASSWORD` (minimal 12 karakter) di `.env`. Untuk membukanya
dari ponsel, pasang Tailscale di kedua perangkat lalu jalankan `tailscale serve 8080` di komputer bot. Jangan
memakai `tailscale funnel`, karena itu membukanya ke internet. Cara lain dengan domain sendiri ada di
`docs/DEPLOY.md` (Cloudflare Tunnel dan Access).
