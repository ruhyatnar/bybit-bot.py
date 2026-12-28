# Catatan riset strategi

Semua angka sudah dipotong biaya 0,1% per order dan pajak penjualan 1%. Modal simulasi 1.000 USDT dengan risiko
0,5% per trade. Hasil masa lalu tidak menjamin hasil berikutnya.

**Status 28 Des 2026: belum ada strategi yang terbukti layak untuk uang sungguhan.** Demo memakai `EmaCrossSpot`
hanya untuk menguji order, stop, dan pemulihan.

## Strategi contoh: EMA 20/50, 1 jam

Backtest Freqtrade 5 Jan 2025 sampai 28 Des 2026: -10,01%, drawdown 10,30%, 40 trade, menang 15%. Kill switch aktif
2 Jun 2025, jadi hasilnya hanya menggambarkan sekitar 5 bulan. BTC di rentang yang sama: -50,53%.

## Putaran 1: data 2 tahun (28 Des 2024 sampai 4 Agu 2026)

LightGBM 1 jam (50 percobaan) dan 8 aturan EMA/breakout di 1 jam dan 4 jam. Tidak ada yang layak. Satu kali beli lalu
jual menelan sekitar 1,2%, sedangkan rata-rata hasil kotor per trade jauh lebih kecil atau negatif.

## Putaran 2: data 5 tahun

LightGBM 1 jam (50 percobaan baru): tidak ada yang untung dengan minimal 30 trade.

`research/compare_rules.py`, 12 aturan, 7 Jul 2021 sampai 22 Nov 2025, empat blok waktu. Yang lolos syarat awal:

| Aturan | Hasil tiap blok | Drawdown terbesar | Trade |
| --- | --- | --- | --- |
| 4 jam, breakout 100/50 | +0,78% +2,01% +2,91% +2,35% | 2,5% | 30 |
| 4 jam, EMA 20/100 | +0,32% +6,05% +7,81% -1,48% | 6,3% | 49 |
| Harian, breakout 20/10 | -0,32% +0,64% +1,98% +0,48% | 2,7% | 25 |

Breakout 100/50 dipilih sebelum uji akhir karena keempat bloknya positif dan drawdown-nya terkecil.

**Uji akhir, sekali, 23 Nov 2025 sampai 28 Des 2026: -0,05%**, drawdown 1,10%, 6 trade, menang 33%. Aturan ini gugur.
Beli lalu simpan di periode yang sama: -44,37%. Rugi yang kecil terutama karena posisinya kecil dan jarang masuk
pasar; enam trade terlalu sedikit untuk membuktikan apa pun.

Aturan yang gugur ini tetap dipasang sebagai `BreakoutSpot` (ditolak di live) supaya jalur Fase 1 lengkap: sinyal
sendiri, backtest, dan laporan (`docs/FASE1.md`). Itu tidak mengubah kesimpulan di atas.

## Untuk riset berikutnya

- Data sampai 28 Des 2026 sudah terpakai. Dua aturan lain yang lolos di atas tidak boleh "diuji akhir" di data yang sama.
  Ide baru dinilai dengan data setelah tanggal itu, misalnya lewat demo.
- Sebagian periode uji akhir putaran 2 sudah terlihat di putaran 1, jadi uji itu tidak sepenuhnya buta.
- Biaya bolak-balik 1,2% membuat strategi yang sering trading sulit bertahan.

## Jurnal sinyal (`data/signals.<mode>.jsonl`)

Di demo, dry-run, dan live, setiap keputusan pengaman risiko atas percobaan entry ditulis satu baris JSON, baik
diterima maupun ditolak. Backtest tidak menulis apa pun. Kolomnya:

| Kolom | Isi |
| --- | --- |
| `ts_ms` | waktu keputusan (UTC, milidetik) |
| `pair`, `timeframe`, `mode` | pasar, ukuran lilin, mode bot |
| `candle_open_ms` | waktu buka lilin tutup yang dipakai keputusan |
| `allowed`, `reason` | diterima pengaman atau tidak; alasan penolakan (kosong jika diterima) |
| `stake_usdt`, `rate`, `stop` | nilai order (0 jika ditolak), harga saat keputusan, stop |
| `features` | nilai `bot_core.features.FEATURES` pada lilin itu; `null` jika tidak bisa dihitung |

Cara membacanya:

- Ini kumpulan data baru, mulai dari baris pertama yang ditulis bot di demo. Data sampai 28 Des 2026 sudah terpakai.
- Belum ada hasil (untung atau rugi) yang digabungkan ke baris mana pun.
- `allowed` bukan berarti order terisi; cocokkan dengan `data/trades.<mode>.sqlite` untuk itu.
- Freqtrade mencoba lagi tiap beberapa detik, jadi keputusan yang sama untuk pair dan lilin yang sama ditulis sekali
  (bisa terulang setelah restart).
- Sinyal yang tidak pernah sampai ke pengaman tidak tercatat, misalnya saat posisi sudah penuh atau pair terkunci.
  Error di kode pengaman hanya masuk log.
