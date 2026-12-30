# Rencana pembangunan bertahap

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
- [x] Strategi sendiri: rumus sinyal di `bot_core/signals.py`, dipakai strategi Freqtrade dan backtest sederhana.
      (`BreakoutSpot`, penembusan 100/50 lilin 4 jam. Aturan ini **gugur di uji akhir** (`docs/RISET.md`):
      dipasang untuk melengkapi jalur Fase 1, bukan strategi yang layak dipakai.)
- [x] Tes sinyal: tidak melihat masa depan, dan stop selalu di bawah harga beli.
- [x] Alat cek kebocoran data Freqtrade bersih (jalankan `bot backtest` dulu, supaya file konfigurasinya ada):
      `uv run freqtrade lookahead-analysis --config data/freqtrade.dryrun.json --strategy EmaCrossSpot` dan perintah
      yang sama dengan `recursive-analysis`. Tambahkan `--timerange`; lookahead butuh minimal 10 trade di
      rentang itu. (`EmaCrossSpot` dan `BreakoutSpot` bersih pada data sungguhan; `LgbmSpot` baru pada data tiruan.)
- [x] Bandingkan dengan beli lalu simpan, dan dengan `sell_tax_rate` 1% serta 0,21%: `uv run bot compare`
      (CSV dari `research/fetch_klines.py`).
- Syarat lulus: semua tes hijau; backtest 2 tahun menghasilkan laporan (hasil, drawdown, jumlah trade,
  persentase menang) setelah biaya dan pajak. **Tercapai 28 Des 2026.**

## Fase 2 — Demo, dashboard, dan pemantauan

- [ ] `uv run bot run` di mode demo; periksa order pertama di halaman Demo Trading Bybit. (Berjalan di
      `tencent-vps`, host demo utama; order entry demo pertama `PUMP/USDT` terbuka 29 Des 2026 11:06 WIB dan
      sudah terlihat di halaman Demo Trading Bybit. **Bot dihentikan dan di-disable 29 Des 2026 22:43 WIB dengan
      `VVV/USDT` terbuka; hitungan 4 minggu terputus.** Lihat `docs/DEMO_LOG.md`.)
- [x] FreqUI dicoba lalu **dihapus**: `bot-web` dipilih sebagai satu-satunya dashboard (laba/rugi sudah setelah
      pajak; API Freqtrade bisa menjual paksa). Lihat riwayat di `docs/DEMO_LOG.md`.
- [x] `bot-web`: login, 5 halaman hash routing (`Ringkasan`, `Trade`, `Pasar`, `Sinyal`, `Sistem`), tema bawaan
      OLED gelap dan tombol terang, pembaruan langsung SSE `/api/events` (fallback polling 10 detik), grafik
      harga dan posisi (TradingView Lightweight Charts) dengan lilin berjalan live (`chart.<mode>.json`,
      throttle 5 detik), laba/rugi setelah pajak, tombol kill switch dengan konfirmasi. Tetap hanya di
      127.0.0.1; dari ponsel lewat Tailscale. Teruji E2E dengan Playwright.
- [ ] Telegram: isi token dan chat ID di `.env`. (Dilewati atas permintaan pemilik.)
- [x] Pair dinamis (`pair_mode = "trending"`, demo saja): VolumePairList, AgeFilter, SpreadFilter, dan
      PercentChangePairList dengan blacklist stablecoin, token berleverage, dan saham bertoken. Tetap satu posisi
      terbuka; dashboard menampilkan progres trade per pasar.
- [x] Strategi permisif yang sering trading: `TrendSpot` (1 jam). Diperkirakan rugi setelah biaya dan pajak.
- [x] Layanan systemd atau Docker Compose dengan restart otomatis, dan peringatan jika `updated_at` di
      `data/state.<mode>.json` lebih tua dari 2 menit saat ada posisi terbuka.
- [x] Cadangan harian folder `data/` (`bot watch`; lihat `docs/OPERASI.md`).
- Syarat lulus: bot jalan 4 minggu di demo tanpa campur tangan; tidak ada order ganda; semua stop jalan; pulih
  sendiri setelah restart dan putus koneksi; hasil tidak jauh dari backtest periode yang sama.

## Fase 3 — Lab riset ML dan AI agent (bisa paralel dengan Fase 2)

- [x] `add_features` dipindah ke `bot_core.features` supaya strategi live dan lab memakai fungsi yang sama.
- [x] `research/train_example.py` diperluas: Optuna dengan batas 50 percobaan, catatan semua percobaan di SQLite,
      20% data terakhir tetap terkunci sampai pilihan akhir.
- [x] Strategi yang memuat model LightGBM dari `models/` dan menolak jalan jika daftar fiturnya berbeda (`LgbmSpot`;
      ditolak di mode live).
- [x] Jurnal sinyal (langkah pertama): setiap upaya entry dicatat ke `data/signals.<mode>.jsonl` beserta fitur
      dan alasan diterima atau ditolak. Hanya mengamati; tidak mengubah stake atau keputusan.
- [x] `bot-agent` memakai login Claude Pro (penyedia `claude-agent`) sebagai default; kunci API Anthropic hanya
      lewat `--provider anthropic`. Tes offline lulus; panggilan nyata dengan login belum diuji (`docs/RISET.md`).
- [ ] Tinjauan `bot-agent` pada 80% data tertua tanpa kunci Bybit (langkah berikutnya).
- [ ] Skor LightGBM mode bayangan di tiap keputusan, tanpa pernah memblokir (kolom `shadow_p_up` sudah ada
      dan tetap `null` selama `models/lgbm.txt` belum ada; Fase 3 ditunda sementara).
- [ ] Bandingkan dengan FreqAI (`freqtrade[freqai]`) jika butuh latih ulang otomatis.
- [x] Agen boleh mengusulkan keluarga strategi lain lewat alat backtest baru; tetap tanpa kunci Bybit, tanpa
      menulis file strategi, dan tanpa melihat data uji akhir.
- Syarat lulus: setiap strategi temuan kembali ke Fase 1 dan 2 (backtest + 4 minggu demo) sebelum boleh live.

## Fase 4 — Live kecil (keputusan pemilik)

- [ ] Pemilik sendiri membuat kunci live, mengisi `.env`, menyalakan `LIVE_TRADING_ENABLED=true`, dan
      mengubah `mode = "live"`. Ketiganya wajib; bot menolak jika satu kurang.
- [ ] Pemilik mencatat penjualan untuk pajak (1% PPh final di platform luar negeri disetor sendiri).
- [ ] Modal yang siap hilang seluruhnya; ukuran order mendekati minimum bursa; 4–8 minggu.
- Syarat lulus: perilaku sama dengan demo; selisih hasil dengan backtest bisa dijelaskan.

## Fase 5 — Naik bertahap

- [ ] Modal dinaikkan sedikit demi sedikit setelah tiap tahap stabil; kill switch tetap aktif; tinjau log mingguan.
