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

## Keadaan terkini (29 Des 2026, 14:31 WIB)

| | |
| --- | --- |
| Lokasi | VPS `tencent-vps` (`~/bybit-bot.py`), RAM 1,9 GB + swap 4 GB, linger aktif (`Linger=yes`) |
| Mode | `demo` (Bybit Demo Trading), bukan live |
| Strategi | `TrendSpot` (`config/bot.toml`), timeframe `1h` |
| `pair_mode` | `trending` (7 pair aktif terakhir: BTC, CAP, ETH, HYPE, PUMP, SOL, XRP) |
| Modal | `1000 USDT` |
| Aturan risiko | sama (risiko 0,5% per trade, rugi harian 2%, kill switch rugi total 10%; biaya 0,1% per order, pajak jual 1%) |
| Posisi terbuka | `1`: `PUMP/USDT` (beli `0.00349`, jumlah `13113.4`, stop `0.003153`, dibuka `29 Des 2026 11:06 WIB` / `04:06 UTC`) |
| Trade selesai | `0` |
| Laba/rugi | `-1.02 USDT` setelah biaya dan pajak penjualan (`uv run bot status`) |
| Kill switch | `mati` |
| Layanan | `bybit-bot` dan `bybit-bot-web` (`http://127.0.0.1:8080`) aktif (direstart `14:14:51 WIB`); `bybit-bot-watch` nonaktif (`disabled` sejak `28 Des 2026 22:58 WIB`) |
| Dashboard | `bot-web` 5 halaman (Ringkasan, Trade, Pasar, Sinyal, Sistem), tema OLED gelap bawaan, SSE `/api/events`, lilin berjalan live (throttle 5 detik) |
| Jurnal | `pairs.demo.jsonl` (2 baris), `signals.demo.jsonl` (1 baris, `shadow_p_up: null`, Fase 3 ditunda) |
| Telegram | dilewati (`TELEGRAM_*` kosong) |

Catatan:

- Jangan pernah menjalankan dua bot dengan kunci demo yang sama sekaligus: keduanya memakai saldo yang
  sama dan uji "tidak ada order ganda" jadi tidak sah.
- Karena `bybit-bot-watch` nonaktif, tidak ada peringatan detak jantung maupun cadangan otomatis harian
  baru sampai layanan itu diaktifkan lagi.

## Riwayat keadaan (28 Des 2026, 22:45 WIB - komputer lokal `COS`)

| | |
| --- | --- |
| Lokasi | VPS: tidak diketahui dari komputer itu. Komputer lokal `COS` (`~/bybit-bot.py`): terpasang, `bybit-bot` sempat dihentikan karena Bybit diblokir ISP (`blockpage.xlaxiata.id`) |
| Layanan | di `COS`: `bybit-bot` dihentikan (22:43 WIB), lalu aktif lewat Cloudflare WARP (23:29 WIB); `bybit-bot-web` dan `bybit-bot-watch` aktif; linger belum aktif |
| Catatan | state demo lokal baru, terpisah dari VPS; pastikan hanya satu host aktif dengan kunci demo yang sama |

## Yang diuji

- [x] Order entry pertama terkirim ke Bybit Demo dengan ukuran dari `RiskGuard` (`PUMP/USDT`, `stake_usdt`
      `45.84 USDT` di `signals.demo.jsonl`, order beli terisi `13126.6` di `0.00349`, bersih `13113.4`).
- [x] Stop terpasang dari harga terendah lilin sinyal (`stop_loss` `0.003153`, cocok dengan jurnal sinyal).
- [ ] Exit sinyal atau stop menutup posisi.
- [x] Laba/rugi setelah pajak tampil di `bot status` (`-1.02 USDT`) dan dashboard (diverifikasi E2E
      Playwright pada instans uji terisolasi `/tmp/bot-web-e2e`).
- [x] Bot pulih setelah restart tanpa order ganda (restart `29 Des 2026 14:14:51 WIB` saat `PUMP/USDT`
      terbuka; tetap 1 order beli).
- [ ] Kill switch menutup posisi bila rugi total mencapai 10%.

Isi bagian "Catatan kejadian" setiap kali kondisi berubah (order, stop, restart, kill switch).

## Keputusan pemilik yang masih terbuka

1. Di mana bot demo berjalan: VPS atau komputer lokal. Hanya satu yang boleh aktif sekaligus, dan
   komputer lokal butuh jaringan yang bisa menjangkau Bybit.
2. Hitungan 4 minggu dimulai dari waktu bot demo terakhir mulai berjalan stabil dengan `TrendSpot`
   di lokasi yang dipilih (di VPS: 28 Des 2026, 21:47 WIB → paling cepat 25 Jan 2027).
3. Uji restart: satu restart terencana saat ada posisi terbuka dicatat di log ini, atau menunggu
   restart alami. Restart terencana tidak dihitung sebagai campur tangan hanya jika pemilik
   memutuskan begitu.
4. Jika kill switch aktif sebelum 4 minggu: butir kill switch lulus, tetapi bot berhenti sampai
   pemilik menjalankan `uv run bot resume`. Pemilik menentukan apakah hitungan 4 minggu diulang.
5. Telegram atau cek dashboard harian untuk peringatan.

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
- 28 Des 2026, 22:39 WIB: bot dipasang di komputer lokal pemilik (hostname `COS`, folder
  `~/bybit-bot.py`). `config/bot.toml` disalin dari contoh: mode demo, `TrendSpot` 1h,
  `pair_mode = "trending"` (sama dengan VPS). Kunci demo diisi pemilik di `.env` komputer ini
  (`bot check`: siap jalan, mode demo); `ANTHROPIC_API_KEY` dan Telegram kosong. Tiga layanan
  systemd pengguna dipasang dan di-enable. Linger belum aktif (`loginctl enable-linger` butuh
  sudo, belum dijalankan), jadi layanan berhenti saat pemilik logout. State demo baru (catatan trade
  dan state VPS tidak ikut). `bybit-bot` gagal start: Freqtrade "Could not load markets" karena
  `RequestTimeout` ke `api-demo.bybit.com`; DNS di jaringan ini mengarahkan `api-demo.bybit.com`
  dan `api.bybit.com` ke `blockpage.xlaxiata.id` (halaman blokir ISP). Lilin historis juga tidak
  bisa diunduh dari jaringan ini.
- 28 Des 2026, 22:43 WIB: `bybit-bot` dihentikan supaya tidak restart terus tiap 20 detik.
  `bybit-bot-web` (`http://127.0.0.1:8080`, membalas 303 ke login) dan `bybit-bot-watch` aktif
  (peringatan hanya masuk log). Keadaan bot di VPS tidak bisa diperiksa dari komputer ini; jangan
  menjalankan dua bot dengan kunci demo yang sama sekaligus.
- 28 Des 2026, 23:29 WIB: jaringan ke Bybit terbuka lewat Cloudflare WARP setelah resolver sistem
  diarahkan ke link `CloudflareWARP` (`resolvectl`, dilakukan pemilik). `bybit-bot` dinyalakan lagi di
  `COS` dengan `TrendSpot`, pair dinamis, 8 pair (BTC, ETH, SOL, XRP, HYPE, AAVE, PUMP, CAP). Pemuatan
  pasar dari Bybit Demo berhasil, heartbeat normal, tanpa error. Posisi terbuka 0, laba/rugi 0,00 USDT,
  kill switch mati, belum ada order. Bot ini berjalan di komputer lokal, bukan di VPS.
- 28 Des 2026, 22:58 WIB (`tencent-vps`): `bybit-bot-watch.service` dihentikan (Telegram kosong,
  peringatan hanya masuk log) dan kini berstatus `disabled`.
- 29 Des 2026, 11:06 WIB (`tencent-vps`): order entry demo pertama `PUMP/USDT` (`TrendSpot`, 1h)
  diizinkan `RiskGuard` (`stake_usdt` `45.84`, `rate` `0.003492`, `stop` `0.003153`, `shadow_p_up: null`)
  dan terisi di `0.00349` (`13126.6`, bersih `13113.4`).
- 29 Des 2026, 14:14:51 WIB (`tencent-vps`): `bybit-bot` dan `bybit-bot-web` direstart setelah pembaruan
  dashboard 5 halaman + SSE + lilin berjalan live (`CHART_WRITE_INTERVAL_S = 5.0`). Kedua layanan `active`;
  tetap hanya 1 order beli (`PUMP/USDT` terbuka, `0` trade selesai, laba/rugi `-1.02 USDT`, kill switch
  mati). `uv run pytest`: 303 lulus. Uji E2E `playwright-cli` lolos pada instans uji terisolasi (selain
  paginasi `#more` dan `#more-signals` yang datanya masih sedikit) dan halaman `/login` asli pada
  `127.0.0.1:8080` diperiksa tanpa autentikasi.
