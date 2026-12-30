# Bot trading Bybit (Python)

Bot spot otomatis untuk Bybit global (API V5) di atas Freqtrade, dengan pengaman risiko sendiri,
dashboard web, dan lab riset strategi (machine learning dan AI agent). Pemilik proyek menulis dalam
bahasa Indonesia; jawab dan tulis komentar kode dalam bahasa Indonesia.

## Aturan yang tidak boleh dilanggar

1. **Live trading mati secara bawaan.** Jangan pernah mengubah `mode` ke `"live"`, mengisi
   `LIVE_TRADING_ENABLED=true`, atau menjalankan bot dengan uang sungguhan. Keputusan live milik pemilik.
2. **Jangan membaca, menulis, atau mencetak rahasia.** Kunci API hanya ada di `.env` (tidak di-commit).
   Jangan menyalin kunci ke kode, log, tes, atau pesan. Pakai `uv run bot check` untuk melihat kunci mana
   yang kosong.
3. **Setiap entry lewat `TradingGuard` / `RiskGuard`.** Jangan melemahkan batas risiko di
   `config/bot.example.toml` atau validasi di `bot_core.config` tanpa diminta pemilik.
4. **Callback strategi harus gagal tertutup.** Freqtrade menelan error di callback dan melanjutkan order
   dengan ukuran bawaan. Karena itu `custom_stake_amount` harus mengembalikan 0 jika ada error, dan
   `confirm_trade_entry` harus menolak jika pengaman belum siap. Tesnya: `test_error_in_risk_code_means_no_order`.
5. **Spot saja.** Tidak ada futures, leverage, margin, entry paksa, tambah posisi, atau penarikan dana.
6. **Agen riset (`bot_agent`) tidak boleh punya akses ke kunci Bybit** dan tidak boleh melihat data uji
   akhir (data sejak 23 Nov 2025 00:00 UTC, konstanta `HOLDOUT_START` di `bot_agent.agent`).
7. **`uv run bot resume` hanya untuk pemilik.** Jangan mematikan kill switch atau menghapus file di `data/`.
8. **Pajak penjualan wajib dihitung.** `sell_tax_rate` (1% untuk Bybit global, PPh final PMK 50/2025)
   ikut di ukuran posisi, batas rugi, backtest, dan lab riset. Jangan dihapus atau di-nol-kan.
9. Tidak ada strategi yang dijamin untung. Jangan menulis klaim imbal hasil di dokumen atau UI.
10. **Tes harus lolos sebelum selesai:** `uv run ruff format --check .`, `uv run ruff check .`,
    `uv run mypy`, `uv run pytest`.

## Struktur

- `src/bot_core` — tanpa jaringan dan tanpa Freqtrade: `config` (`max_open_positions` 1 sampai 3; lebih dari 1
  hanya demo/dryrun), `risk`, `costs`, `signals`, `backtest`, `orphans`,
  `features` dan `model` (fitur dan model LightGBM), `journal` (baca catatan trade SQLite), `state` (keadaan yang selamat dari restart), `env` (.env dan pemilihan mode).
- `src/bot_engine` — `cli` (perintah `bot`), `ftconfig` (konfigurasi Freqtrade tanpa rahasia), `guard`
  (`TradingGuard`), `strategy` (`GuardedSpotStrategy`: semua callback risiko, jurnal sinyal/whitelist,
  lilin berjalan live di `chart.<mode>.json` dengan throttle 5 detik, dan pemeriksa order orphan tiap 5 menit ke
  `orphans.<mode>.json` yang hanya memperingatkan), `ft` (menjalankan Freqtrade),
  `watch` (peringatan detak jantung dan cadangan).
- `user_data/strategies/` — hanya sinyal masuk dan keluar, dipilih lewat `strategy_name`. `EmaCrossSpot` memakai
  `bot_core.signals` yang sama dengan backtest sederhana. `BreakoutSpot` (penembusan 100/50, hanya 4h),
  `TrendSpot` (1h, demo), `RandomSpot` (uji alur order demo), dan `LgbmSpot` (memuat `models/lgbm.txt`)
  semuanya ditolak di live. Lihat `docs/FASE1.md` dan `docs/DEMO_LOG.md`.
- `src/bot_web` — FastAPI 5 halaman dengan hash routing (`#/`, `#/trade`, `#/pasar`, `#/sinyal`, `#/sistem`),
  login, hanya di 127.0.0.1, tema OLED gelap bawaan + terang, SSE `/api/events` (fallback polling 10 detik),
  endpoint `/api/pairs`, `/api/signals`, dan `/api/system` (tanpa `.env` dan melewati symlink pada
  `last_backup`). Hanya membaca `data/`; satu-satunya yang ditulis adalah file kill switch. Semua warna di
  `static/css/*.css` wajib berupa variabel CSS (`test_colours_are_only_css_variables`). Baca `docs/DESIGN.md` sebelum
  mengubah tampilannya.
- `deploy/` — layanan systemd; caranya di `docs/OPERASI.md`. Dashboard lewat Cloudflare: `docs/DEPLOY.md`.
- `src/bot_agent` — agen Pydantic AI dengan dua alat backtest (EMA cross, breakout), satu jatah percobaan bersama, dan dua penyedia: `claude-agent` bawaan (login Claude Pro lewat `claude auth login`) dan `anthropic` (kunci API).
- `research/` — `fetch_klines.py`, `train_example.py`, `compare_rules.py`, `forward_test.py`, `shadow_report.py`,
  `pairs_from_journal.py`, `prereg/` (`fase3-uji-maju.json`, beku), dan `lookahead_diag/`. Baca `docs/RISET.md` sebelum
  riset baru: data sampai 28 Des 2026 sudah terpakai untuk uji akhir.
- `tests/fake_bybit.py` — server Bybit tiruan; dipakai Freqtrade + CCXT asli di `test_freqtrade_e2e.py`.

## Cara kerja mode

- `config/bot.toml` menentukan mode. `bot run` membuat `data/freqtrade.<mode>.json` (tanpa rahasia) dan
  meneruskan hanya kunci untuk mode itu lewat lingkungan proses.
- `.env` dimuat otomatis dan tidak menimpa variabel yang sudah ada di lingkungan.
- Live butuh `mode = "live"` DAN `LIVE_TRADING_ENABLED=true`, plus kunci live yang terisi. Strategi memeriksa
  ulang, jadi `freqtrade trade` yang dijalankan langsung juga ditolak.
- Pajak: di backtest dan dryrun sudah masuk ke opsi `fee` Freqtrade (`costs.freqtrade_fee`). Di demo dan
  live bursa tidak memotongnya, jadi `pnl_after_tax` yang mengurangkan. `bot-web` adalah satu-satunya
  dashboard dan laba/ruginya sudah dipotong pajak; angka yang sama ada di `bot status`. Laba/rugi Telegram
  pada mode demo dan live **belum** dipotong pajak.

## Catatan versi (diperiksa 28 Des 2026)

- Freqtrade 2026.11 dikunci di `pyproject.toml`; rilis baru keluar kira-kira tiap bulan. Naikkan versi dengan
  sengaja, baca catatan rilisnya, lalu jalankan semua tes.
- Python 3.13 (3.12 sampai 3.14 boleh). Semua versi persis ada di `uv.lock`.
- Pydantic AI 2.84, model bawaan `claude-sonnet-5-5`; ganti dengan `--model`.

## Cara bekerja

- Kerjakan satu fase di `docs/BUILD_PLAN.md` dalam satu waktu, dan centang syarat lulusnya.
- Sebelum menulis kode untuk library, cek dokumentasi versi yang terkunci, bukan ingatan.
- Perubahan kecil dan teruji lebih baik daripada perubahan besar sekaligus.
