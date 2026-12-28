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
