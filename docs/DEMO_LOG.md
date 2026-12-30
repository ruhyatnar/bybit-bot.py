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

## Keadaan terkini (30 Des 2026, 22:20 WIB)

Bot demo **aktif** setelah reset database (21:37 WIB), uji `bot kill` saat bot mati (22:00 WIB), dan pemulihan
`bot resume --yes` (22:01 WIB). Hitungan 4 minggu demo dilupakan atas keputusan pemilik.

| | |
| --- | --- |
| Lokasi | VPS `tencent-vps` (`~/bybit-bot.py`), RAM 1,9 GB + swap 4 GB, linger aktif |
| Mode / strategi | `demo`, `TrendSpot` 1h, `pair_mode = "trending"`, `max_open_positions = 3` |
| Pair aktif terakhir | 8 pair: `BTC`, `ETH`, `HYPE`, `LIT`, `NEAR`, `PUMP`, `SOL`, `XRP` |
| Layanan | `bybit-bot`, `bybit-bot-web` (`127.0.0.1:8080`), `bybit-bot-watch` semuanya `active` dan `enabled` |
| Posisi terbuka | 2: `PUMP/USDT` (beli `0.003502`, jumlah `30185.3`, stop `0.003382`, buka `22:01:58 WIB`), `SOL/USDT` (beli `60.45`, jumlah `2.3774`, stop `59.1`, buka `22:01:58 WIB`) |
| Trade selesai (sejak reset) | 3 (`kill_switch`): `ETH/USDT` -1,5523; `NEAR/USDT` -0,4921; `STRK/USDT` -0,4778 USDT (total -2,52 USDT setelah pajak) |
| Laba/rugi | `-6.51 USDT` setelah biaya dan pajak penjualan (termasuk nilai wajar dua posisi terbuka; berubah mengikuti harga). Sebelum reset: `-12.85 USDT` |
| Batas rugi / kill switch | `kill switch: mati`, `data/KILL` tidak ada, `baseline_pnl` dan `day_start_pnl` `-2.52 USDT` |
| Model bayangan | `models/lgbm.txt` (`BTCUSDT` 1h, `shadow_only: true`, tidak ikut git) |
| Jurnal | `signals.demo.jsonl` 13 baris (11 diterima, 0 berskor bayangan), `pairs.demo.jsonl` 26 baris |
| Cadangan reset | `backups/reset-trades-20261230-213736/` (6 trade, 9 pairlock, plus folder `asli/`) |

## Keadaan sebelumnya (30 Des 2026, 08:10 WIB)

**Bot demo berhenti sejak 29 Des 2026 22:43 WIB dengan 1 posisi terbuka.** Ketiga layanan `inactive` dan
`disabled`. Hitungan 4 minggu terputus. Alasan (dari pemilik, 30 Des 2026): proses development pindah ke laptop
lewat `git pull` dan `git push`.

| | |
| --- | --- |
| Catatan | Tabel ini keadaan sebelum bot dinyalakan lagi 30 Des 2026 08:55 WIB; lihat "Catatan kejadian" |
| Lokasi | VPS `tencent-vps`; boot terakhir 29 Des 2026 19:09 WIB (boot sebelumnya berakhir `crash`) |
| Mode / strategi | `demo`, `TrendSpot` 1h, `pair_mode = "trending"` (8 pair terakhir: BTC, ETH, HYPE, ICNT, PUMP, SOL, VVV, XRP) |
| Layanan | `bybit-bot` `failed` (status 130 karena SIGINT saat stop), `bybit-bot-web` dan `bybit-bot-watch` `inactive`; ketiganya `disabled` |
| Posisi terbuka | `VVV/USDT`: beli `38.825`, jumlah `1.99`, stake `77.57 USDT`, stop `36.84`, dibuka 29 Des 2026 20:00 WIB. Harga publik 30 Des 08:09 WIB `35.945`, **di bawah stop**. Stop tidak berjalan karena bot mati (`stoploss_on_exchange: False`) |
| Trade selesai | 2 (`kill_switch` -0,93 USDT, `stop_loss` -2,32 USDT; sebelum pajak) |
| Laba/rugi | `-10.82 USDT` setelah biaya dan pajak (`bot status`, dari state terakhir 29 Des 22:43, termasuk VVV yang belum terealisasi) |
| Kill switch | mati |
| Jurnal | `signals.demo.jsonl` 3 baris, `pairs.demo.jsonl` 7 baris |

## Keadaan sebelumnya (29 Des 2026, 14:31 WIB)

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
| Layanan | `bybit-bot` dan `bybit-bot-web` (`http://127.0.0.1:8080`) aktif (direstart `14:14:51 WIB`); `bybit-bot-watch` aktif lagi (dinyalakan `29 Des 2026 15:03 WIB`, sebelumnya `disabled` sejak `28 Des 2026 22:58 WIB`) |
| Dashboard | `bot-web` 5 halaman (Ringkasan, Trade, Pasar, Sinyal, Sistem), tema OLED gelap bawaan, SSE `/api/events`, lilin berjalan live (throttle 5 detik) |
| Jurnal | `pairs.demo.jsonl` (2 baris), `signals.demo.jsonl` (1 baris, `shadow_p_up: null`, Fase 3 ditunda) |
| Telegram | dilewati (`TELEGRAM_*` kosong) |

Catatan:

- Jangan pernah menjalankan dua bot dengan kunci demo yang sama sekaligus: keduanya memakai saldo yang
  sama dan uji "tidak ada order ganda" jadi tidak sah.
- `bybit-bot-watch` aktif lagi. Karena Telegram kosong, peringatan detak jantung hanya masuk ke log
  (`journalctl --user -u bybit-bot-watch`); cek dashboard secara berkala.
- VPS adalah host demo utama dan yang sering aktif. Komputer lokal `COS` hanya untuk development pada
  saat tertentu, lewat `git pull` dan `git push`; bot demo tidak dijalankan di sana.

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
- [x] Order `PUMP/USDT` terlihat di halaman Demo Trading Bybit (dikonfirmasi pemilik lewat web, 29 Des 2026).
- [x] Stop menutup posisi: trade 2 `PUMP/USDT` keluar `stop_loss` di `0.003423` (29 Des 2026 19:20 WIB).
      Exit karena sinyal belum terjadi.
- [x] Pulih sendiri setelah VPS crash dan boot ulang (29 Des 2026 19:09 WIB): layanan aktif sendiri, posisi PUMP
      tetap dijaga, tanpa order ganda. Pulih dari putus koneksi (`RequestTimeout`, 17:38 sampai 19:05 WIB) juga terlihat.
- [x] Peringatan detak jantung bekerja: `bot watch` menulis "tidak berdetak selama 64 menit, padahal ada posisi
      terbuka" (18:41 WIB). Karena Telegram kosong, peringatan hanya masuk log.
- [x] Laba/rugi setelah pajak tampil di `bot status` (`-1.02 USDT`) dan dashboard (diverifikasi E2E
      Playwright pada instans uji terisolasi `/tmp/bot-web-e2e`).
- [x] Bot pulih setelah restart tanpa order ganda (restart `29 Des 2026 14:14:51 WIB` saat `PUMP/USDT`
      terbuka; tetap 1 order beli).
- [x] Kill switch manual (`bot kill`) menutup posisi: `PUMP/USDT` ditutup market sell dalam 5 detik
      (`exit_reason` `kill_switch`, 29 Des 2026 15:18 WIB). Ambang rugi total 10% belum diuji.
- [ ] Kill switch otomatis menutup posisi bila rugi total mencapai 10%.

Isi bagian "Catatan kejadian" setiap kali kondisi berubah (order, stop, restart, kill switch).

## Keputusan pemilik yang masih terbuka

1. ~~Di mana bot demo berjalan~~ — **diputuskan 29 Des 2026: VPS.** `COS` hanya untuk development.
   Jangan menjalankan `bybit-bot` di `COS` selama bot di VPS aktif.
2. Hitungan 4 minggu dimulai dari waktu bot demo terakhir mulai berjalan stabil dengan `TrendSpot`
   di lokasi yang dipilih (di VPS: 28 Des 2026, 21:47 WIB → paling cepat 25 Jan 2027).
3. Uji restart: satu restart terencana saat ada posisi terbuka dicatat di log ini, atau menunggu
   restart alami. Restart terencana tidak dihitung sebagai campur tangan hanya jika pemilik
   memutuskan begitu.
4. Jika kill switch aktif sebelum 4 minggu: butir kill switch lulus, tetapi bot berhenti sampai
   pemilik menjalankan `uv run bot resume`. Pemilik menentukan apakah hitungan 4 minggu diulang.
5. Telegram atau cek dashboard harian untuk peringatan.
6. `bybit-bot.service` di COS masih `enabled` (diamati 29 Des 2026, 22:55 WIB): berulang restart karena
   `RequestTimeout` ke `api-demo.bybit.com`. Jika jaringan COS tersambung ke Bybit (misalnya lewat WARP), bot itu
   bisa memakai kunci demo yang sama dengan VPS, padahal butir 1 melarangnya. Belum dinonaktifkan; menunggu
   keputusan pemilik.
7. **Bot demo di VPS dihentikan dan di-disable 29 Des 2026 22:43 WIB** oleh pemilik karena development pindah ke
   laptop (`git pull`/`git push`), dengan `VVV/USDT` masih terbuka. Masih terbuka: nyalakan lagi di VPS (stop VVV
   akan langsung dijalankan) dan mulai ulang hitungan 4 minggu, atau tutup VVV manual di Bybit Demo. Laptop tetap
   hanya untuk development; jangan menjalankan bot demo di sana selama kunci demonya sama. Pertimbangkan juga RAM VPS
   (lihat kejadian 29 Des 17:38 sampai 19:09).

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
- 29 Des 2026, 14:47 WIB (`tencent-vps`): pemeriksaan progres. `ruff format --check`, `ruff check`, `mypy`
  bersih; `uv run pytest`: 303 lulus. `bybit-bot` dan `bybit-bot-web` aktif; `PUMP/USDT` masih terbuka,
  laba/rugi `-1.21 USDT`, kill switch mati.
- 29 Des 2026, 15:03 WIB (`tencent-vps`): `bybit-bot-watch.service` dinyalakan lagi (`enable --now`) atas
  permintaan pemilik; cadangan harian `backups/data-20261229-080339.zip` terbuat. Telegram tetap kosong,
  peringatan hanya ke log. Pemilik mengonfirmasi order `PUMP/USDT` terlihat di web Bybit Demo, dan memutuskan
  VPS sebagai host demo utama (`COS` hanya development lewat git).
- 29 Des 2026, 15:18 WIB (`tencent-vps`): uji kill switch manual atas permintaan pemilik (`uv run bot kill`).
  `RiskGuard` mencatat "dinyalakan manual" (CRITICAL), Freqtrade menutup `PUMP/USDT` dengan market sell
  (`exit_reason` `kill_switch`, beli `0.00349`, jual `0.003426`, rugi `-0.93 USDT` sebelum pajak) dan terisi
  `15:18:46`. Tidak ada order ganda. Laba/rugi `bot status` `-1.38 USDT` setelah biaya dan pajak.
  `state.demo.json`: `killed: true`. Trade selesai: 1, posisi terbuka: 0. Bot tidak membuka posisi baru
  sampai pemilik menjalankan `uv run bot resume` (setelah bot dihentikan). Keputusan terbuka nomor 4
  (apakah hitungan 4 minggu diulang) berlaku untuk kejadian ini.
- 29 Des 2026, 15:22 WIB (`tencent-vps`): atas permintaan pemilik, kill switch dimatikan oleh asisten: `bybit-bot`
  dihentikan, tunggu state lebih tua dari satu menit, `uv run bot resume --yes`, lalu `bybit-bot` dinyalakan
  lagi. `killed: false`, batas rugi dihitung ulang dari keadaan sekarang (`pnl` `-1.38 USDT` jadi dasar baru).
  Tiga layanan `active`, heartbeat normal, whitelist 7 pair, posisi terbuka 0.
- 29 Des 2026, 16:00 WIB (`tencent-vps`): trade 2 `PUMP/USDT` masuk di `0.003447` (`75149.2`, stake `259.04 USDT`,
  stop `0.003423`). Stake besar karena jarak stop hanya 0,7%; risiko tetap sekitar 0,5% modal termasuk biaya dan pajak.
- 29 Des 2026, 16:11 sampai 19:05 WIB (`tencent-vps`): error websocket Bybit berulang, lalu `Could not load markets`
  dan `RequestTimeout` ke `api-demo.bybit.com`. Mulai sekitar 17:40, log tertulis 3 sampai 5 menit terlambat, tanda
  sistem macet. 18:41 WIB: `bot watch` memperingatkan bot tidak berdetak 64 menit dengan PUMP terbuka.
- 29 Des 2026, 19:09 WIB (`tencent-vps`): VPS boot ulang (`last -x`: boot sebelumnya berakhir `crash`). Penyebab
  belum dipastikan; dugaan kuat kehabisan memori (RAM 1,9 GB), tetapi log OOM sistem tidak bisa dibaca user ini.
  Ketiga layanan aktif sendiri.
- 29 Des 2026, 19:20 WIB (`tencent-vps`): trade 2 `PUMP/USDT` ditutup `stop_loss` di `0.003423` (rugi `-2.32 USDT`
  sebelum pajak). Tidak ada order ganda.
- 29 Des 2026, 20:00 WIB (`tencent-vps`): trade 3 `VVV/USDT` masuk di `38.825` (`1.99`, stake `77.57 USDT`,
  stop `36.84`).
- 29 Des 2026, 22:43 WIB (`tencent-vps`): ketiga layanan dihentikan dan di-disable lewat `systemctl` dari sesi tmux
  pemilik. Freqtrade memperingatkan "1 open trades active". Alasan (dikonfirmasi pemilik 30 Des 2026): development
  pindah ke laptop lewat `git pull` dan `git push`.
- 30 Des 2026, 08:10 WIB (`tencent-vps`): pemeriksaan progres oleh asisten. Bot masih mati; harga publik VVV
  `35.945`, di bawah stop `36.84`. Bot tidak dinyalakan; menunggu keputusan pemilik (keputusan terbuka nomor 7).
- 30 Des 2026, 08:55 WIB (`tencent-vps`): atas permintaan pemilik, ketiga layanan dinyalakan dan di-enable lagi
  (keputusan terbuka nomor 7 selesai). Freqtrade langsung menutup `VVV/USDT` dengan `stop_loss` (terisi 08:55:54,
  rugi `-4.76 USDT` sebelum pajak, `-6,1%`). Rugi jauh melewati jarak stop karena harga turun saat bot mati: contoh
  nyata bahwa stop spot hanya berjalan selama bot hidup. Hitungan 4 minggu dimulai ulang dari sini.
- 30 Des 2026, 09:05 WIB (`tencent-vps`): `bybit-bot` dan `bybit-bot-web` direstart untuk commit `35573a1`
  (`max_open_positions = 3` di demo, `cancel_open_orders_on_exit`, pemeriksa order orphan). Freqtrade memakai
  `max_open_trades: 3`; pemeriksaan orphan pertama ke Bybit Demo berhasil (7 pair, 0 orphan, tanpa error).
  Posisi terbuka 0. `uv run pytest`: 317 lulus.
- 30 Des 2026, 16:23 WIB (`tencent-vps`): `bybit-bot` direstart untuk commit `269ac6a` (guard memakai timeframe
  strategi). Start 11 detik, tiga protections terbaca, tiga posisi terbaca ulang (PUMP id 4, STRK id 5, SOL id 6),
  error 0, heartbeat berjalan.
- 30 Des 2026, 16:24 WIB: uji `bot kill` saat bot berjalan. Ketiga posisi ditutup market dengan `exit_reason =
  kill_switch` dalam sekitar 10 detik (harga tutup PUMP 0,003495; STRK 0,06533; SOL 60,52). Kill switch AKTIF. Bot
  tetap berjalan tanpa entry baru sampai pemilik menjalankan `uv run bot resume`. Keputusan pemilik: apakah hitungan
  4 minggu demo tetap berjalan selama kill switch aktif.
- 30 Des 2026, sekitar 18:57 WIB: atas perintah pemilik, `bybit-bot` dihentikan, `bot resume --yes` dijalankan
  (kill switch mati, batas rugi total dihitung ulang dari -12,85 USDT), lalu bot dinyalakan. Pemilik melupakan
  hitungan 4 minggu demo dan mengizinkan restart selama pengembangan. Log start: protections terbaca,
  `MaxDrawdown` mengunci entry baru sampai 31 Des 10:00 (drawdown 9,06% dalam 72 lilin).
- 30 Des 2026, 19:21 WIB (`tencent-vps`): `bybit-bot` direstart untuk commit `e450f6b` (backtest tanpa kill switch
  rugi-total, model bayangan `models/lgbm.txt`, biaya bolak-balik). `pytest`: 390 lulus. Tiga layanan aktif, kill
  switch mati, tanpa error di log.
- 30 Des 2026, 21:37 WIB (`tencent-vps`): atas perintah pemilik, database trade demo di-reset. `bybit-bot` dihentikan
  (tanpa posisi terbuka, 6 trade tertutup), `trades.demo.sqlite` dipindah ke
  `backups/reset-trades-20261230-213736/` (salinan terbaca: 6 trade, 9 pairlock; berkas asli di `asli/`), `pnl`,
  `baseline_pnl`, dan `day_start_pnl` di `state.demo.json` dijadikan 0, lalu bot dinyalakan. Log start: 0 order
  terbuka, tidak ada kunci pair global, heartbeat berjalan. Efek samping yang disetujui pemilik: kunci `MaxDrawdown`
  (tersimpan di database) lepas, laba/rugi kumulatif kembali 0. `data/riset.sqlite` dan jurnal sinyal tidak disentuh.
- 30 Des 2026, 22:00 WIB (`tencent-vps`): **uji `bot kill` saat bot mati, lulus.** Setelah reset database, `TrendSpot`
  membuka tiga posisi pukul 22:00 (STRK 416,92 @ 0,07242; NEAR 19,16 @ 2,47; ETH 0,08074 @ 1586,52). Langkah:
  `systemctl --user stop bybit-bot` (tiga posisi masih terbuka, penanda `stopped` benar), `bot kill` (file `data/KILL`
  muncul), `systemctl --user start bybit-bot` 22:00:46. Ketiganya ditutup market dengan `exit_reason = kill_switch`
  pukul 22:00:58 sampai 22:00:59 (sekitar 12 detik setelah start): ETH -1,552, NEAR -0,492, STRK -0,478 USDT setelah
  pajak. Entry baru PUMP dan SOL ditolak "kill switch aktif" pukul 22:01:00. Pemulihan: stop, `bot resume --yes`,
  start. Pukul 22:01:58 PUMP dan SOL masuk dari sinyal yang sama; laba/rugi -5,58 USDT berisi nilai wajar dua posisi
  baru setelah pajak jual. Selama bot mati sekitar 40 detik stop spot tidak dijaga.
