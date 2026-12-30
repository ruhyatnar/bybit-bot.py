# Lanjutkan di sesi berikutnya

Diperbarui 30 Des 2026, 22:20 WIB. Commit kode bot yang berjalan: `e450f6b` (sesudahnya hanya backtest offline, laporan bayangan, tes, dan dokumen; commit sebelum serah-terima ini: `9fb303a`). Commit terakhir: lihat `git log -1`.
Baca dokumen ini dulu, lalu `docs/BUILD_PLAN.md` (checklist) dan `docs/FASE1.md` (koreksi lookahead).

## Keadaan sekarang

- Semua commit sudah di-push ke `origin/main` (izin penuh pemilik, 30 Des 2026 malam). Catatan: di riwayat ada dua commit berjudul `simulate tanpa kill switch rugi-total...` (`71609c1` dan `6adeb79`); `6adeb79` hanya mengubah satu baris di dokumen ini dan frasanya sudah dirapikan di `8fafd9a`.
- `bybit-bot` (demo), `bybit-bot-web` (port 8080, hanya 127.0.0.1), dan `bybit-bot-watch` aktif dan `enabled` di `tencent-vps` (`~/bybit-bot.py`).
- Dashboard dibuka dari laptop lewat terowongan: `ssh -N -L 8080:127.0.0.1:8080 tencent-vps`, lalu buka http://localhost:8080.
- **Kill switch MATI.** `data/KILL` tidak ada. `bot resume --yes` pertama dijalankan 30 Des 2026 sekitar 18:57 WIB (baseline -12,85 USDT), lalu bot direstart dengan kode `e450f6b` pukul 19:21 WIB. Setelah reset database (21:37 WIB), baseline sempat 0. Setelah uji `bot kill` saat bot mati (22:00 WIB) dan `bot resume --yes` (22:01 WIB), batas rugi total (`baseline_pnl`) dan `day_start_pnl` dihitung ulang dari **-2,52 USDT** (`state.demo.json`).
- **Database trade demo di-reset** atas perintah pemilik (30 Des 2026 21:37 WIB). `data/trades.demo.sqlite` dipindah ke `backups/reset-trades-20261230-213736/` (salinan terbaca utuh: 6 trade, 9 pairlock, plus berkas asli di `asli/`), lalu `pnl`, `baseline_pnl`, dan `day_start_pnl` di `state.demo.json` jadi 0. Kunci `MaxDrawdown` ikut lepas karena tersimpan di database itu; nilai protections sendiri tidak berubah dan tetap terkunci tes dan `assert_protections_pinned`. Jurnal sinyal dan pair tidak disentuh. `data/riset.sqlite` tidak di-reset (penjaga 50 percobaan dan uji akhir sekali).
- **Uji `bot kill` saat bot mati lulus di demo sungguhan** (30 Des 2026 22:00 WIB; `docs/DEMO_LOG.md`): tiga posisi (STRK, NEAR, ETH) ditutup market `kill_switch` sekitar 12 detik setelah start (total -2,52 USDT setelah pajak).
- **Keadaan demo pukul 22:20 WIB** (berubah mengikuti harga): strategi `TrendSpot` 1h, `pair_mode = "trending"` (8 pair aktif terakhir: `BTC`, `ETH`, `HYPE`, `LIT`, `NEAR`, `PUMP`, `SOL`, `XRP`). `max_open_positions = 3`.
  - **2 posisi terbuka**: `PUMP/USDT` (beli `0.003502`, jumlah `30185.3`, stop `0.003382`, dibuka 22:01:58 WIB) dan `SOL/USDT` (beli `60.45`, jumlah `2.3774`, stop `59.1`, dibuka 22:01:58 WIB).
  - **3 trade tertutup** (sejak reset): `ETH/USDT` (-1,5523), `NEAR/USDT` (-0,4921), `STRK/USDT` (-0,4778), semuanya `kill_switch`.
  - **Laba/rugi demo kumulatif sejak reset**: `-6,51 USDT` setelah biaya dan pajak penjualan (sudah memuat nilai wajar dua posisi terbuka). Sebelum reset: `-12,85 USDT`.
  - **Jurnal**: `data/signals.demo.jsonl` 13 baris (11 entry diterima, 2 ditolak karena kill switch aktif; 0 berskor bayangan, 0 cocok trade tertutup). `data/pairs.demo.jsonl` 26 baris.
- Hitungan 4 minggu demo **dilupakan** atas keputusan pemilik (30 Des 2026); pengembangan jalan terus dan restart diperbolehkan.
- Registrasi uji maju tidak boleh diubah. SHA-256 `research/prereg/fase3-uji-maju.json`:
  `bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3`.

## Keputusan pemilik (30 Des 2026) dan tindak lanjutnya

1. Trading demo dilanjutkan: selesai (lihat atas). `bot resume` tetap khusus pemilik; pakai `--yes` hanya atas perintah pemilik.
2. Hitungan 4 minggu demo dilupakan.
3. Backtest tanpa kill switch rugi-total: selesai untuk backtest Freqtrade dan untuk `bot_core.backtest.simulate` (izin penuh pemilik, 30 Des 2026 malam; `docs/FASE1.md`, "Perbaikan backtest"). `simulate` dipakai `bot compare`, `compare_rules.py`, dan `forward_test.py`; perubahan dilakukan sebelum `eval_start_utc` uji maju, hash prereg tidak berubah.
4. Skor LightGBM bayangan: model `models/lgbm.txt` (BTCUSDT 1h, `shadow_only`) sudah dilatih dan dimuat bot. Model dilatih dari data yang sudah terpakai, jadi hanya log ke depan yang sah. Skor hanya terisi untuk BTC/USDT 1h, dan baru muncul saat ada upaya entry. Laporan: `research/shadow_report.py` (baca saja).
5. Pajak: perencanaan 1%, 0,21% hanya sensitivitas, tanpa menunggu konsultan (`docs/RISET.md`, "Biaya bolak-balik dan pajak"). Impas 1,213% (pajak 1%) dan 0,411% (0,21%).
6. Data `user_data/data/bybit/`: dibiarkan, `--timerange` analisis berakhir 20251122 (rekomendasi rig, pemilik mengikuti). `bot backtest` dan `bot download` masih memakai 730 hari terakhir sampai sekarang; beri `--timerange` eksplisit untuk analisis.

## Status checklist

- **Fase 1**: selesai dengan catatan. Syarat "backtest 2 tahun" di `BUILD_PLAN.md` perlu dicek ulang, karena data Bybit di sini hanya 1 Jun sampai 22 Nov 2025 (sekitar 5,7 bulan).
- **Fase 2**: kill test saat bot berjalan **dan saat bot mati** sudah lulus (`docs/DEMO_LOG.md`, 30 Des 2026). Hitungan 4 minggu demo dilupakan atas keputusan pemilik. Belum ada: Telegram dan peringatan "posisi terbuka, bot mati" (ditunda pemilik). WebSocket dicoret.
- **Fase 3**: protections terkunci (`assert_protections_pinned` di `bot_start`, tes di `tests/test_engine.py`). "Fokus jarang trading" dicentang dan checklist dirapikan. Skor LightGBM bayangan: model ada, menunggu data jurnal (butir belum dicentang sampai ada log `shadow_p_up`). Tinjauan bot-agent digantikan arah baru.
- **Fase 4, Telegram, dan RAM VPS**: di luar cakupan sesi ini atas keputusan pemilik.

## Temuan teknis yang perlu diingat

- **Guard dan timeframe**: `TradingGuard.stake` memakai timeframe strategi (commit `269ac6a`). Sebelumnya memakai `bot.toml`, sehingga BreakoutSpot 4 jam ditolak sebagai "data basi". Setelah perbaikan, BreakoutSpot menghasilkan 10 trade di backtest.
- **Lookahead EmaCrossSpot**: sebelum perbaikan terdeteksi bias pada 3 sinyal exit dari 118 trade (jalur kill switch di exit, bergantung tanggal mulai run). **Setelah perbaikan 30 Des 2026 malam: tanpa bias, 122 sinyal.** Angka backtest baru: 122 trade, -11,75%, drawdown 18,99%, menang 15,6%.
- **BreakoutSpot**: setelah perbaikan backtest tanpa bias, 46 sinyal (sebelumnya 10 trade karena kill switch memotong run). Backtest 1 Jun sampai 22 Nov 2025: -0,45%, drawdown 4,29%, menang 30,4%. Bukan bukti keunggulan.
- **Recursive**: tidak ada varians dan tidak ada bias pada indikator untuk EmaCrossSpot maupun BreakoutSpot (rentang 1 Jun sampai 22 Nov 2025).
- **Data Bybit** hanya mulai 1 Jun 2025. Unduhan untuk 2024 menghasilkan 0 lilin.
- **Stop di spot** tidak didukung Freqtrade 2026.11 untuk Bybit spot (`freqtrade/exchange/bybit.py:44-48`, hanya futures). Stop berjalan selama bot hidup.
- **Kill switch saat bot berjalan**: teruji. Posisi ditutup `kill_switch` dalam sekitar 10 detik. Saat bot mati: teruji di demo 30 Des 2026 22:00 WIB (tiga posisi ditutup sekitar 12 detik setelah start).

## Langkah berikutnya (urut)

1. Setelah entry pertama pada BTC/USDT 1h, cek `shadow_p_up` di `data/signals.demo.jsonl` terisi, lalu jalankan `research/shadow_report.py --mode demo` secara berkala. Kesimpulan baru sah dengan minimal 30 trade tertutup.
2. ~~Uji `bot kill` saat bot mati di demo sungguhan~~ **selesai 30 Des 2026 22:00 WIB** (lihat `docs/DEMO_LOG.md`). Ulangi hanya setelah perubahan di jalur kill switch atau start bot.
3. Sebelum commit kode, jalankan gerbang penuh (lihat bagian di bawah). Hasil terakhir: 402 tes lulus.

## Melanjutkan di komputer lain

VPS `tencent-vps` adalah host demo utama yang tetap berjalan. Komputer lain dipakai untuk development, tes offline, dan memantau VPS lewat SSH.

1. **Ambil kode terbaru** (remote: `https://github.com/ruhyatnar/bybit-bot.py.git`):

   ```bash
   git clone https://github.com/ruhyatnar/bybit-bot.py.git   # atau: git pull origin main
   cd bybit-bot.py
   git status && git log --oneline -5
   ```

2. **Siapkan lingkungan lokal** (Python 3.13; 3.12 sampai 3.14 boleh; panduan penuh di `docs/DEPENDENCIES.md`):

   ```bash
   uv sync
   cp config/bot.example.toml config/bot.toml
   cp .env.example .env
   ```

   **Jangan** menjalankan `bybit-bot` kedua dengan kunci demo yang sama di komputer lain: saldo dan uji order dipakai bersama dengan VPS. Untuk pengembangan/tes offline, biarkan `.env` tanpa kunci Bybit (atau tidak perlu diisi).

3. **Berkas yang tidak ikut git** (periksa `.gitignore`):

   | Path | Isi | Penanganan di komputer lain |
   | --- | --- | --- |
   | `.env` | Kunci API, kata sandi web, Telegram | Jangan di-commit atau disalin lewat chat; isi hanya bila memang perlu |
   | `config/bot.toml` | Pengaturan lokal (mode, strategi, pair mode) | Salin dari `config/bot.example.toml` |
   | `data/` | `trades.demo.sqlite`, `state.demo.json`, jurnal, `riset.sqlite`, CSV riset | Sumber kebenaran demo ada di VPS; baca lewat SSH atau cadangan `backups/` |
   | `models/` | `lgbm.txt`, `lgbm.json` (model bayangan BTCUSDT 1h) | Hanya ada di VPS; unduh CSV dengan `uv run python research/fetch_klines.py` (data sebelum 23 Nov 2025) lalu latih dengan `uv run python research/train_example.py --csv data/BTCUSDT_1h.csv --shadow`, atau salin dari VPS lewat `scp`/`rsync` |
   | `user_data/data/` | Lilin historis Freqtrade | Unduh ulang bila perlu analisis; selalu beri `--timerange 20250601-20251122` |
   | `backups/` | Zip harian + `reset-trades-20261230-213736/` | Hanya ada di VPS; salin berkala ke luar VPS dengan `rsync` (`docs/OPERASI.md`) |

4. **Verifikasi awal di komputer lain**:

   ```bash
   sha256sum research/prereg/fase3-uji-maju.json   # harus bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3
   uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -q
   ```

   Hasil terakhir di VPS: 402 tes lulus, ruff dan mypy (28 berkas) bersih.

5. **Alur kerja dua mesin**:
   - Edit di komputer lain -> jalankan gerbang penuh -> `git commit` -> `git push origin main`.
   - Di VPS: `git pull origin main`. Restart `bybit-bot` hanya jika kode runtime, strategi, atau konfigurasi berubah (restart `bybit-bot-web` jika `src/bot_web` berubah). Sebelum restart, cek posisi terbuka lewat `bot status` atau dashboard.
   - Memantau VPS dari komputer lain: `ssh -N -L 8080:127.0.0.1:8080 tencent-vps` lalu buka http://localhost:8080, atau `ssh tencent-vps` dan jalankan perintah di bagian "Cara cek keadaan" di bawah.

6. **Yang menunggu waktu / belum dikerjakan** (jangan diubah tanpa keputusan pemilik):
   - **Skor bayangan**: cek `uv run python research/shadow_report.py --mode demo` di VPS setelah ada entry `BTC/USDT 1h` (minimal 30 trade tertutup untuk kesimpulan).
   - **Uji maju Fase 3**: `eval_start_utc` 31 Des 2026 00:00 UTC, `earliest_assessment_utc` 1 Apr 2027 00:00 UTC. Jangan ubah `research/prereg/fase3-uji-maju.json`.
   - **Ditunda / di luar cakupan**: Telegram, peringatan "posisi terbuka, bot mati", upgrade RAM VPS (1,9 GB), tinjauan `bot-agent`, hitung ulang tabel lama `docs/RISET.md`, dan Fase 4 live.

## Cara cek keadaan (sesi baru)

```
cd ~/bybit-bot.py
git status --short && git log --oneline -3
systemctl --user is-active bybit-bot bybit-bot-web bybit-bot-watch
.venv/bin/bot status
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/api/health
sha256sum research/prereg/fase3-uji-maju.json
```

## Gerbang penuh (sekitar 3 menit)

```
flock /tmp/rig-gate.lock sh -c '.venv/bin/ruff format --check . && .venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/pytest -q'
```

Hasil terakhir untuk kode: 402 tes lulus, ruff dan mypy (28 berkas) bersih. Jalankan dengan batas memori: `systemd-run --user --scope -p MemoryMax=500M` di depan perintah pytest.

Perintah berat (analisis, backtest, unduhan) jalankan satu per satu, dengan pembatas memori:

```
flock /tmp/rig-heavy.lock systemd-run --user --scope -p MemoryMax=350M -p CPUQuota=50% nice -n 19 timeout 1200 <perintah>
```

RAM VPS sekitar 2 GB. Saat analisis, `available` turun sampai sekitar 300 MB.

## Mengulang analisis lookahead

Config tanpa kunci API dibuat dari `build_config` proyek dengan lingkungan kosong:

```
mkdir -p /tmp/rig-fase1
.venv/bin/python -I -c "
import json
from dataclasses import replace
from pathlib import Path
from bot_core.config import Mode, PairMode, load_config
from bot_core.env import config_path
from bot_engine.ftconfig import build_config
root = Path.cwd()
cfg = replace(load_config(config_path(root)), pair_mode=PairMode.STATIC)
c = build_config(cfg, Mode.DRYRUN, root, {})
c['exchange']['pair_whitelist'] = ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'XRP/USDT']
c['pairlists'] = [{'method': 'StaticPairList'}]
Path('/tmp/rig-fase1/config.json').write_text(json.dumps(c, indent=2), encoding='utf-8')
"
```

Data (jika `user_data/data/bybit/` hilang):

```
.venv/bin/python -m bot_engine.ft download-data -c /tmp/rig-fase1/config.json --timeframes 1h 4h \
  --timerange 20250601-20251122 --pairs BTC/USDT ETH/USDT SOL/USDT XRP/USDT
```

Lookahead untuk EmaCrossSpot (jalankan dengan pembatas memori, sekitar 7 menit):

```
.venv/bin/python -m bot_engine.ft lookahead-analysis -c /tmp/rig-fase1/config.json \
  -s EmaCrossSpot --strategy-path user_data/strategies -i 1h \
  -p BTC/USDT ETH/USDT SOL/USDT XRP/USDT --timerange 20250601-20251122 --targeted-trade-amount 200
```

Varian diagnostik ada di `research/lookahead_diag/` (`EmaFixedSpot`, `EmaProtSpot`, `EmaGuardSpot`, `EmaKillSpot`). Gunakan `--strategy-path research/lookahead_diag`. Cek kausalitas sinyal:

```
.venv/bin/python -I research/lookahead_diag/causal_check.py
```

Log analisis di `/tmp/rig-fase1/` tidak ikut git. Angka yang penting sudah tertulis di `docs/FASE1.md`.

## Catatan proses

- Orkestrator punya batas 20 panggilan model per worker dan 8 untuk Judge. `~/.rig/settings.toml` sudah diubah ke 40/12 (30 Des 2026) tetapi belum berlaku di sesi itu; mungkin butuh rig dimulai ulang. Tugas besar dipecah kecil, atau dikerjakan langsung. Worker yang kehabisan panggilan tetap meninggalkan pekerjaan sebagian di pohon kode, jadi periksa `git status` dan jalankan gerbang sebelum percaya laporannya.
- Jangan baca `.env`. Kunci tidak boleh dicetak.
- Telegram dan RAM VPS di luar cakupan sampai pemilik memutuskan.
