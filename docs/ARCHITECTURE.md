# Arsitektur

Riset (ML dan AI agent) terpisah dari jalur live. Hanya Freqtrade yang mengirim order, dan setiap entry
harus lolos `TradingGuard`.

```
Bybit V5 (api-demo.bybit.com untuk demo, api.bybit.com untuk live)
   │  WebSocket + REST lewat CCXT: lilin, harga, saldo, order
   ▼
Freqtrade (proses `bot run`)
   ├─ pasar: `symbol` di bot.toml, atau pair trending (bot_core.pairs, hanya demo)
   ├─ lilin yang sudah tutup → EmaCrossSpot/BreakoutSpot/TrendSpot (bot_core.signals) atau LgbmSpot (models/)
   ├─ sinyal beli → TradingGuard: kill switch, rugi harian, data basi, ukuran posisi → order
   ├─ stop dan keluar dijaga bot tiap ±5 detik
   └─ SQLite: order dan trade          data/state.<mode>.json: batas rugi, kill switch, detak jantung
          │                            data/chart.<mode>.json: lilin berjalan live (throttle 5 detik)
          │                            data/pairs.<mode>.jsonl & signals.<mode>.jsonl: jurnal pengamatan
          │                                        │
          ├──────────────► bot-web (FastAPI 5 halaman, login, SSE /api/events) ◄──────┘
          └──────────────► Telegram (bawaan Freqtrade, opsional)

research/ dan bot-agent: data historis saja, tanpa kunci Bybit → models/lgbm.txt
```

## Lapisan dan pilihan

| Lapisan | Pilihan | Alasan | Alternatif |
| --- | --- | --- | --- |
| Engine, backtest, koneksi Bybit | Freqtrade 2026.11 + CCXT 4.5.99 | Rilis stabil tiap bulan, Bybit didukung resmi termasuk demo, sudah ada Telegram, SQLite, hyperopt, dan FreqAI | NautilusTrader 2 (Python), setelah versi final keluar |
| Risiko | `bot_core.risk` + `bot_engine.guard` | Aturan terpisah dari strategi dan diuji sendiri | Protections bawaan Freqtrade sebagai lapisan kedua (`bot_engine.protections`) |
| Data riset | CSV/Feather + pandas | Format yang sama dengan Freqtrade | Polars, DuckDB |
| Data operasional | SQLite (bawaan Freqtrade) | Cukup untuk satu bot, mudah dicadangkan | PostgreSQL |
| ML | LightGBM + scikit-learn + Optuna | Latih dan jalankan di bahasa yang sama, tanpa ekspor ONNX | FreqAI untuk latih ulang otomatis |
| AI agent | Pydantic AI 2.84 + Claude | Pengganti terdekat Rig: alat bertipe, banyak penyedia model, batas pemakaian, model tiruan untuk tes | Anthropic SDK langsung, LangGraph, Claude Agent SDK |
| Web | bot-web (FastAPI, HTML/CSS/JS polos 5 halaman + SSE `/api/events`), satu-satunya tampilan; API web Freqtrade tidak dinyalakan | FastAPI sudah ikut terpasang bersama Freqtrade; tanpa Node/bundler/CDN | React/SvelteKit di atas API yang sama |
| Operasional | systemd atau Docker di satu VPS | Sederhana | Prometheus + Grafana |

### Kenapa bukan NautilusTrader

Versi Rust proyek ini memakai NautilusTrader. Di Python, versi stabilnya (1.231.0) hanya menerima perbaikan
keamanan penting selama masa transisi, dan versi 2 masih release candidate (2.0.0rc12, 26 Des 2026) yang
menurut dokumentasinya belum disarankan untuk modal sungguhan. Kelebihannya nyata: stop bisa dipasang di
bursa untuk spot dan kode backtest persis sama dengan live. Tinjau lagi setelah 2.0.0 final.

Yang lain: **Hummingbot** mendukung Bybit tapi fokusnya market making; **Jesse** butuh plugin berbayar untuk
live; **vectorbt** dan **backtesting.py** hanya untuk riset.

## Batasan yang perlu diketahui

- **Stop dijaga bot, bukan bursa.** Freqtrade belum mendukung stoploss on exchange untuk spot Bybit. Jika
  komputer mati atau internet putus, stop tidak jalan. Karena itu bot sebaiknya di VPS dengan restart otomatis
  dan peringatan jika detak jantung berhenti (`docs/OPERASI.md`).
- **Live satu posisi terbuka; demo dan dryrun boleh sampai 3.** `max_open_positions` 1 sampai 3; lebih dari 1
  ditolak di live (`bot_core.config`). Banyak pasar hanya di demo (pair_mode = trending). Lihat "Aturan pasar".
- **Order orphan hanya diperingatkan.** Freqtrade mencocokkan order yang ada di database saat start dan saat
  saldo kurang untuk exit, dan dengan `cancel_open_orders_on_exit` membatalkan order belum terisi saat berhenti.
  Order di bursa yang tidak pernah tercatat (misalnya terkirim tepat sebelum crash, atau order manual) dicari
  strategi tiap 5 menit pada 24 jam terakhir (`bot_core.orphans`), ditulis ke `data/orphans.<mode>.json`, log,
  dan Telegram. Bot tidak membatalkan atau menjualnya otomatis.
- **Order lewat REST.** Freqtrade 2026.11 memakai WebSocket publik Bybit hanya untuk lilin dan orderbook;
  order, saldo, dan status order lewat REST. CCXT punya `createOrderWs`, tapi Freqtrade tidak memakainya.
- **Satu akun untuk satu bot.** Trade manual di akun yang sama mengacaukan hitungan; pakai sub-akun.
- **Kill switch juga berlaku di backtest.** Jika strategi rugi 10%, backtest berhenti membuka posisi dari situ,
  persis seperti bot sungguhan.

## Aturan pasar

`pair_mode = "static"` (bawaan) hanya memperdagangkan `symbol`. Ini satu-satunya pilihan di dryrun, backtest,
dan live.

`pair_mode = "trending"` hanya diterima bersama `mode = "demo"` dan strategi TrendSpot atau EmaCrossSpot.
LgbmSpot dilatih untuk satu pasar, BreakoutSpot hanya diuji di 4h, dan RandomSpot hanya untuk menguji alur
order. Daftar pair dibuat ulang tiap ±30 menit, berurutan:

1. 30 pair USDT dengan volume 24 jam terbesar, minimal 10 juta USDT.
2. Saham bertoken dibuang (`symbolType` Bybit: `xstocks`, `mstocks`).
3. Umur minimal 30 hari.
4. Selisih bid/ask paling banyak 0,2%.
5. Naik di bawah 25% dalam 24 jam (tanpa batas bawah supaya daftar tidak kosong saat pasar turun; batas
   atas supaya tidak mengejar lonjakan); 8 yang kenaikannya terbesar.

Stablecoin dan token leverage (3L, 3S, 5L, UP, DOWN, dan sejenisnya) ada di `pair_blacklist`. Posisi yang
pairnya keluar dari daftar tetap dianalisis dan dijaga stop serta sinyal keluarnya. Pengaman menolak jalan
jika `pairlists`, daftar pair, atau blacklist di konfigurasi Freqtrade berbeda dari buatan `bot_core.pairs`.
Harga setiap posisi selalu diambil dari pairnya sendiri. Daftar trending tidak bisa di-backtest, jadi tidak
ada angka historis untuk mode ini.

## Aturan risiko (nilai awal di `config/bot.example.toml`)

| Aturan | Nilai | Perilaku |
| --- | --- | --- |
| Modal bot | 1000 USDT | Bot tidak memakai lebih dari ini walau saldo akun lebih besar |
| Risiko per trade | 0,5% | Ukuran posisi dari jarak ke stop, termasuk biaya dua sisi dan pajak |
| Rugi harian | 2% | Tidak membuka posisi baru sampai hari berikutnya (UTC); tetap berlaku setelah restart |
| Rugi total | 10% | Kill switch: tutup posisi dan berhenti sampai pemilik menjalankan `bot resume` |
| Posisi terbuka | 1 | Sinyal baru diabaikan |
| Data basi | > 2 lilin | Tidak membuka posisi |
| Di bawah minimum bursa | — | Entry ditolak, tidak dibulatkan ke atas |
| Biaya | 0,1% per order | Bybit spot non-VIP |
| Pajak penjualan | 1% dari nilai jual | PPh final PMK 50/2025 lewat platform luar negeri (0,21% di platform berizin); disetor sendiri |

## Status hukum (dicatat 26 Des 2026)

Bybit global tidak diawasi OJK. Siaran pers Satgas PASTI SP 11/STPASTI/VI/2026 (OJK, 22 Jun 2026)
menyatakan kegiatan usaha 228 pedagang aset keuangan digital ilegal telah dihentikan, dan lampirannya
"Daftar Entitas PAKD Ilegal (Juni 2026)" mencantumkan Bybit Fintech Limited (bybit.com) di nomor 4.
Yang diawasi OJK adalah Bybit Indonesia (bybit.id), entitas terpisah. Apakah akun dari Indonesia lolos KYC
di Bybit global belum terverifikasi; ini dicek pemilik di Fase 0. Freqtrade belum mendukung Bybit Indonesia.
