# Prompt untuk Claude Code

Buka terminal di folder proyek, jalankan `claude`, lalu tempel prompt fase yang sedang dikerjakan.
Claude Code membaca `CLAUDE.md` secara otomatis. Mulai sesi baru untuk tiap fase.

## Mulai: periksa kerangka

```
Baca CLAUDE.md, docs/ARCHITECTURE.md, dan docs/BUILD_PLAN.md. Jalankan uv sync, uv run pytest,
uv run ruff check . dan uv run mypy. Laporkan hasilnya dalam bahasa Indonesia, dan sebutkan
dependensi yang belum terpasang di komputer ini menurut docs/DEPENDENCIES.md. Jangan mengubah
kode dulu.
```

## Fase 1

```
Kerjakan Fase 1 di docs/BUILD_PLAN.md. Jalankan uv run bot download dan uv run bot backtest dulu,
lalu jelaskan hasil strategi contoh setelah biaya dan pajak penjualan. Setelah itu tanyakan ide
strategi saya, buat rencana singkat, dan tulis tes sebelum kode. Rumus sinyal harus di
bot_core/signals.py. Setiap entry tetap lewat TradingGuard. Jangan menyentuh mode live.
```

## Fase 2

```
Kerjakan Fase 2 di docs/BUILD_PLAN.md. Mulai dari dashboard bot-web: login, grafik Lightweight Charts,
laba/rugi setelah pajak, dan tombol kill switch yang minta konfirmasi. Dashboard hanya mendengar di
127.0.0.1. Setelah itu siapkan layanan yang restart otomatis dan peringatan jika detak jantung bot
berhenti. Semua kunci dari .env, jangan dari kode, dan jangan membuka file .env.
```

## Fase 3

```
Kerjakan Fase 3 di docs/BUILD_PLAN.md. Pindahkan perhitungan fitur ke bot_core, lalu perluas
research/train_example.py dengan Optuna, batas 50 percobaan, dan catatan semua percobaan. Tambahkan
tes bahwa fitur di strategi live sama dengan fitur di lab. Agen di bot_agent hanya boleh memanggil
backtest dan tidak boleh melihat 20% data terakhir.
```

## Kapan pun ada error

```
Tes ini gagal: <tempel output>. Cari penyebabnya dulu dan jelaskan, baru perbaiki. Jangan
mematikan tes atau melemahkan aturan risiko untuk membuatnya lolos.
```
