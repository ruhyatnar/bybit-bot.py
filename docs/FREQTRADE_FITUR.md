# Audit fitur Freqtrade 2026.11

Pertanyaan pemilik: apakah semua fungsi dan fitur Freqtrade sudah diimplementasikan? Jawaban singkat:
**tidak, dan sebagian besar memang tidak perlu.** Bot ini spot satu pair dengan pengaman risiko sendiri
(`TradingGuard`/`RiskGuard`), jadi Freqtrade dipakai sebagai mesin order, bukan sebagai paket lengkap.

Diperiksa 30 Des 2026 dari kode terpasang `.venv/lib/python3.13/site-packages/freqtrade/` (versi 2026.11)
dan kode kita. Dokumen ini hanya audit: tidak menilai kualitas strategi dan tidak menjanjikan hasil.
Semua usulan di bawah menjaga atau memperketat batas risiko; tidak ada yang melonggarkannya.

Status: **SUDAH** (ada di kode kita), **SENGAJA TIDAK** (dilarang aturan proyek), **PERLU** (belum ada dan
sebaiknya ada), **TIDAK PERLU** (belum ada dan tidak dibutuhkan).

## Temuan khusus: batas rugi dan stop

1. **`stoploss_on_exchange` tidak didukung untuk spot Bybit di 2026.11.** Kelas `Bybit` untuk spot
   (`exchange/bybit.py:26-43`) tidak mengisi `stoploss_on_exchange`, jadi nilai bawaan `False` berlaku
   (`exchange/exchange.py:134`). Hanya `_ft_has_futures` yang mengaktifkannya (`bybit.py:44-50`). Jika
   config menyalakannya, Freqtrade menolak start dengan `ConfigurationError` (`exchange.py:895-898`), dan
   `stoploss_adjust` melempar `OperationalException` (`exchange.py:1602-1603`). Kita sudah mematikannya
   (`src/bot_engine/ftconfig.py:54`). Akibatnya stop (`custom_stoploss` di
   `src/bot_engine/strategy.py:428`) hanya berjalan **selama bot hidup**: kejadian 29 Des 2026 (VVV/USDT
   di bawah stop saat bot mati, `docs/DEMO_LOG.md`). Ini sudah tercatat sebagai prasyarat Fase 4.
2. **Protections `StoplossGuard`, `MaxDrawdown`, dan `CooldownPeriod` sudah dipasang (30 Des 2026)** di `src/bot_engine/protections.py`, lewat atribut `protections` di `GuardedSpotStrategy`. `LowProfitPairs` tidak dipakai (lihat tabel).
   Sebelumnya atribut `protections` strategi kosong (`strategy/interface.py:131`). Batas rugi harian 2%, total 10%, dan kill switch dijalankan `RiskGuard`
   (`src/bot_core/risk.py`) lewat `custom_stake_amount` dan `confirm_trade_entry`. Protections hanya
   menahan entry (membuat kunci pair/global); tidak menjual posisi terbuka.
3. Perlindungan yang berlaku saat bot mati hanya bisa dari sisi bursa atau manusia (lihat usulan 1 dan 2
   di daftar plan). Order TP/SL buatan sendiri di bursa sudah ditolak di `docs/BUILD_PLAN.md` Fase 4
   (bisa bentrok dengan Freqtrade).
4. Edge dihapus dari Freqtrade (`commands/optimize_commands.py:165-174`: "removed in 2025.6").

## Ringkasan jumlah per status

Dihitung dari baris tabel di bawah (satu baris = satu fitur atau kelompok kecil).

| Status | Jumlah |
|---|---|
| SUDAH | 34 |
| SENGAJA TIDAK | 7 |
| BELUM, PERLU | 2 |
| BELUM, TIDAK PERLU | 29 |
| Total | 72 |

## Order dan stop

| Fitur | Status | Keterangan |
|---|---|---|
| `stoploss` (statis) | SUDAH | `strategy.py:53` (-0,15 cadangan jika `custom_stoploss` gagal) |
| `custom_stoploss` | SUDAH | `strategy.py:428`, stop di harga terendah N lilin; ukuran posisi dihitung dari jarak stop ini |
| `stoploss_on_exchange` | BELUM, TIDAK PERLU (tidak bisa) | Tidak didukung untuk spot Bybit 2026.11 (lihat temuan 1); `ftconfig.py:54` mati. Celah bot mati dibahas di usulan 1-2 |
| Trailing stop | BELUM, TIDAK PERLU | Stop sengaja tetap di titik masuk; mengubahnya mengubah ukuran risiko yang sudah dihitung |
| `minimal_roi` | SUDAH | `strategy.py:50`, `{"0": 100}` praktis mati; keluar lewat sinyal/stop/kill |
| `custom_exit` | SUDAH | `strategy.py:417`: alasan `kill_switch` dan `planned_exit` |
| `exit_signal` | SUDAH | `strategy.py:55`; sinyal di `bot_core.signals` |
| Emergency exit | SUDAH | `ftconfig.py:51` tipe `market`; dipakai Freqtrade saat order stop/exit gagal |
| Force exit (`force_exit`) | SUDAH | `ftconfig.py:52` tipe `market`; jual paksa lewat Telegram tetap bisa (hanya keluar) |
| Force entry | SENGAJA TIDAK | CLAUDE.md aturan 5; `force_entry_enable: False`, ditolak `guard.assert_run_allowed` |
| `unfilledtimeout` | BELUM, TIDAK PERLU | Semua order market; order market terisi langsung |
| `check_entry_timeout`/`check_exit_timeout` | BELUM, TIDAK PERLU | Alasan sama |
| `adjust_entry_price`/`adjust_order_price` | BELUM, TIDAK PERLU | Hanya untuk order limit |
| `order_time_in_force` | BELUM, TIDAK PERLU | Market order; bawaan GTC |
| Entry/exit pricing | SUDAH | `ftconfig.py:31`: `price_side other`, order book teratas |
| Order book | SUDAH | `use_order_book True`, `order_book_top 1` (`ftconfig.py:31`) |
| Order limit untuk entry/exit | BELUM, TIDAK PERLU | Market dipilih agar pasti terisi; biaya taker 0,1% sudah dihitung |
| `cancel_open_orders_on_exit` | SUDAH | `ftconfig.py:64` |
| Pemeriksa order orphan | SUDAH (buatan sendiri) | `strategy.py:258` `_check_orphans`, hanya memperingatkan |

## Posisi

| Fitur | Status | Keterangan |
|---|---|---|
| `position_adjustment_enable` / `adjust_trade_position` | SENGAJA TIDAK | CLAUDE.md aturan 5 (tidak ada tambah posisi); `ftconfig.py:45`, ditolak `guard.py` |
| Partial exit | SENGAJA TIDAK | Bagian dari penyesuaian posisi (aturan 5) |
| `max_open_trades` | SUDAH | `ftconfig.py:40`; harus sama dengan `max_open_positions` (`guard.assert_run_allowed`) |
| `stake_amount: "unlimited"` | BELUM, TIDAK PERLU | Ukuran dari `RiskGuard`; `stake_amount: 10` hanya cadangan |
| `tradable_balance_ratio` | BELUM, TIDAK PERLU | Modal dibatasi `available_capital` |
| `available_capital` | SUDAH | `ftconfig.py:74` (demo/live); simulasi pakai `dry_run_wallet` |
| `custom_stake_amount` | SUDAH | `strategy.py:351`; gagal tertutup (0 jika error) |
| Edge | BELUM, TIDAK PERLU (dihapus) | Dihapus Freqtrade 2025.6 |

## Pairlists dan filter

| Fitur | Status | Keterangan |
|---|---|---|
| `StaticPairList` | SUDAH | `bot_core/pairs.py`, satu pair; live hanya ini |
| `VolumePairList`, `AgeFilter`, `SpreadFilter`, `PercentChangePairList`, `PairInformationFilter`, blacklist | SUDAH (hanya demo) | `pairs.py`, mode `trending`; ditolak di live dan backtest |
| `PerformanceFilter`, `PriceFilter`, `PrecisionFilter`, `RangeStabilityFilter`, `VolatilityFilter`, `OffsetFilter`, `ShuffleFilter`, `FullTradesFilter`, `DelistFilter` | BELUM, TIDAK PERLU | Satu pair tetap; daftar di live harus sama persis dengan config (`guard.py`) |
| `MarketCapPairList`, `RemotePairList`, `ProducerPairList`, `CrossMarketPairList` | BELUM, TIDAK PERLU | Memakai sumber luar; live dikunci satu pair |

## Protections

| Fitur | Status | Keterangan |
|---|---|---|
| `StoplossGuard` | SUDAH | `src/bot_engine/protections.py`: 2 stop dalam 24 candle mengunci entry semua pair selama 12 candle |
| `MaxDrawdown` | SUDAH | `protections.py`: drawdown 5% dalam 72 candle mengunci entry 24 candle; lapisan kedua di luar `RiskGuard` |
| `CooldownPeriod` | SUDAH | `protections.py`: jeda 1 candle per pair setelah keluar |
| `LowProfitPairs` | BELUM, TIDAK PERLU | Hanya satu pair; menilai kualitas pair, bukan batas rugi |
| Batas rugi harian dan total, kill switch | SUDAH (buatan sendiri) | `risk.py`, `guard.TradingGuard.tick/stake`, file KILL |

## Callback strategi

| Fitur | Status | Keterangan |
|---|---|---|
| `bot_start` | BELUM, TIDAK PERLU | Pemeriksaan awal sudah di `__init__` (`assert_run_allowed`) |
| `bot_loop_start` | SUDAH | `strategy.py:250`: tick risiko, jurnal, pemeriksa orphan |
| `confirm_trade_entry` | SUDAH | `strategy.py:411`: tolak jika guard belum siap, kill aktif, atau bukan long |
| `confirm_trade_exit` | BELUM, TIDAK PERLU | Keluar tidak boleh diblokir |
| `order_filled` | BELUM, TIDAK PERLU | Pencatatan sudah lewat jurnal SQLite Freqtrade |
| `custom_entry_price`/`custom_exit_price` | BELUM, TIDAK PERLU | Market order |
| `leverage` | SENGAJA TIDAK | CLAUDE.md aturan 5 (spot saja) |
| Informative pairs | BELUM, TIDAK PERLU | Strategi satu pair, satu timeframe |
| `startup_candle_count` | SUDAH | `strategy.py:92`, dari `warmup_candles()` |
| `process_only_new_candles` | SUDAH | `strategy.py:57` |
| `ignore_buying_expired_candle_after` | SUDAH | `BreakoutSpot.py` (900 detik); `EmaCrossSpot` ditutup `max_age_s` di `guard.stake` |
| `custom_roi` | BELUM, TIDAK PERLU | ROI dimatikan |
| `custom_data` | BELUM, TIDAK PERLU | Keadaan disimpan di `bot_core.state` |

## Backtesting dan analisis

| Fitur | Status | Keterangan |
|---|---|---|
| `backtesting` | SUDAH | `cli.py:101` `bot backtest`; ada backtest sederhana `bot_core.backtest` yang dicocokkan (`docs/FASE1.md`) |
| `hyperopt` | BELUM, TIDAK PERLU | Pencarian parameter lewat lab riset (`docs/RISET.md`); data uji akhir sudah terpakai |
| `lookahead-analysis` | BELUM, PERLU | Usulan 7: pemeriksa bias melihat ke depan untuk strategi buatan sendiri |
| `recursive-analysis` | BELUM, PERLU | Usulan 7 (digabung): sensitivitas pada `startup_candle_count` |
| `plot-dataframe`, `plot-profit` | BELUM, TIDAK PERLU | Dashboard `bot-web` punya grafik sendiri |
| `edge` | BELUM, TIDAK PERLU (dihapus) | Lihat temuan 4 |
| `show-trades` | BELUM, TIDAK PERLU | `bot status` dan halaman Trade membaca jurnal (`bot_core.journal`) |
| `analysis` (entry/exit) | BELUM, TIDAK PERLU | Tidak dibutuhkan untuk strategi sederhana |

## FreqAI

| Fitur | Status | Keterangan |
|---|---|---|
| FreqAI | BELUM, TIDAK PERLU | Dicoret di `docs/BUILD_PLAN.md`: butuh RAM besar (VPS 1,9 GB); model bayangan LightGBM ada di `bot_core.model` |

## Data

| Fitur | Status | Keterangan |
|---|---|---|
| `download-data` | SUDAH | `cli.py:92` `bot download` |
| `list-data`, `convert-data`, `convert-trade-data` | BELUM, TIDAK PERLU | Tidak ada kebutuhan format lain |
| Dataprovider | SUDAH | `strategy.py` memakai `self.dp.get_analyzed_dataframe` dan `dp.ticker` |
| Unduh riset (CSV) | SUDAH (buatan sendiri) | `research/fetch_klines.py` |

## RPC

| Fitur | Status | Keterangan |
|---|---|---|
| Telegram | SUDAH (opsional) | `ftconfig.py:78`, aktif jika token dan chat diisi; laba/rugi belum dipotong pajak di demo/live |
| REST API / FreqUI | SENGAJA TIDAK | `ftconfig.py:75`: satu-satunya tampilan adalah `bot-web` (CLAUDE.md) |
| Webhook | BELUM, TIDAK PERLU | Peringatan lewat `bot watch` dan Telegram |
| Discord, `external_message_consumer` | BELUM, TIDAK PERLU | Tidak dipakai |

## Dry-run, live, futures, multi-bursa

| Fitur | Status | Keterangan |
|---|---|---|
| Dry-run | SUDAH | `Mode.DRYRUN`, pajak masuk ke `fee` (`costs.freqtrade_fee`) |
| Demo trading Bybit | SUDAH | `exchange.demo_trading`; Bybit `supports_demo_trading` (`bybit.py:42`) |
| Live | SUDAH (terkunci) | Butuh `mode = "live"` + `LIVE_TRADING_ENABLED=true` + kunci; keputusan pemilik |
| Futures, margin, leverage | SENGAJA TIDAK | CLAUDE.md aturan 5; `guard.py` menolak selain spot |
| Multi-bursa | SENGAJA TIDAK | `guard.py`: bursa harus `bybit` |
| `bot_name`, `db_url` per mode | SUDAH | `ftconfig.py:33,67` |

## Usulan plan (urut prioritas)

Status 30 Des 2026: usulan 3, 4, dan 5 sudah dipasang (`src/bot_engine/protections.py`, tes di `tests/test_engine.py`). Usulan 6: tes nilai terkunci dan pengecekan di `bot_start` sudah ada; `assert_run_allowed` tidak menerima strategi, dan ftconfig tidak memuat protections. Usulan 1 sudah ditulis sebagai prosedur manual di `docs/OPERASI.md`. Usulan 2 (Telegram), 7, dan 8 belum.

Tidak ada yang mengubah nilai di `config/bot.example.toml` atau validasi `bot_core.config`.

1. **Prosedur dan alat menutup posisi saat bot mati** (menyangkut temuan 1). Dokumen langkah manual di
   Bybit serta pengingat Telegram. Risiko: tidak ada pada kode. **Keputusan pemilik:** apakah prosedur manual
   cukup, atau perlu jadwal pengecekan tambahan.
2. **Peringatan "posisi terbuka sementara bot mati"** di `bot_engine/watch.py`: bandingkan harga publik
   dengan stop tersimpan (`state`) dan kirim Telegram. Hanya membaca, tidak menjual. Risiko rendah.
   **Keputusan pemilik:** apakah mau; butuh Telegram terisi.
3. **Protection `StoplossGuard`** lewat atribut `protections` di `GuardedSpotStrategy` (misalnya kunci entry
   setelah 2 stop dalam lookback tertentu). Hanya menahan entry. Risiko: entry lebih jarang (memperketat).
   **Keputusan pemilik:** angka `trade_limit`, `lookback_period`, `stop_duration`; tambah tes dan cek di
   backtest bahwa jumlah trade tidak berubah tak terduga.
4. **Protection `MaxDrawdown`** sebagai lapisan kedua di bawah `max_total_drawdown`. Harus lebih ketat dari
   2% harian/10% total (tidak boleh melonggarkan). **Keputusan pemilik:** ambangnya.
5. **Protection `CooldownPeriod`** (misalnya 1-2 lilin setelah keluar). **Keputusan pemilik:** lama jeda.
6. **Pastikan protections ikut di tes `assert_run_allowed` dan `ftconfig`** supaya tidak bisa dimatikan diam-diam
   (tambahan kecil setelah 3-5).
7. **`lookahead-analysis` dan `recursive-analysis`** sekali jalan untuk `EmaCrossSpot` dan `BreakoutSpot`,
   hasil dicatat di `docs/FASE1.md`. Tanpa perubahan kode trading. Butuh RAM; jalankan saat bot tidak
   sibuk.
8. Kaji ulang saat Freqtrade menaikkan versi: apakah `stoploss_on_exchange` untuk spot Bybit sudah didukung
   (cek `bybit.py` `_ft_has`). Jika ya, nyalakan hanya setelah uji demo dan keputusan pemilik; ini menambah
   proteksi, tetapi harus dites bersama `custom_stoploss` yang berubah-ubah.

Catatan: Protections Freqtrade hanya menahan entry baru. Tidak satu pun usulan di atas bisa menjual posisi
yang sudah terbuka ketika bot mati; satu-satunya jalan untuk itu adalah sisi bursa (belum didukung untuk
spot) atau tindakan manual.
