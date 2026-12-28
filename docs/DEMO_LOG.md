# Catatan demo

Catatan kondisi bot demo. Tujuan uji ini adalah **alur order** (entry, stop, exit, kill switch, restart),
bukan hasil. `RandomSpot` memakai sinyal acak dan diperkirakan rugi setelah biaya dan pajak 1%.
Hasil di sini tidak menunjukkan apa pun tentang strategi.

## Keadaan awal (28 Des 2026, 16:13 WIB)

| | |
| --- | --- |
| Mode | `demo` (Bybit Demo Trading), bukan live |
| Strategi | `RandomSpot` (sementara, `config/bot.toml`) |
| Timeframe | 1h |
| Modal | 1000 USDT |
| Aturan risiko | risiko 0,5% per trade, rugi harian 2%, kill switch rugi total 10% |
| Biaya | 0,1% per order, pajak jual 1% |
| Posisi terbuka | 0 |
| Laba/rugi | 0,00 USDT |
| Kill switch | mati |
| Layanan | `bybit-bot`, `bybit-bot-web`, `bybit-bot-watch` aktif |
| FreqUI | file UI terpasang; API belum aktif (menunggu `FREQUI_PASSWORD` di `.env`) |
| Telegram | dilewati atas permintaan pemilik |

Catatan sebelum mulai:

- Strategi sebelumnya adalah `EmaCrossSpot` (1 jam). Tidak ada posisi yang tertutup atau terbuka saat diganti.
- `RandomSpot` bisa rugi sampai kill switch, terutama karena biaya dan pajak. Itu bagian dari uji.
  Sesudah kill switch aktif, hanya pemilik yang boleh menjalankan `uv run bot resume`.
- State demo dipakai bersama antar strategi. Rugi `RandomSpot` akan terbawa ke strategi berikutnya
  sampai pemilik mereset state.
- Saat mengganti strategi, `systemctl --user restart` sempat gagal beberapa kali dengan pesan
  "bot mode demo sepertinya sudah berjalan" karena proses lama belum selesai. Restart berhasil
  setelah proses lama berhenti. Layanan tidak perlu diperbaiki.

## Yang diuji

- [ ] Order entry pertama terkirim ke Bybit Demo dengan ukuran dari `RiskGuard`.
- [ ] Stop terpasang dari harga terendah lilin sinyal.
- [ ] Exit sinyal atau stop menutup posisi.
- [ ] Laba/rugi setelah pajak tampil di `bot status` dan dashboard.
- [ ] Bot pulih setelah restart tanpa order ganda.
- [ ] Kill switch menutup posisi bila rugi total mencapai 10%.

Isi bagian "Catatan kejadian" setiap kali kondisi berubah (order, stop, restart, kill switch).

## Catatan kejadian

- 28 Des 2026, 16:13 WIB: bot berjalan dengan `RandomSpot`. Heartbeat normal, belum ada order.
- 28 Des 2026, 16:27 WIB: `bybit-bot` direstart setelah `FREQUI_PASSWORD` diisi pemilik. API FreqUI aktif
  di `127.0.0.1:8081`. Posisi terbuka 0, laba/rugi 0,00, kill switch mati. Pengujian lokal: halaman UI
  terbuka (200), endpoint API tanpa login ditolak (401), port hanya di 127.0.0.1. Login dengan kata sandi
  belum diuji dari sisi bot, karena kata sandi ada di `.env` dan tidak dibaca oleh pengujian ini.
- 28 Des 2026, 21:47 WIB: bot demo pindah ke `TrendSpot` dengan `pair_mode = "trending"` (kode `6d6036c`).
  Sebelum itu, filter kenaikan harian `min_value 0` membuat whitelist kosong saat pasar turun; batas bawah
  dihapus, batas atas 25% dipertahankan. Whitelist sekarang 7 pair (contoh: BTC, SOL, HYPE, AAVE, PUMP).
  Posisi terbuka 0. FreqUI dihapus dari kode dan file UI-nya. `bot-web` jadi satu-satunya dashboard.
  Pengamatan awal: bot hidup dan heartbeat normal; order pertama belum ada.
