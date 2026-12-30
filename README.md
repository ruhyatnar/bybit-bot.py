# Bot trading Bybit (Python) — paket awal untuk Claude Code

Bot spot untuk Bybit global di atas Freqtrade, dengan pengaman risiko sendiri, dashboard web, dan lab
riset machine learning + AI agent. Mode bawaan **demo**; live ditolak kecuali Anda sendiri menyalakannya.
Ini bukan nasihat keuangan, dan tidak ada strategi yang dijamin untung. Status 30 Des 2026: bot berjalan di demo
(`tencent-vps`), dan belum ada strategi yang terbukti layak untuk uang sungguhan (`docs/RISET.md`).
Untuk melanjutkan pekerjaan di komputer lain, lihat `docs/LANJUTKAN.md`.

## Mulai dalam 5 langkah

1. Pasang Git, uv, Python 3.13, dan Claude Code menurut `docs/DEPENDENCIES.md`, lalu jalankan
   `scripts/check-deps.sh` (Windows PowerShell: `scripts/check-deps.ps1`).
2. Ekstrak folder ini, buka terminal di dalamnya, lalu jalankan `git init && git add . && git commit -m "kerangka awal"`.
3. Pasang pustaka dan cek kerangka: `uv sync`, lalu `uv run pytest`.
4. Salin konfigurasi: `cp config/bot.example.toml config/bot.toml` dan `cp .env.example .env`.
   Isi kunci **demo** di `.env` sendiri; jangan tempel ke chat. Cek dengan `uv run bot check`.
5. Jalankan `claude` di folder ini dan tempel prompt "Mulai" dari `docs/PROMPTS.md`.

Belum punya akun Bybit? Ubah `mode = "dryrun"` di `config/bot.toml`. Bot lalu mensimulasikan order di
komputer sendiri dengan harga nyata, tanpa akun dan tanpa kunci.

## Perintah

| Perintah | Gunanya |
| --- | --- |
| `uv run bot setup` | Isi kata sandi dashboard dan kunci demo di terminal, tanpa ditampilkan |
| `uv run bot check` | Cek konfigurasi dan kunci tanpa menampilkan nilainya |
| `uv run bot download` | Unduh lilin historis 2 tahun |
| `uv run bot backtest` | Backtest dengan biaya dan pajak penjualan |
| `uv run bot compare` | Bandingkan strategi di `bot.toml` dengan beli lalu simpan, pada dua tarif pajak |
| `uv run bot run` | Jalankan bot (demo, dryrun, atau live) |
| `uv run bot status` | Berjalan atau tidak, laba/rugi, kill switch |
| `uv run bot kill` | Tutup posisi dan berhenti membuka posisi baru |
| `uv run bot resume` | Matikan kill switch, setelah bot dihentikan (hanya pemilik) |
| `uv run bot watch` | Peringatan jika bot mati saat ada posisi, dan cadangan harian |
| `uv run bot backup` | Cadangkan catatan trade dan keadaan bot sekarang |
| `uv run bot-web` | Dashboard sendiri di http://127.0.0.1:8080 (isi `WEB_PASSWORD` di `.env` dulu) |
| `uv run python research/fetch_klines.py` | Unduh lilin ke CSV untuk riset |
| `uv run python research/train_example.py --csv data/BTCUSDT_1h.csv` | Latih model; maksimal 50 percobaan per studi |
| `uv run python research/compare_rules.py` | Uji 12 aturan tren di lilin 4 jam dan harian |
| `uv run python research/forward_test.py --prereg research/prereg/fase3-uji-maju.json --csv data/BTCUSDT_4h.csv data/BTCUSDT_1d.csv` | Evaluasi uji maju Fase 3 (baca saja sebelum 1 Apr 2027) |
| `uv run python research/shadow_report.py --mode demo` | Laporan baca saja skor bayangan LightGBM terhadap trade tertutup |
| `uv run bot-agent data/BTCUSDT_1h.csv` | Agen riset (default: login Claude Pro lewat `claude-agent`; API berbayar hanya lewat `--provider anthropic`) |

Catatan: pemakaian langganan Claude Pro pada `bot-agent` hanya untuk pemakaian pribadi dan manual; jangan dijadwalkan sebagai layanan 24 jam atau dibagikan ke orang lain.

## Isi

| Path | Isi |
| --- | --- |
| `CLAUDE.md` | Aturan proyek yang dibaca Claude Code otomatis |
| `docs/` | Arsitektur, serah-terima (`LANJUTKAN.md`), desain dashboard, rencana fase, catatan riset, operasi, deploy, prompt, dependensi |
| `src/bot_core` | Konfigurasi, RiskGuard, biaya dan pajak, sinyal contoh, backtest sederhana |
| `src/bot_engine` | Perintah `bot` dan penghubung ke Freqtrade (termasuk lilin berjalan live tiap 5 detik) |
| `src/bot_web` | Dashboard FastAPI 5 halaman (Ringkasan, Trade, Pasar, Sinyal, Sistem): tema gelap/terang, SSE, grafik lilin live, kill switch |
| `deploy/` | Layanan systemd; caranya di `docs/OPERASI.md` |
| `src/bot_agent` | Agen riset Pydantic AI (`claude-agent` bawaan, `anthropic` lewat kunci API), hanya bisa backtest |
| `user_data/strategies` | `EmaCrossSpot` (contoh), `BreakoutSpot` (4h), `TrendSpot` (1h, demo), `RandomSpot` (uji alur order demo), dan `LgbmSpot`; keempat strategi terakhir ditolak di live. Pilih lewat `strategy_name` |
| `research/` | Unduh lilin ke CSV, fitur, walk-forward LightGBM |
| `tests/` | Tes, termasuk Freqtrade asli melawan server Bybit tiruan |

## Status hukum

Bybit global tidak diawasi OJK. Lampiran siaran pers Satgas PASTI (OJK, 22 Jun 2026) mencantumkan
Bybit Fintech Limited di nomor 4 daftar pedagang aset keuangan digital ilegal yang kegiatannya dihentikan.
Apakah akun dari Indonesia lolos KYC di Bybit global belum terverifikasi.

## Pajak

Penjualan aset kripto lewat platform luar negeri kena PPh final 1% dari nilai transaksi (PMK 50/2025;
0,21% di platform berizin Indonesia). Bybit global tidak memotongnya, jadi pajak disetor sendiri.
Tarif ada di `sell_tax_rate` di `config/bot.toml` dan ikut dihitung di ukuran posisi, batas rugi, dan
backtest. Ini bukan nasihat pajak.

## Lisensi pustaka

Freqtrade berlisensi GPL-3.0. Pemakaian pribadi tidak masalah; jika bot ini dibagikan ke orang lain,
kode yang digabung dengannya ikut syarat GPL.
