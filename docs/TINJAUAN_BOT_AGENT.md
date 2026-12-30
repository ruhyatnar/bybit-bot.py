# Tinjauan `bot-agent` (30 Des 2026)

Tinjauan ini memeriksa alur kode `bot-agent`, bukan kualitas strategi. Tidak ada agen LLM yang dijalankan untuk
tinjauan ini. Uji nyata satu kali (Fase A) sudah dilakukan dan dicatat di `docs/RISET.md`.

## Ruang lingkup

- Hanya tinjauan kode dan alur.
- Tidak menjalankan `bot-agent` atau backtest pada pair mana pun, termasuk pair USDT lain.
- Alasannya: `docs/RISET.md` menyatakan seluruh rentang data 28 Des 2024 sampai 28 Des 2026 sudah terpakai.
  Menguji strategi baru di data itu hanya memilih hasil dari data yang sudah terlihat.

## (a) Penjagaan data uji akhir

- `src/bot_core/backtest.py`: `split_holdout(df, holdout=0.2)` memotong berdasarkan rasio baris, yaitu
  `int(len(df) * 0.8)`.
- `src/bot_agent/agent.py` (sekitar baris 108 sampai 109): `visible, _ = backtest.split_holdout(candles)` dipanggil
  sebelum agen dibuat. Agen hanya menerima bagian `visible`.
- Celah 1 (**sudah ditutup**): batas dulu dihitung dari jumlah baris. Sekarang `split_by_date(df, cutoff)` di
  `backtest.py` memisahkan menurut waktu buka lilin dan menolak `cutoff` tanpa timezone UTC.
- Celah 2 (**sudah ditutup**): `agent.py` memakai `HOLDOUT_START = datetime(2025, 11, 23, tzinfo=UTC)`, yaitu
  awal uji akhir di `RISET.md` (23 Nov 2025 sampai 28 Des 2026). Agen hanya melihat lilin dengan waktu buka
  sebelum 23 Nov 2025 00:00 UTC; lilin tepat pada batas termasuk bagian uji akhir. Jika tidak ada lilin sebelum
  batas, `make_lab` melempar `ValueError` dan `bot-agent` keluar dengan kode 2 (tidak pernah memakai semua data).
  `split_holdout` (rasio baris) tetap ada untuk `research/` dan tes lama.
- Celah 3: tidak ada pemeriksaan ulang di sisi agen. Penjagaan hanya di satu tempat.

## (b) Batas percobaan dan permintaan

- `MAX_TRIALS = 8` (baris 34). Pengecekan di baris 82 dan 101 menghentikan percobaan setelah 8.
- `LIMITS = UsageLimits(request_limit=MAX_TRIALS + 4)` (baris 35), yaitu 12 permintaan model per run.
- Batas ini ada di kode. Ia tidak mencegah pemakaian kuota berulang karena pemanggilan manual yang diulang.

## (c) Lingkungan dan direktori kerja

- `scrub_env()` (baris 113 sampai 117) menghapus variabel yang berawalan `SECRET_PREFIXES` sebelum agen berjalan.
- Provider `claude-agent` memakai `cwd=empty_dir` (baris 139), yaitu folder kosong, bukan root proyek.
- Batas yang belum tertutup: proses `claude` berjalan sebagai user OS yang sama dan bisa membaca berkas milik user
  tersebut. Isolasi tingkat OS belum ada.

## (d) Kuota dan syarat pemakaian

- Login: `claude.ai` dengan langganan Pro. Masa berlaku login sampai 22 Jan 2027 menurut `claude auth status`.
- Syarat Anthropic: langganan hanya untuk pemakaian pribadi dan manual. Jangan dijadwalkan dan jangan dibagikan.
- Setiap run memakai kuota Pro.

## (e) Temuan Fase A (log `/tmp/bot_agent_faseA.log`)

- 8 percobaan, semuanya rugi setelah biaya dan pajak: EMA dari -9,56% sampai -10,01%, Breakout dari -2,25%
  sampai -10,16%.
- Kode keluar tidak tercatat. Log tidak memuat pesan `GAGAL` atau error.
- Semua percobaan memakai data yang sudah terlihat di Putaran 1. Hasilnya **tidak dihitung sebagai bukti strategi**.
- Pemilihan "terbaik" di log (Breakout 200/100) dipilih dari 8 percobaan, sehingga tidak bisa dipercaya sebagai
  keunggulan.

## (f) Yang tidak bisa dibuktikan tinjauan ini

- Kualitas strategi, dan apakah agen menemukan keunggulan nyata.
- Bahwa agen tidak overfit. Tinjauan ini tidak menguji hasil di luar sampel.
- Bahwa kode bekerja benar pada data baru. Tes offline memakai model tiruan.

## Pilihan untuk pemilik

1. **Tunda** sampai ada data yang belum terpakai, misalnya data setelah 28 Des 2026, atau sampai 25 Jan 2027
   sesuai `docs/RISET_RIG.md`.
2. **Tinjauan kode saja**, tanpa menjalankan agen pada data apa pun.

Tinjauan ini tidak merekomendasikan strategi apa pun.

## Lampiran: CSV yang ada di VPS (diperiksa 30 Des 2026)

| File | Interval | Lilin | Rentang (UTC) |
| --- | --- | ---: | --- |
| `data/BTCUSDT_1d.csv` | 1d | 1.999 | 8 Jul 2021 sampai 27 Des 2026 |
| `data/BTCUSDT_4h.csv` | 4h | 11.999 | 7 Jul 2021 08:00 sampai 28 Des 2026 00:00 |
| `data/BTCUSDT_1h_5th.csv` | 1h | 43.799 | 29 Des 2021 07:00 sampai 28 Des 2026 05:00 |
| `data/BTCUSDT_1h.csv` | 1h | 17.519 | 28 Des 2024 07:00 sampai 28 Des 2026 05:00 |

- Semua lilin rapi: tanpa celah dan tanpa duplikat.
- Hanya ada CSV BTCUSDT. File ETHUSDT yang disebut di `docs/RISET.md` (Putaran 3) tidak ditemukan.
- Jam awal dan akhir `BTCUSDT_1h.csv` (07:00 dan 05:00 UTC) berbeda 10 jam dari tabel Putaran 3 di `docs/RISET.md`
  (17:00 dan 15:00 UTC). Penyebabnya belum diselidiki.
- Salinan `user_data/BTCUSDT_1h.csv` dan potongan `user_data/BTCUSDT_1h_80pct.csv` dihapus pada 30 Des 2026.
  `bot-agent` memakai `data/BTCUSDT_1h.csv` dan memotong data sejak 23 Nov 2025 sendiri lewat `split_by_date`.
