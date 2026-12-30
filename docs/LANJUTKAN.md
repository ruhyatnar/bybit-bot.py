# Lanjutkan di sesi berikutnya

Diperbarui 30 Des 2026 sore. Commit kode bot yang berjalan: `269ac6a`. Commit dokumen terakhir: lihat `git log -1`.
Baca dokumen ini dulu, lalu `docs/BUILD_PLAN.md` (checklist) dan `docs/FASE1.md` (koreksi lookahead).

## Keadaan sekarang

- Repo bersih. Semua perubahan sudah di `origin/main`.
- `bybit-bot` (demo), `bybit-bot-web` (port 8080, hanya 127.0.0.1), dan `bybit-bot-watch` aktif.
- Dashboard dibuka dari laptop lewat terowongan: `ssh -N -L 8080:127.0.0.1:8080 tencent-vps`, lalu buka http://localhost:8080.
- **Kill switch AKTIF** (dinyalakan manual 30 Des 2026 pukul 16:24 WIB). Bot tidak membuka entry baru.
- Tidak ada posisi terbuka. Tiga posisi (PUMP, STRK, SOL) ditutup kill switch saat tes.
- Laba/rugi demo kumulatif: -12,85 USDT setelah biaya dan pajak penjualan.
- Hitungan 4 minggu demo dimulai ulang 30 Des 2026 pukul 08:55 WIB. Paling cepat 27 Jan 2027, dengan syarat tidak ada reset.
- Registrasi uji maju tidak boleh diubah. SHA-256 `research/prereg/fase3-uji-maju.json`:
  `bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3`.

## Keputusan yang menunggu pemilik

1. Lanjut trading demo: `.venv/bin/bot resume` (interaktif, ketik YA). Kode menandainya khusus pemilik. Jangan pakai `--yes` tanpa perintah pemilik.
2. Apakah hitungan 4 minggu demo tetap berjalan selama kill switch aktif?
3. Backtest mengabaikan kill switch (mengubah angka Fase 1), atau dibiarkan dengan catatan?
4. Skor LightGBM bayangan (Fase 3): dikerjakan atau dicoret? Model dilatih dari data yang sudah terpakai.
5. Fokus jarang trading (Fase 3): tarif pajak 1% atau 0,21% perlu konfirmasi konsultan pajak.
6. Berkas data `user_data/data/bybit/` memuat lilin setelah 23 Nov 2025. Dibiarkan dengan `--timerange` yang ketat, atau dipindah dari folder analisis?

## Status checklist

- **Fase 1**: selesai dengan catatan. Syarat "backtest 2 tahun" di `BUILD_PLAN.md` perlu dicek ulang, karena data Bybit di sini hanya 1 Jun sampai 22 Nov 2025 (sekitar 5,7 bulan).
- **Fase 2**: kill test saat bot berjalan sudah lulus (`docs/DEMO_LOG.md`, 30 Des 2026). Belum ada: uji `bot kill` saat bot mati; hitungan 4 minggu demo; Telegram dan peringatan "posisi terbuka, bot mati" (ditunda pemilik). WebSocket dicoret.
- **Fase 3**: protections terkunci (`assert_protections_pinned` di `bot_start`, tes di `tests/test_engine.py`). Belum: skor LightGBM bayangan, tinjauan bot-agent (digantikan arah baru), dan butir "fokus jarang trading" menunggu pajak. Checklist Fase 3 di `BUILD_PLAN.md` belum dirapikan.
- **Fase 4, Telegram, dan RAM VPS**: di luar cakupan sesi ini atas keputusan pemilik.

## Temuan teknis yang perlu diingat

- **Guard dan timeframe**: `TradingGuard.stake` memakai timeframe strategi (commit `269ac6a`). Sebelumnya memakai `bot.toml`, sehingga BreakoutSpot 4 jam ditolak sebagai "data basi". Setelah perbaikan, BreakoutSpot menghasilkan 10 trade di backtest.
- **Lookahead EmaCrossSpot**: terdeteksi bias pada 3 sinyal exit dari 118 trade. Sinyal EMA kausal (655 titik potong × 4 pair, tanpa selisih). Bias berasal dari jalur kill switch di exit saat backtest. Varian `EmaKillSpot` menghasilkan 11 sinyal bias dari 147 trade. Kill switch backtest bergantung pada tanggal mulai run.
- **BreakoutSpot**: tidak terdeteksi bias, tetapi hanya 10 trade. Sampel itu tepat di batas minimum lookahead, jadi hasilnya lemah.
- **Recursive**: tidak ada varians dan tidak ada bias pada indikator untuk EmaCrossSpot maupun BreakoutSpot (rentang 1 Jun sampai 22 Nov 2025).
- **Data Bybit** hanya mulai 1 Jun 2025. Unduhan untuk 2024 menghasilkan 0 lilin.
- **Stop di spot** tidak didukung Freqtrade 2026.11 untuk Bybit spot (`freqtrade/exchange/bybit.py:44-48`, hanya futures). Stop berjalan selama bot hidup.
- **Kill switch saat bot berjalan**: teruji. Posisi ditutup `kill_switch` dalam sekitar 10 detik. Saat bot mati, belum teruji.

## Langkah berikutnya (urut)

1. Tunggu keputusan pemilik (poin 1 sampai 6 di atas).
2. Jika pemilik minta lanjut: `.venv/bin/bot resume`, lalu pantau log dan `bot status`.
3. Uji `bot kill` saat bot mati. Perlu posisi terbuka dulu, jadi entry baru harus terjadi lebih dulu. Hentikan bot (`systemctl --user stop bybit-bot`), jalankan `.venv/bin/bot kill`, nyalakan bot, lalu cek bahwa trade tertutup dengan `exit_reason = kill_switch`. Stop spot tidak dijaga selama bot mati. Lakukan dengan persetujuan pemilik.
4. Ukur ketergantungan kill switch pada tanggal mulai: bandingkan `EmaKillSpot` dengan jendela awal yang digeser.
5. Rapikan checklist Fase 3 di `BUILD_PLAN.md`.
6. Sebelum commit kode, jalankan gerbang penuh (lihat bagian di bawah).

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

Hasil terakhir untuk kode: 358 tes lulus, ruff dan mypy (28 berkas) bersih.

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

- Orkestrator punya batas 20 panggilan model per worker. Tugas besar dipecah kecil, atau dikerjakan langsung.
- Jangan baca `.env`. Kunci tidak boleh dicetak.
- Telegram dan RAM VPS di luar cakupan sampai pemilik memutuskan.
