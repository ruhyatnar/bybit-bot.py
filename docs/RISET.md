# Catatan riset strategi

Semua angka sudah dipotong biaya 0,1% per order dan pajak penjualan 1%. Modal simulasi 1.000 USDT dengan risiko
0,5% per trade. Hasil masa lalu tidak menjamin hasil berikutnya.

**Status 28 Des 2026: belum ada strategi yang terbukti layak untuk uang sungguhan.** Demo memakai `TrendSpot`
dengan `pair_mode = "trending"` (sejak 28 Des 2026), tetap hanya untuk menguji alur order.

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

## Putaran 3: data Bybit 1 jam, diunduh 28 Des 2026 (tanpa uji baru)

Diunduh dari endpoint publik Bybit (`research/fetch_klines.py`, 730 hari) ke `user_data/`, yang tidak di-commit:

| Pair | Lilin | Rentang (UTC) | Celah | Duplikat |
| --- | --- | --- | --- | --- |
| BTCUSDT 1 jam | 17.519 | 28 Des 2024 17:00 sampai 28 Des 2026 15:00 | 0 | 0 |
| ETHUSDT 1 jam | 17.519 | 28 Des 2024 17:00 sampai 28 Des 2026 15:00 | 0 | 0 |

Tidak ada aturan baru yang diuji di data ini. Seluruh rentangnya sudah dipakai: Putaran 1 memakai 28 Des 2024
sampai 4 Agu 2026, dan uji akhir memakai 23 Nov 2025 sampai 28 Des 2026. Menguji aturan lain di sini akan memilih
strategi dari data yang sudah terlihat. Data ini hanya disimpan untuk riset yang memang punya data baru, misalnya
data setelah 28 Des 2026 atau demo.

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
| `shadow_p_up` | peluang naik bayangan dari `models/lgbm.txt` pada lilin yang sama; `null` jika model belum ada, ditolak `SignalModel` (fitur/pasar/timeframe tidak cocok), pair bukan pasar latih model, atau perhitungan gagal |

Cara membacanya:

- Ini kumpulan data baru, mulai dari baris pertama yang ditulis bot di demo. Data sampai 28 Des 2026 sudah terpakai.
- Belum ada hasil (untung atau rugi) yang digabungkan ke baris mana pun.
- `allowed` bukan berarti order terisi; cocokkan dengan `data/trades.<mode>.sqlite` untuk itu.
- Freqtrade mencoba lagi tiap beberapa detik, jadi keputusan yang sama untuk pair dan lilin yang sama ditulis sekali
  (bisa terulang setelah restart).
- Sinyal yang tidak pernah sampai ke pengaman tidak tercatat, misalnya saat posisi sudah penuh atau pair terkunci.
  Error di kode pengaman hanya masuk log.
- `shadow_p_up` murni pengamatan: model dimuat sekali saat strategi dibuat, tidak pernah memblokir, dan tidak mengubah
  `allowed` maupun `stake_usdt`. Pada `pair_mode = "trending"`, validasi pasar `SignalModel` tidak dilemahkan: jika
  model dilatih untuk `symbol` di config (misalnya `BTCUSDT`), hanya pair itu yang mendapat skor dan pair lain berisi
  `null`. Karena folder `models/` saat ini kosong, nilai kolom ini di produksi akan `null` sampai pemilik melatih model.
  Batasan: strategi selain `LgbmSpot` hanya memuat `ema_slow * 4` lilin pemanasan, sedangkan fitur model memakai
  `WARMUP` (200 lilin). Jika `ema_slow * 4` lebih kecil, fitur di lilin-lilin awal bisa berbeda dari data latih.

## Jurnal whitelist (`data/pairs.<mode>.jsonl`)

Di demo, dry-run, dan live, daftar whitelist aktif (`current_whitelist()`) ditulis ke `data/pairs.<mode>.jsonl`
saat daftar berubah dibanding baris terakhir yang ditulis proses itu, dan minimal sekali per hari UTC. Backtest tidak
menulis apa pun. Error saat menulis hanya masuk log dan tidak memengaruhi trading. Kolomnya:

| Kolom | Isi |
| --- | --- |
| `ts_ms` | waktu pencatatan (UTC, milidetik) |
| `mode`, `timeframe` | mode bot dan ukuran lilin |
| `pairs` | daftar pair aktif yang sudah diurutkan dan tanpa duplikat |

### Menggabungkan pair untuk backtest Freqtrade

Syarat evaluasi Fase 2 membutuhkan daftar pair statis untuk periode yang sama. Ambil gabungan pair unik dari rentang
tanggal UTC inklusif (tanpa jaringan) dengan:

```bash
uv run python research/pairs_from_journal.py --file data/pairs.demo.jsonl \
    --start 2026-12-28 --end 2027-01-25
```

Skrip mencetak pair dipisahkan spasi (siap diteruskan ke opsi `-p` / `--pairs` Freqtrade).

Opsi CLI di bawah sudah dicek lewat `uv run freqtrade download-data --help` dan
`uv run freqtrade backtesting --help` (Freqtrade 2026.11):

1. Siapkan file konfigurasi dry-run statis terpisah (jangan ubah `config/bot.toml` saat bot demo berjalan;
   `bot backtest` sengaja menolak `pair_mode = "trending"`), dengan `pairlists: [{"method": "StaticPairList"}]`,
   `dry_run: true`, dan `fee` dari `bot_core.costs.freqtrade_fee` agar biaya + pajak penjualan 1% tetap terhitung.
2. Unduh lilin untuk seluruh pair pada rentang itu (batas akhir `--timerange` Freqtrade adalah pukul 00:00 UTC tanggal
   akhir, jadi majukan satu hari agar hari terakhir ikut tercakup):

```bash
PAIRS="$(uv run python research/pairs_from_journal.py --file data/pairs.demo.jsonl \
    --start 2026-12-28 --end 2027-01-25)"
uv run freqtrade download-data -c /path/ke/config-statis.json -t 1h \
    --timerange 20261228-20270126 -p $PAIRS
```

3. Jalankan backtest statis tanpa `--enable-dynamic-pairlist`:

```bash
uv run freqtrade backtesting -c /path/ke/config-statis.json -s TrendSpot -i 1h \
    --timerange 20261228-20270126 --cache none -p $PAIRS
```

Catatan: jika `config/bot.toml` sendiri memakai `pair_mode = "static"`, langkah 3 bisa diganti
`uv run bot backtest -- --timerange 20261228-20270126 --pairs $PAIRS`. `bot backtest` selalu menambah `--timerange`
730 hari terakhir (`--days`), jadi `--timerange` yang diteruskan setelah `--` harus dipakai (opsi terakhir yang menang).
Backtest ini menjalankan **gabungan** semua pair sepanjang seluruh periode, bukan hanya pada hari masing-masing pair masuk daftar trending, jadi hasilnya adalah
pendekatan untuk pembanding — bukan putaran ulang persis dari filter dinamis.
