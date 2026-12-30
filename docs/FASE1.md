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

## Koreksi dan verifikasi ulang (30 Des 2026, sore)

Bagian "Hasil eksekusi" di atas memuat klaim yang keliru. Koreksinya:

- **Rentang data.** Bybit hanya mengembalikan lilin mulai 1 Jun 2025. Unduhan untuk 2024 menghasilkan 0 lilin (`/tmp/rig-fase1/download-2y.log`). Jadi "2 tahun" dan "1 tahun" di atas sama saja: data nyata 1 Jun sampai 22 Nov 2025, sekitar 5,7 bulan. File di `user_data/data/bybit/` juga memuat lilin setelah 23 Nov 2025 (798 lilin 1h dan 948 lilin 4h). Setiap analisis di sini memakai `--timerange 20250601-20251122`.
- **Jumlah sinyal 20.** Angka 20 adalah `targeted_trade_amount` bawaan Freqtrade. Analisis hanya memeriksa 20 trade pertama dari 118. Dengan `--targeted-trade-amount 200`, semua trade ikut diperiksa.
- **Recursive "No data found".** Penyebabnya rentang 2024 yang tidak punya data. Dengan rentang 1 Jun sampai 22 Nov 2025, analisis berjalan normal.
- **BreakoutSpot 0 trade.** Penyebabnya bukan logika strategi. Guard memakai `timeframe` dari `config/bot.toml` (1h) untuk menghitung umur lilin, sedangkan BreakoutSpot berjalan di 4h. Akibatnya setiap lilin dianggap basi ("data basi", 64 kali di backtest). Guard sekarang memakai timeframe strategi (`src/bot_engine/guard.py`, `src/bot_engine/strategy.py`). Setelah perbaikan, backtest menghasilkan 10 trade dan 0 "data basi".

Hasil verifikasi ulang, rentang `20250601-20251122`, pair BTC, ETH, SOL, XRP, `--targeted-trade-amount 200` untuk lookahead:

| Strategi | Analisis | Hasil |
| --- | --- | --- |
| EmaCrossSpot 1h | lookahead, 118 trade | **bias terdeteksi**: 3 sinyal exit |
| EmaCrossSpot 1h | recursive | tidak ada varians dari rumus rekursif; tidak ada bias pada indikator |
| BreakoutSpot 4h | lookahead, 10 trade | tidak ada bias, tetapi sampel tepat di batas minimum 10 |
| BreakoutSpot 4h | recursive | tidak ada varians; tidak ada bias pada indikator |

### Penelusuran sebab bias EmaCrossSpot

1. **Sinyal kausal.** `add_signals` dihitung ulang pada 655 titik potong untuk tiap pair. Nilai baris yang sama (`ema_fast`, `ema_slow`, `stop_low`, `cross_up`, `cross_down`) tidak pernah berbeda antara data penuh dan data terpotong. Skrip: `research/lookahead_diag/causal_check.py`.
2. **Varian diagnostik** di `research/lookahead_diag/` (tidak dipakai bot; hanya untuk analisis). Sinyalnya sama, hanya lapisan backtest yang berbeda:

| Varian | Protections | Stake | Keluar karena kill switch | Trade | Sinyal exit bias |
| --- | --- | --- | --- | --- | --- |
| EmaCrossSpot (asli) | ya | dari guard | ya | 118 | 3 |
| EmaFixedSpot | tidak | tetap 100 | tidak | 147 | 0 |
| EmaProtSpot | ya | tetap 100 | tidak | 147 | 0 |
| EmaGuardSpot | tidak | dari guard | tidak | 118 | 0 |
| EmaKillSpot | tidak | tetap 100 | ya | 147 | 11 |

Bias muncul hanya bila jalur kill switch di exit aktif (`custom_exit` mengembalikan `kill_switch`). Di backtest, state guard (saldo awal dan awal hari) dimulai dari nol di setiap run (`TradingGuard` tanpa `state_file`). Jika jendela awal run berbeda, kill switch bisa menyala di satu run dan tidak di run lain. Ini ketergantungan pada tanggal mulai, bukan informasi masa depan. Meski begitu, angka backtest yang memakai kill switch jadi tidak stabil terhadap tanggal mulai.

### Dampak

- Kesimpulan "EmaCrossSpot tanpa bias" di bagian sebelumnya dicabut.
- Bot live tidak memakai jalur backtest ini. Baseline kill switch live disimpan di state dan hanya direset oleh `bot resume`. Perilakunya tetap perlu dicatat.
- Angka backtest yang memakai kill switch, termasuk angka Fase 1 di atas, perlu dibaca dengan catatan ini. Mengabaikan kill switch di backtest mengubah angka Fase 1, jadi itu keputusan pemilik.
- BreakoutSpot hanya 10 trade. Lookahead "tidak ada bias" di sini lemah.
- File data di `user_data/data/bybit/` memuat lilin setelah batas data uji (23 Nov 2025). Analisis aman hanya selama `--timerange` berakhir di 20251122.

Belum dilakukan: ukuran kuantitatif ketergantungan kill switch pada tanggal mulai (jendela awal yang digeser), dan keputusan apakah backtest boleh mengabaikan kill switch.

## Perbaikan backtest tanpa kill switch rugi-total (30 Des 2026, malam)

Keputusan pemilik: backtest diperbaiki supaya hasilnya tidak bergantung pada tanggal mulai run.

- **Perubahan** (commit `e450f6b`): `TradingGuard(enforce_total_loss=...)`. Pada run non-trading (backtest, lookahead,
  recursive) batas rugi total hanya dicatat sekali oleh logger `bot.guard` (WARNING, atribut `would_kill_at`); entry tidak
  diblokir dan posisi tidak ditutup `kill_switch`. Di demo, dryrun, dan live tetap diberlakukan: kombinasi dengan
  `state_file` atau `kill_file` ditolak dengan `ConfigError`. Batas rugi harian, batas posisi, data basi, dan ekuitas
  NaN/inf tidak berubah. Tesnya `tests/test_backtest_kill.py`: hasil backtest sama persis antara batas rugi total 0,05%
  dan 50%, pembanding tanpa perbaikan memang berbeda, dan jalur demo tetap memberlakukan.
- **Lookahead `EmaCrossSpot` diulang** (`--timerange 20250601-20251122`, BTC, ETH, SOL, XRP, 1h,
  `--targeted-trade-amount 200`): **tidak ada bias**, 122 sinyal diperiksa, 0 entry dan 0 exit bias. Sebelumnya 3 sinyal
  exit bias pada 118 trade. Ini menutup temuan "bias dari jalur kill switch".
- **Angka backtest Fase 1 yang baru** (rentang dan pair yang sama): 122 trade, total **-11,75%**, drawdown **18,99%**,
  menang 19 dari 122 (15,6%). Exit: 86 `exit_signal` (+6,18%), 36 `stop_loss` (-17,93%), tidak ada `kill_switch`. Batas rugi
  total terlewati pada 9 Nov 2025 18:00 UTC (dicatat, tidak diberlakukan). Angka lama (118 trade, -9,87%, menang 16,9%)
  terpotong kill switch dan **digantikan**. Keduanya tetap negatif setelah biaya dan pajak; ini bukan strategi yang layak.
- **`BreakoutSpot` 4h diulang** (rentang dan pair sama): lookahead **tanpa bias**, 46 sinyal diperiksa (0 entry, 0 exit bias),
  jauh di atas minimum 10. Sebelumnya hanya 10 trade karena kill switch memotong run. Backtest: 46 trade, total **-0,45%**,
  drawdown 4,29%, menang 14 dari 46 (30,4%); 36 `exit_signal` (+4,65%) dan 10 `stop_loss` (-5,10%), tanpa `kill_switch`.
  Rugi kecil setelah biaya dan pajak dalam 5,7 bulan; ini bukan bukti keunggulan.
- **Jendela awal yang digeser** dibuktikan oleh tes (hasil backtest identik untuk batas rugi total berbeda, di Freqtrade dan di
  `simulate`), bukan oleh run Freqtrade terpisah.
- **Backtest sederhana `bot_core.backtest.simulate`** (dipakai `bot compare`, `research/compare_rules.py`, dan
  `research/forward_test.py`) juga diperbaiki atas izin pemilik (30 Des 2026, malam): bawaannya `enforce_total_loss=False`,
  `Report.total_loss_reached` mencatat batas yang terlewati, dan `forward_test` menulisnya sebagai
  `batas_rugi_total_terlewati`. Ini terjadi sebelum `eval_start_utc` (31 Des 2026 00:00 UTC), jadi tidak ada data uji maju yang
  terlihat; `research/prereg/fase3-uji-maju.json` tidak berubah. Angka lama di `docs/RISET.md` dihitung dengan kill switch aktif
  dan tidak dihitung ulang.
- **Uji `bot kill` saat bot mati** (tes e2e dengan server Bybit tiruan, `test_kill_while_bot_is_down_closes_position_on_next_start`):
  posisi tetap terbuka di bursa dan database saat bot mati dan `bot kill` dijalankan; saat bot dinyalakan lagi, putaran pertama
  menutupnya dengan `exit_reason = kill_switch` dan tidak ada order lain. Uji di demo sungguhan belum, karena entry baru
  terkunci `MaxDrawdown` sampai sekitar 31 Des 10:00 dan entry paksa tidak diizinkan.

### Keputusan data `user_data/data/bybit/`

Dibiarkan di tempat. Analisis memakai `--timerange` yang berakhir 20251122 (data uji akhir mulai 23 Nov 2025 00:00 UTC).
Alasannya: data setelah batas itu sudah terpakai untuk uji akhir (`docs/RISET.md`), jadi memindahkannya tidak menambah
bukti, tetapi bisa merusak alur `bot download` dan `bot backtest`. Pemeriksaan jalur kode (baca saja):

- `bot_agent` memotong menurut tanggal (`HOLDOUT_START`, `split_by_date`): aman.
- `train_example.py --shadow` memotong menurut tanggal yang sama: aman. Mode lain di berkas itu, `bot compare`,
  `compare_rules.py`, dan `forward_test.py` memotong 20% lilin terakhir (`split_holdout`), bukan menurut tanggal.
- `bot backtest` dan `bot download` memakai 730 hari terakhir sampai sekarang (`cli.py:76`, `_timerange`), jadi menyentuh
  lilin setelah 22 Nov 2025 bila ada di disk. Untuk analisis, selalu beri `--timerange` eksplisit.
