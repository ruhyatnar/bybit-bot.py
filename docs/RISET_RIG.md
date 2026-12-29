# Riset Library Rig (`0xPlaygrounds/rig`) dan `rig-bridge` untuk `bot-agent`

Riset ini diperiksa langsung dari repositori `https://github.com/0xPlaygrounds/rig.git` dan lingkungan VPS `tencent-vps` pada 29 Des 2026. Tidak ada kode proyek yang diubah.

## Ringkasan keputusan

**Tetap gunakan Python + Pydantic AI (`src/bot_agent/agent.py`) untuk `bot-agent`.** Fase 3 tetap ditunda sampai minimal 25 Jan 2027 (data historis sampai 28 Des 2026 sudah terpakai untuk uji akhir; lihat `docs/RISET.md`). Migrasi ke `rig` atau `rig-bridge` saat ini menambah risiko keamanan dan beban VPS tanpa manfaat yang sepadan.

## Fakta terverifikasi

### Repositori `0xPlaygrounds/rig`
- Commit `HEAD` saat diperiksa: `be8f903`
- Versi workspace: `0.48.0-rc.3` (pre-1.0; API dapat berubah antar rilis)
- Lisensi: `MIT`
- Versi Rust minimum: `rust-version = "1.97.1"` (`rust-toolchain.toml`)
- Binding Python/PyO3: **tidak ada** di `Cargo.toml`, `crates/*/Cargo.toml`, maupun `plugins/*/Cargo.toml`.

`0xPlaygrounds/rig` adalah satu monorepo yang berisi beberapa komponen berbeda:
1. **Library Rust** (`crates/rig-core`, `crates/rig-agent`, `crates/rig-rmcp`, dll.) untuk membangun aplikasi/agen LLM dalam Rust.
2. **Terminal coding agent** (`crates/rig-harness`, perintah `rig`, mendukung `rig -p` dan `rig --json` berbasis JSONL pada stdin/stdout).
3. **Plugin `rig-bridge`** (`plugins/rig-bridge`, `rig_bridge::BridgePlugin`, bawaan mati): memakai CLI agen lain (`claude`, `grok`, `agy`, `codex`, `muse`, `copilot`) sebagai *provider inferensi* menggunakan login langganan masing-masing tanpa meneruskan API key (`ANTHROPIC_API_KEY`, dll.). Rig memegang percakapan dan alat lewat MCP loopback (Codex memakai dynamic tools).
4. **Plugin `rig-mcp-client`** (`plugins/rig-mcp-client`, `rig_mcp_client::mcp::McpPlugin`, bawaan mati): menghubungkan agen `rig` ke server MCP eksternal melalui `$RIG_HOME/mcp.json` atau `<project>/.rig/mcp.json` (alat tampil sebagai `<server>__<tool>`).

### Kondisi `tencent-vps`
- Toolchain lokal: `cargo 1.101.0`, `rustc 1.101.0` (memenuhi `1.97.1`).
- Binary `rig` sudah terpasang di `~/.cargo/bin/rig` (sekitar 1,5 MB) dan `rig-bridge` aktif pada sesi agen ini (`~/.rig/bridge/`).
- Sumber daya saat diperiksa: RAM `1.9Gi` total (`1.6Gi` terpakai, `385Mi` tersedia), swap `4.0Gi` (`654Mi` terpakai), disk `/` `39G` (`18G` bebas).

### Batasan resmi `rig-bridge` (`plugins/rig-bridge/README.md`)
- Opsi yang **tidak diteruskan** ke CLI anak: `temperature`, `max_tokens`, forced tool choice, output schema, dan reasoning token budget.
- Tidak ada laporan biaya API (memakai kuota langganan).
- Perubahan output alat dapat memicu *cold start* yang memutar ulang riwayat percakapan.
- Pada provider Antigravity, alat `manage_task`, `list_resources`, dan `read_resource` tetap ditambahkan (Rig menolak yang pertama dan menjawab kosong sisanya).
- Hanya mendukung Linux dan macOS.

## Perbandingan arsitektur `bot-agent`

`src/bot_agent/agent.py` saat ini memakai `pydantic-ai-slim[anthropic]>=2.80,<3` (`DEFAULT_MODEL = "claude-sonnet-5-5"`, `MAX_TRIALS = 8`, `request_limit = 12`), hanya membaca `ANTHROPIC_API_KEY` lewat `one_var`, memotong 20% data terakhir lewat `backtest.split_holdout`, dan menyediakan dua alat sekuensial (`run_backtest`, `run_breakout_backtest`).

| Kriteria | **A: Pydantic AI (saat ini)** | B: `rig` + `rig-bridge` + MCP Python tipis | C: Rust `rig-core`/`rig-agent` standalone |
| --- | --- | --- | --- |
| Aturan 6: tanpa kunci Bybit | Kuat: hanya `one_var(root, "ANTHROPIC_API_KEY")` | Lemah secara bawaan: `rig-harness` adalah coding agent dengan alat file/shell; CLI anak mewarisi env dan hak baca user | Sangat kuat: proses terpisah, `env_clear()` ke worker Python |
| Aturan 6: tanpa 20% holdout | Kuat: `make_lab` memanggil `split_holdout` di proses yang sama | Hanya aman jika `cwd`, `RIG_HOME`, dan user OS diisolasi ketat; Antigravity tetap menambahkan 3 alat bawaan | Sangat kuat: holdout dibuang di worker Python, proses Rust tidak pernah melihatnya |
| RAM / build di VPS (`385Mi` tersedia) | Tanpa build; satu proses singkat | Tanpa build, tetapi tumpukan proses berlapis (`rig`, bridge, CLI langganan, MCP Python) rawan swap thrashing | Runtime ringan, tetapi build Rust lokal berisiko tinggi OOM/swap thrashing; wajib build di luar VPS |
| Biaya / kuota | API berbayar, terukur (`MAX_TRIALS=8`, `request_limit=12`) | Kuota langganan tanpa laporan biaya; potensi replay history | API berbayar, sama dengan Opsi A |
| Kontrol inferensi | Penuh | Terbatas (parameter inferensi dan schema tidak diteruskan) | Penuh |
| Perawatan | 1 bahasa, sudah berjalan | Pre-1.0 (`0.48.0-rc.3`), bergantung kontrak CLI pihak ketiga | Pre-1.0, 2 bahasa, protokol IPC, tanpa PyO3 |

## Opsi jalan tengah saat Fase 3 dibuka kembali

Jika nanti diperlukan isolasi setingkat sistem operasi untuk `bot-agent` tanpa menambah dependensi Rust atau `rig-bridge`, pindahkan `make_lab` dan dua alat backtest ke worker subprocess Python (protokol NDJSON, lingkungan dibersihkan dengan `env_clear()` tanpa kunci Bybit) di belakang Pydantic AI.

## Syarat evaluasi ulang

- **Opsi B (`rig` + `rig-bridge` + MCP Python):** hanya diprototipekan di luar `tencent-vps` jika seluruh alat bawaan file/shell `rig` terbukti dapat dimatikan secara keras, `RIG_HOME`/`cwd`/user OS terisolasi, pemakaian RAM terukur aman, dan batas jumlah percobaan ditegakkan di server MCP.
- **Opsi C (Rust `rig-core`/`rig-agent`):** hanya dipertimbangkan jika `rig` sudah mencapai rilis stabil (`>=1.0`), build dilakukan di luar VPS, dan kompleksitas agen jauh melampaui 2 alat / 8 percobaan.
