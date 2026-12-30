# Lanjutkan di sesi berikutnya

Diperbarui 30 Des 2026 malam. Commit kode bot yang berjalan: `e450f6b` (sesudahnya hanya backtest offline dan tes). Commit dokumen terakhir: lihat `git log -1`.
Baca dokumen ini dulu, lalu `docs/BUILD_PLAN.md` (checklist) dan `docs/FASE1.md` (koreksi lookahead).

## Keadaan sekarang

- Semua commit sudah di-push ke `origin/main` (izin penuh pemilik, 30 Des 2026 malam).
- `bybit-bot` (demo), `bybit-bot-web` (port 8080, hanya 127.0.0.1), dan `bybit-bot-watch` aktif.
- Dashboard dibuka dari laptop lewat terowongan: `ssh -N -L 8080:127.0.0.1:8080 tencent-vps`, lalu buka http://localhost:8080.
- **Kill switch MATI.** Pemilik memerintahkan trading demo dilanjutkan; `bot resume --yes` dijalankan 30 Des 2026 sekitar 18:57 WIB, lalu bot direstart dengan kode `e450f6b` pukul 19:21 WIB. Batas rugi total dihitung ulang dari laba/rugi saat itu (-12,85 USDT), lalu dari 0 setelah reset database.
- **Database trade demo di-reset** atas perintah pemilik (30 Des 2026 21:37 WIB). `data/trades.demo.sqlite` dipindah ke `backups/reset-trades-20261230-213736/` (salinan terbaca utuh: 6 trade, 9 pairlock, plus berkas asli di `asli/`), lalu `pnl`, `baseline_pnl`, dan `day_start_pnl` di `state.demo.json` jadi 0. Kunci `MaxDrawdown` ikut lepas karena tersimpan di database itu; nilai protections sendiri tidak berubah dan tetap terkunci tes dan `assert_protections_pinned`. Jurnal sinyal dan pair tidak disentuh. `data/riset.sqlite` tidak di-reset (penjaga 50 percobaan dan uji akhir sekali).
- Tidak ada posisi terbuka. Laba/rugi demo kumulatif sejak reset: 0 USDT. Sebelum reset: -12,85 USDT.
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
- **Fase 2**: kill test saat bot berjalan sudah lulus (`docs/DEMO_LOG.md`, 30 Des 2026). Belum ada: uji `bot kill` saat bot mati; hitungan 4 minggu demo; Telegram dan peringatan "posisi terbuka, bot mati" (ditunda pemilik). WebSocket dicoret.
- **Fase 3**: protections terkunci (`assert_protections_pinned` di `bot_start`, tes di `tests/test_engine.py`). "Fokus jarang trading" dicentang dan checklist dirapikan. Skor LightGBM bayangan: model ada, menunggu data jurnal (butir belum dicentang sampai ada log `shadow_p_up`). Tinjauan bot-agent digantikan arah baru.
- **Fase 4, Telegram, dan RAM VPS**: di luar cakupan sesi ini atas keputusan pemilik.

## Temuan teknis yang perlu diingat

- **Guard dan timeframe**: `TradingGuard.stake` memakai timeframe strategi (commit `269ac6a`). Sebelumnya memakai `bot.toml`, sehingga BreakoutSpot 4 jam ditolak sebagai "data basi". Setelah perbaikan, BreakoutSpot menghasilkan 10 trade di backtest.
- **Lookahead EmaCrossSpot**: sebelum perbaikan terdeteksi bias pada 3 sinyal exit dari 118 trade (jalur kill switch di exit, bergantung tanggal mulai run). **Setelah perbaikan 30 Des 2026 malam: tanpa bias, 122 sinyal.** Angka backtest baru: 122 trade, -11,75%, drawdown 18,99%, menang 15,6%.
- **BreakoutSpot**: setelah perbaikan backtest tanpa bias, 46 sinyal (sebelumnya 10 trade karena kill switch memotong run). Backtest 1 Jun sampai 22 Nov 2025: -0,45%, drawdown 4,29%, menang 30,4%. Bukan bukti keunggulan.
- **Recursive**: tidak ada varians dan tidak ada bias pada indikator untuk EmaCrossSpot maupun BreakoutSpot (rentang 1 Jun sampai 22 Nov 2025).
- **Data Bybit** hanya mulai 1 Jun 2025. Unduhan untuk 2024 menghasilkan 0 lilin.
- **Stop di spot** tidak didukung Freqtrade 2026.11 untuk Bybit spot (`freqtrade/exchange/bybit.py:44-48`, hanya futures). Stop berjalan selama bot hidup.
- **Kill switch saat bot berjalan**: teruji. Posisi ditutup `kill_switch` dalam sekitar 10 detik. Saat bot mati, belum teruji.

## Langkah berikutnya (urut)

1. Setelah entry pertama pada BTC/USDT 1h, cek `shadow_p_up` di `data/signals.demo.jsonl` terisi, lalu jalankan `research/shadow_report.py --mode demo` secara berkala. Kesimpulan baru sah dengan minimal 30 trade tertutup.
2. Uji `bot kill` saat bot mati di demo sungguhan (tes e2e dengan bursa tiruan sudah lulus). Perlu posisi terbuka dulu, jadi entry baru harus terjadi lebih dulu; entry paksa tidak diizinkan. Hentikan bot (`systemctl --user stop bybit-bot`), jalankan `.venv/bin/bot kill`, nyalakan bot, cek trade tertutup dengan `exit_reason = kill_switch`, lalu `bot resume --yes` atas perintah pemilik. Stop spot tidak dijaga selama bot mati.
3. Sebelum commit kode, jalankan gerbang penuh (lihat bagian di bawah). Hasil terakhir: 402 tes lulus.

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
