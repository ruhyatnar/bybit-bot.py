# Rencana pembangunan bertahap

Catatan serah-terima untuk sesi berikutnya: `docs/LANJUTKAN.md`.

Setiap fase punya syarat lulus. Jika belum lulus, jangan lanjut; perbaiki dulu.
Prompt untuk memulai tiap fase di Claude Code ada di `docs/PROMPTS.md`.

## Fase 0 — Persiapan (dikerjakan pemilik)

- [x] Semua dependensi wajib terpasang; `scripts/check-deps` lolos (VPS; RAM 1,9 GB, di bawah saran 4 GB).
- [x] `uv sync` dan `uv run pytest` lolos (VPS, 28 Des 2026).
- [x] `cp config/bot.example.toml config/bot.toml` dan `cp .env.example .env`.
- [x] Akun Bybit global lolos KYC dari Indonesia (menurut pemilik, 28 Des 2026).
- [x] Kunci API **demo** dibuat sendiri (Read-Write, hanya Spot Trade, tanpa Withdraw/Transfer, diikat IP),
      lalu diisi ke `.env`. (Diterima Bybit dan saldo terbaca; izin dan ikatan IP
      menurut pemilik. Izin order baru terbukti saat order demo pertama.)
- Syarat lulus: `uv run bot check` menulis "siap jalan". **Tercapai 28 Des 2026, mode demo.**

## Fase 1 — Backtest dan strategi sendiri

Strategi contoh, ukuran posisi, stop, dan kill switch sudah ada dan teruji. Fase ini mengganti contoh dengan
ide sendiri. Laporan lengkap: `docs/FASE1.md`.

- [x] `uv run bot download` lalu `uv run bot backtest`; simpan hasil contoh sebagai pembanding. Hasil 5 Jan 2025
      sampai 28 Des 2026: -10,01%, drawdown 10,30%, 40 trade, menang 15%. Kill switch aktif 2 Jun 2025.
      **Digantikan 30 Des 2026:** backtest tidak lagi berhenti di kill switch (hanya dicatat). `EmaCrossSpot` 1 Jun sampai
      22 Nov 2025, 4 pair: 122 trade, -11,75%, drawdown 18,99%, menang 15,6% (`docs/FASE1.md`, bagian "Perbaikan backtest").
- [x] Strategi sendiri: rumus sinyal di `bot_core/signals.py`, dipakai strategi Freqtrade dan backtest sederhana.
      (`BreakoutSpot`, penembusan 100/50 lilin 4 jam. Aturan ini **gugur di uji akhir** (`docs/RISET.md`):
      dipasang untuk melengkapi jalur Fase 1, bukan strategi yang layak dipakai.)
- [x] Tes sinyal: tidak melihat masa depan, dan stop selalu di bawah harga beli.
- [x] Alat cek kebocoran data Freqtrade bersih (jalankan `bot backtest` dulu, supaya file konfigurasinya ada):
      `uv run freqtrade lookahead-analysis --config data/freqtrade.dryrun.json --strategy EmaCrossSpot` dan perintah
      yang sama dengan `recursive-analysis`. Tambahkan `--timerange`; lookahead butuh minimal 10 trade di
      rentang itu. (Diperiksa ulang 30 Des 2026 dan **diperbaiki malam harinya**: `EmaCrossSpot` tanpa bias, 122 sinyal, setelah kill switch rugi-total tidak lagi diberlakukan di backtest. `BreakoutSpot` juga tanpa bias dan kini 46 sinyal, bukan 10 (-0,45%, drawdown 4,29%). Sebelum perbaikan: `EmaCrossSpot` terdeteksi bias pada jalur kill switch di exit; `BreakoutSpot` tidak terdeteksi tetapi hanya 10 trade; lihat `docs/FASE1.md`. `LgbmSpot` baru pada data tiruan.)
- [x] Bandingkan dengan beli lalu simpan, dan dengan `sell_tax_rate` 1% serta 0,21%: `uv run bot compare`
      (CSV dari `research/fetch_klines.py`).
- Syarat lulus: semua tes hijau; backtest 2 tahun menghasilkan laporan (hasil, drawdown, jumlah trade,
  persentase menang) setelah biaya dan pajak. **Tercapai 28 Des 2026.**

## Fase 2 — Demo, dashboard, dan pemantauan

- [ ] `uv run bot run` di mode demo; periksa order pertama di halaman Demo Trading Bybit. (Berjalan di
      `tencent-vps`, host demo utama; order entry demo pertama `PUMP/USDT` terbuka 29 Des 2026 11:06 WIB dan
      sudah terlihat di halaman Demo Trading Bybit. Bot sempat dihentikan 29 Des 2026 22:43 WIB dan dinyalakan lagi
      30 Des 2026 08:55 WIB. **Pembaruan 30 Des 2026 malam:** hitungan 4 minggu demo dilupakan pemilik; restart
      diperbolehkan; `bot kill` saat berjalan dan saat bot mati sudah lulus di demo; database trade demo di-reset
      pukul 21:37 WIB (cadangan di `backups/reset-trades-20261230-213736/`). Lihat `docs/DEMO_LOG.md` dan `docs/LANJUTKAN.md`.)
- [x] Demo boleh sampai 3 posisi terbuka (`max_open_positions = 3`, 30 Des 2026) untuk mempercepat uji alur
      order. Live tetap 1 (ditolak di `bot_core.config`).
- [x] Order orphan: `cancel_open_orders_on_exit` dinyalakan, dan strategi mencocokkan order di bursa dengan database
      tiap 5 menit (24 jam terakhir). Order yang tidak dikenal hanya diperingatkan (log, Telegram, dashboard Sistem);
      tidak dibatalkan atau dijual otomatis.
- [ ] Order lewat WebSocket: **tidak dikerjakan.** Freqtrade 2026.11 mengirim order lewat REST; WebSocket hanya untuk
      lilin dan orderbook. Menambalnya sendiri berisiko order ganda saat koneksi putus, sementara strategi 1 jam
      tidak butuh selisih puluhan milidetik.
- [x] FreqUI dicoba lalu **dihapus**: `bot-web` dipilih sebagai satu-satunya dashboard (laba/rugi sudah setelah
      pajak; API Freqtrade bisa menjual paksa). Lihat riwayat di `docs/DEMO_LOG.md`.
- [x] `bot-web`: login, 5 halaman hash routing (`Ringkasan`, `Trade`, `Pasar`, `Sinyal`, `Sistem`), tema bawaan
      OLED gelap dan tombol terang, pembaruan langsung SSE `/api/events` (fallback polling 10 detik), grafik
      harga dan posisi (TradingView Lightweight Charts) dengan lilin berjalan live (`chart.<mode>.json`,
      throttle 5 detik), laba/rugi setelah pajak, tombol kill switch dengan konfirmasi. Tetap hanya di
      127.0.0.1; dari ponsel lewat Tailscale. Teruji E2E dengan Playwright.
- [ ] Telegram: isi token dan chat ID di `.env`. (Dilewati dulu atas permintaan pemilik, 30 Des 2026; wajib sebelum Fase 4.)
- [x] Dashboard: tetap HTML/JS biasa tanpa build (riset dengan plugin `ui-ux-pro-max`, 30 Des 2026). Selesai 30 Des 2026
      (commit f89836a): `app.js` jadi ES module di `static/js/`, kartu posisi dalam grid untuk 3 posisi, dan tombol
      zoom/Reset grafik bisa dipakai lewat keyboard; diuji E2E di 375, 768, dan 1280 px. Preact + htm (di-vendor, tanpa build) hanya jika satu panel
      terus bermasalah. Svelte, React, htmx/Alpine tidak dipilih: butuh build/Node atau bentrok dengan CSP ketat.
- [x] Pair dinamis (`pair_mode = "trending"`, demo saja): VolumePairList, AgeFilter, SpreadFilter, dan
      PercentChangePairList dengan blacklist stablecoin, token berleverage, dan saham bertoken. Dashboard
      menampilkan progres trade per pasar.
- [x] Strategi permisif yang sering trading: `TrendSpot` (1 jam). Diperkirakan rugi setelah biaya dan pajak.
- [x] Layanan systemd atau Docker Compose dengan restart otomatis, dan peringatan jika `updated_at` di
      `data/state.<mode>.json` lebih tua dari 2 menit saat ada posisi terbuka.
- [x] Cadangan harian folder `data/` (`bot watch`; lihat `docs/OPERASI.md`).
- Syarat lulus: bot jalan 4 minggu di demo tanpa campur tangan; tidak ada order ganda; semua stop jalan; pulih
  sendiri setelah restart dan putus koneksi; hasil tidak jauh dari backtest periode yang sama.

## Fase 3 — Lab riset ML dan AI agent (bisa paralel dengan Fase 2)

**Arah baru (ditinjau 30 Des 2026).** Data sampai 28 Des 2026 sudah terpakai, jadi bukti hanya bisa datang dari
data baru. Butir yang belum dicentang di bawah diganti atau didahului oleh rencana ini:

- [x] **Uji maju yang dicatat lebih dulu.** Kerangka selesai 30 Des 2026: `research/prereg/fase3-uji-maju.json` (SHA-256 `bb0516af...`, jangan diubah), `research/forward_test.py`, dan Daftar hipotesis di `docs/RISET.md`. Penilaian paling cepat 1 Apr 2027; menunggu data. Tulis hipotesis, parameter, dan tanggal penilaian di `docs/RISET.md`
      sebelum datanya ada. Kandidat: EMA 20/100 (4 jam), breakout harian 20/10, dan `BreakoutSpot` (4 jam, 100/50).
      Penilaian sekali, misalnya setelah 3 bulan data baru, dengan `fetch_klines.py` + `bot_core.backtest` secara
      offline (tanpa proses Freqtrade tambahan, aman untuk RAM VPS). Biaya 0,1% per order dan pajak jual 1% tetap
      dihitung.
- [x] **Perbaiki batas data agen sebelum dipakai lagi.** Selesai 30 Des 2026: batas sekarang 23 Nov 2025 00:00 UTC
      (`split_by_date`, `HOLDOUT_START`), bukan jumlah baris. Agen hanya dipakai untuk mengusulkan hipotesis yang dicatat
      sebelum data baru masuk, bukan menguji di data lama (`docs/TINJAUAN_BOT_AGENT.md`).
- [x] **Fokus jarang trading.** Selesai 30 Des 2026: biaya bolak-balik 1,2% (biaya + pajak 1%) dan impas 1,213% dihitung
      oleh `bot_core.costs` (`round_trip_cost`, `break_even_return`), ditampilkan `bot compare`, dan dibandingkan per
      strategi di bagian "Biaya bolak-balik dan pajak" di `docs/RISET.md`. Semua kandidat uji maju memakai 4 jam atau
      harian. Semula butir ini meminta tarif pajak dipastikan ke konsultan; keputusan pemilik 30 Des 2026 menggantikannya:
      perencanaan 1%, 0,21% hanya sensitivitas, tanpa menunggu konsultan, tarif sebenarnya tanggung jawab pemilik.
- Skor bayangan LightGBM tetap opsional dengan prioritas rendah. Perbandingan FreqAI **dicoret**: butuh RAM besar
      dan belum ada keunggulan yang perlu dilatih ulang otomatis.

Butir lama:

- [x] `add_features` dipindah ke `bot_core.features` supaya strategi live dan lab memakai fungsi yang sama.
- [x] `research/train_example.py` diperluas: Optuna dengan batas 50 percobaan, catatan semua percobaan di SQLite,
      20% data terakhir tetap terkunci sampai pilihan akhir.
- [x] Strategi yang memuat model LightGBM dari `models/` dan menolak jalan jika daftar fiturnya berbeda (`LgbmSpot`;
      ditolak di mode live).
- [x] Jurnal sinyal (langkah pertama): setiap upaya entry dicatat ke `data/signals.<mode>.jsonl` beserta fitur
      dan alasan diterima atau ditolak. Hanya mengamati; tidak mengubah stake atau keputusan.
- [x] `bot-agent` memakai login Claude Pro (penyedia `claude-agent`) sebagai default; kunci API Anthropic hanya
      lewat `--provider anthropic`. Tes offline lulus; uji nyata dengan login 30 Des 2026 menghasilkan laporan, kode
      keluar tidak tercatat (`docs/RISET.md`).
- [ ] Tinjauan `bot-agent` pada 80% data tertua tanpa kunci Bybit (langkah berikutnya).
- [ ] Skor LightGBM mode bayangan di tiap keputusan, tanpa pernah memblokir. Kode dan kolom `shadow_p_up` sudah ada.
      Model `models/lgbm.txt` (BTCUSDT 1h, `shadow_only`, parameter bawaan tanpa Optuna) dilatih 30 Des 2026 dari 7709
      baris sebelum 23 Nov 2025, yaitu data yang sudah terpakai riset, jadi bukan bukti apa pun: AUC walk-forward
      0,45 sampai 0,65 dan tidak ada fold yang untung setelah biaya. Bukti yang sah hanya log bayangan ke depan.
      Skor hanya terisi untuk BTC/USDT 1h; TrendSpot demo memakai pair dinamis, jadi sebagian besar entry tetap
      `null`. `LgbmSpot` menolak model ini. Bot sudah direstart dengan model ini (30 Des 2026 19:21 WIB). Laporan: `uv run python research/shadow_report.py --mode demo`
      (baca saja; menunggu entry BTC/USDT 1h dan minimal 30 trade tertutup).
- ~~Bandingkan dengan FreqAI (`freqtrade[freqai]`) jika butuh latih ulang otomatis.~~ **Dicoret 30 Des 2026**
      (butuh RAM besar; lihat "Arah baru" di atas).
- [x] Agen boleh mengusulkan keluarga strategi lain lewat alat backtest baru; tetap tanpa kunci Bybit, tanpa
      menulis file strategi, dan tanpa melihat data uji akhir.
- Syarat lulus: setiap strategi temuan kembali ke Fase 1 dan 2 (backtest + 4 minggu demo) sebelum boleh live.

## Fase 4 — Live kecil (keputusan pemilik)

Prasyarat tambahan (30 Des 2026). Kejadian 29 Des menunjukkan stop spot hanya berjalan selama bot hidup
(Freqtrade tidak mendukung `stoploss_on_exchange` untuk spot Bybit):

- [ ] Hanya strategi yang lulus uji maju Fase 3 dan 4 minggu demo. `TrendSpot` dan `RandomSpot` tetap ditolak di live.
- [ ] RAM VPS minimal 4 GB (boot 29 Des berakhir `crash`, dugaan kehabisan memori di 1,9 GB).
- [ ] Telegram wajib diisi; peringatan detak jantung dan order orphan tidak boleh hanya masuk log.
- [ ] Prosedur tertulis untuk menutup posisi manual di Bybit saat bot mati. Order TP/SL buatan sendiri di bursa tidak
      dipakai: bisa bentrok dengan Freqtrade (saldo terkunci atau jual ganda).
- [ ] Skrip ekspor penjualan bulanan dari `trades.live.sqlite` untuk setoran PPh (laba/rugi Telegram belum dipotong
      pajak).
- [ ] `max_open_positions = 1` (ditegakkan kode), satu host, kunci live terikat IP tanpa izin penarikan.

Butir lama:

- [ ] Pemilik sendiri membuat kunci live, mengisi `.env`, menyalakan `LIVE_TRADING_ENABLED=true`, dan
      mengubah `mode = "live"`. Ketiganya wajib; bot menolak jika satu kurang.
- [ ] Pemilik mencatat penjualan untuk pajak (1% PPh final di platform luar negeri disetor sendiri).
- [ ] Modal yang siap hilang seluruhnya; ukuran order mendekati minimum bursa; 4–8 minggu.
- Syarat lulus: perilaku sama dengan demo; selisih hasil dengan backtest bisa dijelaskan.

## Usulan dari audit fitur Freqtrade 2026.11 (30 Des 2026)

Keputusan pemilik 30 Des 2026 (direkomendasikan rig, disetujui): protections dengan nilai di bawah; log uji maju hanya berisi hasil final; prosedur manual saat bot mati tanpa Telegram; halaman Sistem dikelompokkan; identitas visual OLED dipertahankan dengan hierarki yang diperkuat. Restart: penanda berhenti (`BotState.stopped`) menggantikan jeda 60 detik setelah berhenti normal (commit 25ef0f9). Status per butir di bawah.

Sumber: `docs/FREQTRADE_FITUR.md` (72 fitur: 34 SUDAH, 7 SENGAJA TIDAK, 2 BELUM PERLU, 29 BELUM TIDAK PERLU, angka setelah protections dipasang). Tidak ada
yang mengubah `config/bot.example.toml` atau validasi `bot_core.config` tanpa keputusan pemilik.

- [x] **Prosedur tutup posisi manual saat bot mati** di `docs/OPERASI.md` ("Bot mati saat masih memegang posisi"). Keputusan: cukup, tanpa jadwal tambahan. Langkah `bot kill` saat bot berjalan diuji di VPS 30 Des 2026: tiga posisi demo ditutup `kill_switch` dalam sekitar 10 detik. Saat bot mati: **teruji di demo sungguhan 30 Des 2026 22:00 WIB** (`docs/DEMO_LOG.md`): bot dihentikan dengan tiga posisi terbuka, `bot kill`, bot dinyalakan, ketiganya ditutup `kill_switch` sekitar 12 detik setelah start. Tes e2e dengan bursa tiruan juga ada (`docs/FASE1.md`).
- [ ] **Peringatan "posisi terbuka, bot mati"** di `bot_engine/watch.py`: bandingkan harga publik dengan stop tersimpan dan kirim Telegram. Hanya membaca, tidak menjual. Butuh Telegram terisi; ditunda. Alarm di dashboard (Ringkasan) sudah ada.
- [x] **Protection `StoplossGuard`** (kunci entry setelah beberapa stop dalam lookback). Hanya menahan entry. Dipasang: 2 stop dalam 24 candle mengunci entry 12 candle (`src/bot_engine/protections.py`).
- [x] **Protection `MaxDrawdown`** sebagai lapisan kedua di bawah `max_total_drawdown`. Harus lebih ketat dari batas yang ada, tidak boleh melonggarkan. Dipasang: drawdown 5% dalam 72 candle mengunci entry 24 candle.
- [x] **Protection `CooldownPeriod`** setelah keluar posisi. Dipasang: jeda 1 candle per pair.
- [x] **Protections tidak bisa dimatikan diam-diam** (setelah 3 sampai 5 selesai). Mekanisme: nilai `PROTECTIONS` dikunci oleh `test_protections_values_are_pinned` (`tests/test_engine.py`), dan `assert_protections_pinned` di `bot_start` (`src/bot_engine/protections.py`) menolak start jika nilainya berubah. Penyimpangan dari rumusan awal: `assert_run_allowed` tidak menerima objek strategi, dan ftconfig tidak memuat protections (protections hanya ada di strategi), jadi pengecekan tidak ditaruh di sana.
- [x] **`lookahead-analysis` dan `recursive-analysis`** sekali jalan untuk `EmaCrossSpot` dan `BreakoutSpot`, hasil dicatat di `docs/FASE1.md`. Tanpa perubahan kode trading; jalankan saat bot tidak sibuk. Dijalankan 30 Des 2026 (lihat `docs/FASE1.md`, bagian koreksi): semula `EmaCrossSpot` terdeteksi bias 3 sinyal exit pada 118 trade (jalur kill switch) dan `BreakoutSpot` hanya 10 trade. Setelah perbaikan backtest tanpa kill switch rugi-total (30 Des 2026 malam, `e450f6b`), keduanya diulang dan **tanpa bias** (`EmaCrossSpot` 122 sinyal, `BreakoutSpot` 46 sinyal). Recursive: tidak ada varians dan tidak ada bias pada indikator untuk kedua strategi.
- [x] **Kaji `stoploss_on_exchange` untuk spot Bybit** setiap Freqtrade naik versi (cek `bybit.py` `_ft_has`). Ditinjau 30 Des 2026 untuk Freqtrade 2026.11: **tidak didukung** untuk spot. Nilai `true` hanya ada di `_ft_has_futures` (`freqtrade/exchange/bybit.py:44-48`), default `False` di `exchange.py:134`, dan `exchange.py:895-898` menolak konfigurasi yang memintanya (`ConfigurationError`). Proyek mematikannya (`ftconfig.py:54`) dan memakai stop buatan sendiri. Ulangi tinjauan setiap naik versi; jika didukung, nyalakan hanya setelah uji demo dan keputusan pemilik.

Catatan: protections hanya menahan entry baru. Tidak satu pun usulan ini bisa menjual posisi terbuka saat bot mati; itu hanya bisa lewat sisi bursa atau tindakan manual.

## Fase 5 — Naik bertahap

- [ ] Modal dinaikkan sedikit demi sedikit setelah tiap tahap stabil; kill switch tetap aktif; tinjau log mingguan.

Gerbang terukur yang diusulkan (30 Des 2026; angka final ditentukan pemilik):

- [ ] Naik tahap hanya setelah minimal 30 trade live **dan** minimal 4 minggu di tahap itu.
- [ ] Selisih hasil dengan backtest periode yang sama bisa dijelaskan (biaya, slippage, pair yang berbeda).
- [ ] Drawdown tahap itu jauh di bawah ambang kill switch.
- [ ] Naik paling banyak 2 kali lipat per tahap. Jika drawdown tahap itu melewati separuh `max_total_drawdown`,
      modal turun satu tahap.
- [ ] Tinjauan mingguan dari jurnal sinyal dan catatan trade, dicatat di log terpisah.
