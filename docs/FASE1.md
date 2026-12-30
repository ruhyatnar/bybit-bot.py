# Fase 1: strategi sendiri dan hasil backtest

Dicatat 28 Des 2026. BTC/USDT spot, modal 1000 USDT, biaya 0,1% per order, pajak jual 1%, aturan risiko dari
`config/bot.example.toml`.

**Ringkasnya:** syarat lulus Fase 1 terpenuhi (strategi jalan, teruji, dan ada laporannya), tetapi belum ada
bukti strategi ini punya keunggulan. Jangan memakainya dengan uang sungguhan berdasarkan angka di bawah.

## Strategi: `BreakoutSpot`

| | |
| --- | --- |
| Lilin | 4 jam |
| Beli | tutup di atas harga tertinggi 100 lilin sebelumnya |
| Jual | tutup di bawah harga terendah 50 lilin sebelumnya |
| Stop | harga terendah 50 lilin sampai lilin sinyal; bisa lebih dari 15% di bawah harga beli |
| Ukuran posisi | dari `RiskGuard`: rugi sampai stop = 0,5% saldo, sudah termasuk biaya dan pajak |

Rumusnya `add_breakout_signals` di `src/bot_core/signals.py`, dipakai strategi Freqtrade dan backtest
sederhana. Strategi ini ditolak di mode live.

## Bagaimana aturan ini dipilih

`research/compare_rules.py` menguji 12 aturan tren (6 aturan di lilin 4 jam dan harian) pada 80% data awal,
dengan syarat lolos yang ditulis sebelum data dilihat. Penembusan 100/50 di 4 jam lolos, lalu diuji **sekali**
pada 20% data terakhir (23 Nov 2025 sampai 28 Des 2026):

| | Hasil | Drawdown | Trade | Menang |
| --- | --- | --- | --- | --- |
| Penembusan 100/50 | -0,05% | 1,10% | 6 | 33% |
| Beli lalu simpan | -44,37% | 56,54% | 1 | - |

Hasilnya kira-kira impas, dari 6 trade, dan `docs/RISET.md` mencatat aturan ini **gugur**. `BreakoutSpot`
dipasang untuk melengkapi jalur Fase 1 (sinyal sendiri, backtest, laporan), bukan sebagai strategi yang layak.
Data uji akhir ini sudah terpakai; parameter tidak disetel lagi sesudahnya. Sebagian periode uji itu juga sudah
terlihat di putaran riset sebelumnya, jadi ujinya tidak sepenuhnya buta.

## Backtest Freqtrade 2 tahun

**Jendela utama, 23 Nov 2023 sampai 23 Nov 2025** (tidak memuat data uji akhir, tetapi memuat data yang
dipakai memilih aturan, jadi angkanya cenderung terlalu bagus):

| | Hasil | Drawdown | Trade | Menang |
| --- | --- | --- | --- | --- |
| `BreakoutSpot` 4h | +4,68% | 2,53% | 15 | 46,7% |
| `EmaCrossSpot` 1h (contoh) | -10,04% | 13,10% | 108 | 22,2% |
| Beli lalu simpan | +123,80% | 34,35% | 1 | - |

**Dua tahun terakhir, 28 Des 2024 sampai 28 Des 2026** (memuat data uji akhir yang sudah terpakai, jadi bukan
bukti tambahan):

| | Hasil | Drawdown | Trade | Menang |
| --- | --- | --- | --- | --- |
| `BreakoutSpot` 4h | +0,56% | 1,99% | 13 | 30,8% |
| `EmaCrossSpot` 1h (contoh) | -10,01% | 10,99% | 42 | 16,7% |
| Beli lalu simpan | -48,37% | 66,29% | 1 | - |

Cara membacanya:

- Saat pasar naik, strategi ini tertinggal jauh dari beli lalu simpan. Saat pasar turun, ruginya kecil terutama
  karena posisinya kecil (rata-rata 55 sampai 60 USDT dari modal 1000) dan sering memegang uang tunai.
- Jumlah trade sedikit. Di jendela utama nilai p rata-rata laba dari Freqtrade 0,28: hasil seperti itu masih
  wajar muncul karena kebetulan.
- `EmaCrossSpot` berhenti di sekitar -10% karena kill switch menyala; tanpa itu angkanya bisa lain.
- Drawdown Freqtrade dari saldo dompet termasuk posisi terbuka, bukan hanya trade selesai. Angka beli lalu
  simpan dari backtest sederhana.
- Slippage tidak dihitung.

### Pajak 1% dan 0,21%

`bot compare` pada 80% data awal (7 Jul 2021 sampai 23 Nov 2025, lilin 4 jam):

| | Hasil | Drawdown | Trade | Menang |
| --- | --- | --- | --- | --- |
| Penembusan 100/50, pajak 1% | +7,67% | 2,81% | 31 | 35% |
| Penembusan 100/50, pajak 0,21% | +10,35% | 2,67% | 31 | 35% |
| Beli lalu simpan, pajak 1% | +145,68% | 77,02% | 1 | - |

## Pemeriksaan

- `lookahead-analysis` (1 Jan 2022 sampai 23 Nov 2025, 20 sinyal): tidak ada bias.
- `recursive-analysis`: tidak ada variasi indikator dan tidak ada bias.
- Backtest sederhana (`bot_core.backtest`) dan Freqtrade cocok: +4,66% lawan +4,68% (15 trade), dan +0,56%
  lawan +0,56% (13 trade).

## Mengulangi

```
uv run bot download --days 2000            # dengan timeframe = "4h" di config/bot.toml
uv run bot backtest -- --timerange 20231123-20251123
uv run python research/fetch_klines.py --interval 240 --days 2000 --out data/BTCUSDT_4h.csv
uv run bot compare
```

Konfigurasi yang dipakai: `timeframe = "4h"`, `strategy_name = "BreakoutSpot"`.

## Memindahkan bot demo ke strategi ini (keputusan pemilik)

1. Pastikan tidak ada posisi terbuka. Catatan trade dan keadaan dipakai bersama per mode, dan strategi baru
   akan menghitung ulang stop posisi lama dengan aturannya sendiri.
2. Di `config/bot.toml`: `timeframe = "4h"` dan `strategy_name = "BreakoutSpot"`.
3. `systemctl --user restart bybit-bot bybit-bot-watch bybit-bot-web`.

Hitungan 4 minggu demo untuk strategi ini mulai dari saat itu. Dengan sekitar 7 trade per tahun, 4 minggu bisa
lewat tanpa satu trade pun, sehingga syarat Fase 2 "semua stop jalan" belum tentu teruji.

## Lookahead dan recursive analysis (30 Des 2026)

### Tujuan

Memastikan strategi `EmaCrossSpot` dan `BreakoutSpot` tidak mengandung bias melihat ke depan (lookahead bias)
maupun bias indikator rekursif (perbedaan nilai indikator saat jumlah lilin awal berubah), dengan membatasi
data hanya sebelum batas uji akhir proyek (`23 Nov 2025 00:00 UTC`), yaitu rentang `20250601-20251122`.

### Hasil pengecekan prasyarat

- **Kemampuan Freqtrade:** `freqtrade 2026.11` (Python 3.13.5) di `.venv/bin/freqtrade` menyediakan subperintah
  `lookahead-analysis` dan `recursive-analysis`.
- **Strategi di `user_data/strategies/`:** `EmaCrossSpot` (`EmaCrossSpot.py:12`, mewarisi `timeframe = "1h"`)
  dan `BreakoutSpot` (`BreakoutSpot.py:15`, `timeframe = "4h"`).
- **Ketersediaan data OHLCV (`user_data/data/bybit/`):** data belum ada (0 berkas `1h`, 0 berkas `4h`, 0 pair).
  Di direktori `data/` milik proyek hanya terdapat berkas CSV riset (`BTCUSDT_1d.csv` 2.000 baris,
  `BTCUSDT_1h.csv` 17.520 baris, `BTCUSDT_1h_5th.csv` 43.800 baris, `BTCUSDT_4h.csv` 12.000 baris) yang bukan
  format OHLCV Freqtrade di `user_data/data/bybit/`.
- **Memori sistem (`free -m`):** total 1973 MB; memori `available` tercatat 454, 457, 480, dan 489 MB pada
  empat pengecekan (used 1484 sampai 1518 MB; swap terpakai 1750 sampai 1778 MB dari 4095 MB). Karena
  `available` berada di bawah batas aman 500 MB sementara bot demo sedang aktif, pengunduhan data dan
  eksekusi analisis **tidak dijalankan**.

### Hasil per strategi

Rentang target: `20250601-20251122` (berakhir sebelum `23 Nov 2025 00:00 UTC`). Pair dengan data OHLCV di
`user_data/data/bybit/`: tidak ada (0 pair).

| Strategi | Jenis analisis | Status | Hasil angka (`has_bias`, indikator bias, selisih recursive) |
| --- | --- | --- | --- |
| `EmaCrossSpot` | `lookahead-analysis` | Tidak dijalankan (prasyarat gagal) | Belum tersedia (data belum ada; `available` < 500 MB) |
| `EmaCrossSpot` | `recursive-analysis` | Tidak dijalankan (prasyarat gagal) | Belum tersedia (data belum ada; `available` < 500 MB) |
| `BreakoutSpot` | `lookahead-analysis` | Tidak dijalankan (prasyarat gagal) | Belum tersedia (data belum ada; `available` < 500 MB) |
| `BreakoutSpot` | `recursive-analysis` | Tidak dijalankan (prasyarat gagal) | Belum tersedia (data belum ada; `available` < 500 MB) |

### Perintah untuk dijalankan saat prasyarat terpenuhi

Jalankan hanya ketika `free -m` menunjukkan `available >= 500 MB`, satu per satu (bukan paralel), dengan
pembatas sumber daya `systemd-run` agar bot yang sedang berjalan tidak terganggu.

1. Unduh data OHLCV sebelum `23 Nov 2025 00:00 UTC` ke `user_data/data/bybit/` (tambahkan `4h` bila ingin
   menguji `BreakoutSpot` di timeframe bawaannya):

```bash
systemd-run --user --scope -p MemoryMax=450M -p CPUQuota=50% nice -n 19 timeout 900 \
  .venv/bin/freqtrade download-data --exchange bybit --pairs BTC/USDT \
  --timeframes 1h --timerange 20250601-20251122 --datadir user_data/data/bybit
```

2. Siapkan konfigurasi minimal tanpa kunci API di `/tmp/rig-fase1/config.json` (`exchange.name = "bybit"`,
   `dry_run = true`, `stake_currency = "USDT"`, `timeframe = "1h"`, `pairlists` dengan `StaticPairList`,
   `pair_whitelist` sesuai pair yang datanya tersedia, serta `entry_pricing` dan `exit_pricing`).

3. Jalankan analisis satu per satu:

```bash
systemd-run --user --scope -p MemoryMax=450M -p CPUQuota=50% nice -n 19 timeout 900 \
  .venv/bin/freqtrade lookahead-analysis -c /tmp/rig-fase1/config.json \
  --strategy EmaCrossSpot --strategy-path user_data/strategies \
  --datadir user_data/data/bybit --timerange 20250601-20251122 --timeframe 1h

systemd-run --user --scope -p MemoryMax=450M -p CPUQuota=50% nice -n 19 timeout 900 \
  .venv/bin/freqtrade recursive-analysis -c /tmp/rig-fase1/config.json \
  --strategy EmaCrossSpot --strategy-path user_data/strategies \
  --datadir user_data/data/bybit --timerange 20250601-20251122 --timeframe 1h

systemd-run --user --scope -p MemoryMax=450M -p CPUQuota=50% nice -n 19 timeout 900 \
  .venv/bin/freqtrade lookahead-analysis -c /tmp/rig-fase1/config.json \
  --strategy BreakoutSpot --strategy-path user_data/strategies \
  --datadir user_data/data/bybit --timerange 20250601-20251122 --timeframe 1h

systemd-run --user --scope -p MemoryMax=450M -p CPUQuota=50% nice -n 19 timeout 900 \
  .venv/bin/freqtrade recursive-analysis -c /tmp/rig-fase1/config.json \
  --strategy BreakoutSpot --strategy-path user_data/strategies \
  --datadir user_data/data/bybit --timerange 20250601-20251122 --timeframe 1h
```

### Keterbatasan

- Analisis pada 30 Des 2026 dibatalkan sebelum eksekusi karena dua kondisi: memori `available` di bawah
  500 MB (454 sampai 489 MB dari 1973 MB total) dan berkas OHLCV di `user_data/data/bybit/` belum tersedia.
- `BreakoutSpot` mendefinisikan `timeframe = "4h"`; menjalankan dengan `--timeframe 1h` menimpa timeframe
  aslinya, sehingga pengujian tambahan di `4h` disarankan saat data tersedia.
- Batas waktu data uji akhir adalah `23 Nov 2025 00:00 UTC`; jangan memperluas `--timerange` melewati
  `20251122`.
- Catatan tanpa bias di bagian "Pemeriksaan" sebelumnya (28 Des 2026) baru mencakup `BreakoutSpot`; hasil
  `EmaCrossSpot` dan pemeriksaan ulang rentang `20250601-20251122` masih menunggu eksekusi saat memori
  memadai.

## Hasil eksekusi lookahead dan recursive (30 Des 2026, setelah deploy 25ef0f9)

Bagian "Hasil pengecekan prasyarat" di atas sudah tidak berlaku: data sudah diunduh dan analisis sudah dijalankan.

Data: BTC/USDT, ETH/USDT, SOL/USDT, XRP/USDT, timeframe 1h dan 4h, rentang `20240101-20251122`. Semua
rentang berakhir sebelum 23 Nov 2025, jadi data uji akhir tidak dipakai. Konfigurasi dibuat dari
`build_config` proyek dengan lingkungan kosong, tanpa kunci API. Perintah dijalankan lewat
`python -m bot_engine.ft` di bawah `systemd-run --user --scope -p MemoryMax=350M`.

| Strategi | Analisis | Rentang dan pair | Hasil |
| --- | --- | --- | --- |
| EmaCrossSpot 1h | lookahead | 1 tahun, BTC/USDT | tidak ada bias, 20 sinyal |
| EmaCrossSpot 1h | lookahead | 2 tahun, 4 pair | tidak ada bias, 20 sinyal |
| EmaCrossSpot 1h | recursive | 1 tahun, BTC/USDT | tidak ada bias pada indikator; tidak ada varians akibat rumus rekursif |
| EmaCrossSpot 1h | recursive | 2 tahun, 4 pair | gagal: "No data found" (belum diselidiki) |
| BreakoutSpot 4h | lookahead | 1 tahun, BTC/USDT | dibatalkan: 1 trade, minimal 10 |
| BreakoutSpot 4h | lookahead | 2 tahun, 4 pair | dibatalkan: 1 trade, minimal 10 |
| BreakoutSpot 4h | recursive | 1 tahun, BTC/USDT | tidak ada bias pada indikator |
| BreakoutSpot 4h | backtest biasa | 2 tahun, 4 pair | 0 trade |

Pembacaan hasil:

- EmaCrossSpot: lookahead tidak mendeteksi bias, tetapi hasil ini lemah. Jumlah sinyal tetap 20 walaupun
  whitelist dan rentang berubah, jadi analisis tampaknya tidak memakai seluruh data. Backtest biasa dengan
  konfigurasi yang sama menghasilkan 118 trade (total -9,87%, win 16,9%). Lookahead perlu diperiksa ulang
  sebelum hasilnya dianggap bukti.
- BreakoutSpot: tidak bisa diuji dengan lookahead karena hampir tidak menghasilkan trade (0 trade di backtest
  dua tahun untuk empat pair). Perkiraan sekitar 7 trade per tahun di bagian atas dokumen ini belum cocok
  dengan hasil ini.
- Recursive untuk rentang dua tahun gagal, sehingga hasil recursive yang valid hanya untuk satu tahun dan
  BTC/USDT.

Langkah berikutnya, belum dilakukan: memeriksa mengapa lookahead hanya menghitung 20 sinyal, mengapa
BreakoutSpot tidak menghasilkan trade, dan penyebab "No data found" pada recursive dua tahun.
