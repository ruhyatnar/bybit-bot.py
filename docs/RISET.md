# Catatan riset strategi

Semua angka sudah dipotong biaya 0,1% per order dan pajak penjualan 1%. Modal simulasi 1.000 USDT dengan risiko
0,5% per trade. Hasil masa lalu tidak menjamin hasil berikutnya.

**Catatan 30 Des 2026 (malam):** `bot_core.backtest.simulate` tidak lagi berhenti di batas rugi total (hanya dicatat di
`Report.total_loss_reached`), karena kapan batas itu menyala bergantung pada tanggal mulai. Tabel di bawah dihitung sebelum
perubahan ini dan tidak dihitung ulang; yang terpengaruh hanya run yang melewati batas rugi total 10%. Lihat `docs/FASE1.md`.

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

## Agen riset `bot-agent` (29 Des 2026)

Penyedia default `claude-agent` memakai login Claude Pro pemilik lewat Claude Code resmi (`claude auth login`).
Kode proyek tidak membaca atau menyimpan kredensial Claude. Kunci API Anthropic tetap tersedia lewat
`--provider anthropic` (berbayar per pemakaian).

Syarat pemakaian (ketentuan Anthropic, dicek 29 Des 2026 di `code.claude.com/docs/en/legal-and-compliance`):

- Langganan hanya untuk pemakaian pribadi dan manual. Jangan dijadwalkan sebagai layanan 24 jam, dan jangan
  dibagikan ke orang lain. Produk untuk pengguna lain harus memakai kunci API.
- Anthropic tidak menyebut Pydantic AI secara khusus, dan bisa menindak pelanggaran tanpa pemberitahuan. Kesimpulan
  kepatuhan ini berasal dari aturan umum, bukan dari pernyataan khusus.

Pengaman yang sudah ada:

- `scrub_env()` menghapus `BYBIT_*`, `TELEGRAM_*`, `WEB_*`, dan `FREQUI_*` dari lingkungan sebelum agen berjalan,
  karena SDK mewarisi seluruh lingkungan ke proses `claude`.
- `cwd` diarahkan ke folder kosong sementara, bukan root proyek yang berisi `.env` dan data.
- Provider mengosongkan `ANTHROPIC_API_KEY` dan variabel API atau cloud lain, sehingga tidak tertagih API tanpa sengaja.
- Tool bawaan Claude Code dan MCP milik pengguna dimatikan oleh pydantic-ai. Hanya dua alat backtest yang tersedia.
- Claude Code yang terpasang 2.1.358, di atas minimum 2.1.248.
- Batas: proses `claude` tetap berjalan sebagai user OS yang sama. Isolasi tingkat OS belum ada.

Perilaku yang perlu diketahui:

- `temperature`, `top_p`, `timeout`, dan sejenisnya diabaikan. `max_tokens` tetap berlaku.
- Setiap run memakai kuota Pro. Batas percobaan (`MAX_TRIALS` 8) dan `request_limit` tetap berlaku.
- Laporan berupa teks biasa, bukan output terstruktur.

Status verifikasi:

- Tes offline dengan model tiruan: `tests/test_agent.py` 11 lulus; suite penuh 308 lulus. `ruff format`,
  `ruff check`, dan `mypy` bersih.
- Tanpa kuota: tanpa login, `bot-agent` keluar dengan kode 1 dan pesan petunjuk `claude auth login`. Error itu
  terpetakan sebagai `ModelAPIError`.
- **Uji nyata 30 Des 2026:** dengan login Pro, laporan keluar tanpa error, kode keluar tidak tercatat. Lihat langkah berikutnya poin 1.
  Model `claude-sonnet-5-5` tampaknya diterima.

Cara menjalankan (manual, sesekali):

```bash
claude auth login
uv run bot-agent                                            # claude-agent, CSV default data/BTCUSDT_1h.csv
uv run bot-agent data/BTCUSDT_1h.csv --provider anthropic   # API berbayar
```

CSV dibuat oleh `research/fetch_klines.py` (default `data/BTCUSDT_1h.csv`), sama dengan `train_example.py`.

Langkah berikutnya:

1. Uji nyata satu kali dengan login Pro, setelah pemilik menyetujui pemakaian kuota. **Sudah dijalankan 30 Des 2026**
   (`uv run bot-agent user_data/BTCUSDT_1h.csv`, login claude.ai Pro, Claude Code 2.1.358). Laporan lengkap keluar:
   8 percobaan (batas `MAX_TRIALS`), semuanya rugi setelah biaya dan pajak (-2,25% sampai -10,16%). Kode keluar
   **tidak tercatat**, sehingga poin ini belum ditandai selesai. Data yang dipakai sudah terpakai di Putaran 1,
   jadi 8 hasil itu tidak dihitung sebagai bukti strategi.
2. ~~Pindahkan argumen default CSV ke `user_data/`~~ — **dibatalkan pemilik 30 Des 2026.** Default tetap
   `data/BTCUSDT_1h.csv`, sama dengan `fetch_klines.py` dan `train_example.py`; salinan di `user_data/` dihapus.
3. Tinjauan `bot-agent` pada 80% data tertua (item di `docs/BUILD_PLAN.md`). Fase 3 tetap ditunda sampai minimal
   25 Jan 2027 (`docs/RISET_RIG.md`).

## Untuk riset berikutnya

- Data sampai 28 Des 2026 sudah terpakai. Dua aturan lain yang lolos di atas tidak boleh "diuji akhir" di data yang sama.
  Ide baru dinilai dengan data setelah tanggal itu, misalnya lewat demo.
- **Izin pemilik (30 Des 2026):** uji strategi pada pair USDT lain selain BTCUSDT diizinkan. Ketentuannya:
  - Hasilnya adalah eksplorasi, bukan bukti. Rentang waktu pair lain sama dengan yang sudah terpakai, jadi tidak boleh
    dipakai sebagai "uji akhir" atau sebagai bukti kelayakan strategi.
  - Hipotesis dan parameter ditulis di sini sebelum dijalankan.
  - Semua percobaan dicatat, termasuk yang rugi. Pemilihan "yang terbaik" dari banyak percobaan tidak dihitung sebagai hasil.
  - Aturan untuk BTCUSDT di atas tidak berubah.
- Sebagian periode uji akhir putaran 2 sudah terlihat di putaran 1, jadi uji itu tidak sepenuhnya buta.
- Biaya bolak-balik 1,2% membuat strategi yang sering trading sulit bertahan.

## Daftar hipotesis (uji maju)

Didaftarkan 30 Des 2026, sebelum ada data yang dipakai untuk menilainya. Berkas pendaftaran:
`research/prereg/fase3-uji-maju.json` (beku, jangan diubah; `research/forward_test.py` menolak berkas
yang SHA-256-nya beda dari tabel ini). Pasar BTCUSDT. Rentang uji 31 Des 2026 00:00 UTC sampai 31 Mar 2027
23:59 UTC; lilin sebelum 31 Des hanya pemanasan indikator dan hanya entry sesudahnya yang dihitung. Biaya 0,1%
per order dan pajak penjualan 1% (`risk.sell_tax_rate`) ikut dihitung; modal 1.000 USDT, risiko 0,5% per trade.

| Id | Hipotesis | Aturan dan parameter | Daftar | Rentang uji | Penilaian paling cepat | SHA-256 berkas | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1 | EMA 20/100 di 4 jam | `ema_cross`, EMA cepat 20, lambat 100, stop 10 lilin | 30 Des 2026 | 31 Des 2026 sampai 31 Mar 2027 | 1 Apr 2027 | `bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3` | menunggu data |
| H2 | Breakout harian 20/10 | `breakout`, beli di atas tertinggi 20 lilin, jual di bawah terendah 10 lilin, 1 hari | 30 Des 2026 | 31 Des 2026 sampai 31 Mar 2027 | 1 Apr 2027 | `bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3` | menunggu data |
| H3 | BreakoutSpot 4 jam 100/50 | `breakout`, beli di atas tertinggi 100 lilin, jual di bawah terendah 50 lilin, 4 jam | 30 Des 2026 | 31 Des 2026 sampai 31 Mar 2027 | 1 Apr 2027 | `bb0516afa0414dbb9fee022f9cccf82bfa7aae9a4f5b40dad86e276594ef1ec3` | menunggu data |

Ketentuan:

- Uji ini dilakukan **sekali**, setelah 1 Apr 2027. Hasil final kedua untuk pendaftaran yang sama ditolak oleh skrip.
  Sebelum itu skrip hanya mencetak hasil sementara bertanda "BELUM FINAL"; hasil sementara tidak ditulis ke `data/forward_log.jsonl` (keputusan 30 Des 2026).
- Memilih yang terbaik dari ketiga kandidat tidak dihitung sebagai bukti. Ketiganya dilaporkan apa adanya.
- Jalankan: `.venv/bin/python research/forward_test.py --prereg research/prereg/fase3-uji-maju.json --csv data/BTCUSDT_4h.csv data/BTCUSDT_1d.csv`.
- Hasil masa lalu tidak menjamin hasil berikutnya.

## Keputusan 30 Des 2026: log uji maju hanya berisi hasil final

Pemilik memutuskan bahwa `data/forward_log.jsonl` hanya boleh berisi hasil final. Jika data belum
mencapai `eval_end_utc`, belum melewati `earliest_assessment_utc`, atau belum semua hipotesis final,
`research/forward_test.py` tetap mencetak hasilnya di layar dengan penanda jelas `BELUM FINAL` dan
tidak menulis baris apa pun ke `data/forward_log.jsonl`. Hanya jalan final yang menambahkan tepat
satu baris ke log tersebut. Alasannya: log uji maju tidak tercemar hasil sementara, sedangkan hasil
sementara tetap terlihat di layar saat dipantau.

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

## Biaya bolak-balik dan pajak

Keputusan pemilik (30 Des 2026):

- Perencanaan dan semua angka resmi memakai `sell_tax_rate` **1%** (PPh final platform luar negeri). Tarif **0,21%**
  (platform berizin) hanya sensitivitas; `bot compare` menampilkan keduanya.
- Tidak menunggu konsultan pajak. Tarif yang sebenarnya berlaku dan penyetorannya tanggung jawab pemilik; kode hanya
  menghitung biaya sesuai angka di `config/bot.toml`.

Rumus ada di `src/bot_core/costs.py` dan memakai `buy_cost` / `sell_proceeds` yang sama dengan backtest. Biaya
bolak-balik adalah fraksi dari nilai beli untuk satu kali beli lalu jual di harga yang sama: `2 x fee + pajak`.
Impas adalah kenaikan harga yang membuat trade bersih nol: `biaya bolak-balik / (1 - fee - pajak)`.

Biaya 0,1% per order (`fee_rate`):

| Pajak jual | Biaya bolak-balik | Impas (kenaikan harga) |
| --- | --- | --- |
| 1% (perencanaan) | 1,200% | 1,213% |
| 0,21% (sensitivitas) | 0,410% | 0,411% |

### Bobot biaya per tahun

Bobot = trade per tahun x biaya bolak-balik, dengan tiap trade diukur dari nilai belinya sendiri. Ini bukan persen
modal: posisi sungguhan jauh lebih kecil dari modal (rata-rata 55 sampai 60 USDT dari 1.000 untuk `BreakoutSpot`,
`docs/FASE1.md`). Gunanya membandingkan beratnya beban biaya antarstrategi; bukan perkiraan hasil. Hanya jumlah trade
yang sudah tercatat di dokumen yang dipakai, tidak ada evaluasi baru.

Baris 1 sampai 3 memakai tabel Putaran 2 (7 Jul 2021 sampai 22 Nov 2025 = 1.599 hari = 4,38 tahun; jumlah trade
dianggap total empat blok):

| Strategi | Trade tercatat | Trade per tahun | Bobot, pajak 1% | Bobot, pajak 0,21% |
| --- | --- | --- | --- | --- |
| EMA 20/100, 4 jam | 49 | 11,2 | 13,4% | 4,6% |
| Breakout harian 20/10 | 25 | 5,7 | 6,8% | 2,3% |
| `BreakoutSpot` 4 jam, 100/50 | 30 (31 di `bot compare`) | 6,8 | 8,2% | 2,8% |
| `EmaCrossSpot` 1 jam, 4 pair | 147 (varian `EmaFixedSpot`, sinyal sama) | 308 total, 77 per pair | 370% total, 92,5% per pair | 126% total, 31,6% per pair |
| `TrendSpot` 1 jam | belum tercatat | belum tercatat | belum tercatat | belum tercatat |

Catatan:

- `EmaCrossSpot`: 147 trade di BTC, ETH, SOL, XRP pada 1 Jun sampai 22 Nov 2025 (174 hari = 0,477 tahun), dari tabel
  varian di `docs/FASE1.md`. Varian itu dipilih karena tanpa kill switch, jadi jumlahnya tidak terpotong; versi asli
  mencatat 118 trade saat kill switch aktif, lalu 122 trade setelah kill switch rugi-total dilepas di backtest (`e450f6b`). Dua angka lain di dokumen (108 trade dalam 2 tahun, 42 trade dalam 2 tahun)
  terpotong kill switch, sehingga tidak dipakai untuk laju tahunan.
- `BreakoutSpot` di 4 pair pada rentang yang sama: semula 10 trade (terpotong kill switch, sekitar 5,2 per pair per tahun),
  lalu **46 trade** setelah perbaikan backtest tanpa kill switch rugi-total (sekitar 24,1 per pair per tahun pada 5,7 bulan;
  rentang dan jumlah pair berbeda dari baris 3).
- `TrendSpot`: tidak ada backtest dengan jumlah trade di dokumen mana pun. Catatan demo hanya memuat beberapa trade di
  hari-hari awal dengan pair berganti-ganti, itu bukan laju tahunan. Isi setelah ada data demo atau uji maju.
- Beban biaya aturan 1 jam sekitar 7 kali lebih berat per pair (92,5% lawan 13,4% untuk EMA 20/100 4 jam) dan sekitar
  28 kali untuk total 4 pair. Rentang waktunya berbeda, jadi ini gambaran urutan besar, bukan ukuran tepat. Arahnya
  sejalan dengan butir Fase 3 "Fokus jarang trading" di `docs/BUILD_PLAN.md`. Kenaikan harga kotor rata-rata per
  trade harus melewati impas, yaitu 1,213% pada pajak 1%.
