# Dependensi komputer

Diperiksa 28 Des 2026. Jalankan `scripts/check-deps.sh` (macOS, Linux, WSL) atau
`scripts/check-deps.ps1` (Windows PowerShell) untuk melihat apa yang sudah terpasang.

Versi Python ini tidak butuh Rust, Clang, NASM, atau Visual Studio. Semua pustaka tersedia sebagai paket
siap pakai untuk sistem yang didukung di bawah.

## Perangkat keras

| | Minimal | Disarankan |
| --- | --- | --- |
| RAM | 4 GB | 8 GB (16 GB untuk hyperopt dan data besar) |
| Ruang disk kosong | 5 GB | 10 GB (pustaka ±0,8 GB, sisanya data historis dan log) |
| CPU | 2 core 64-bit | 4 core |

Catatan: `bybit-bot` dan `bybit-bot-web` (HTML/CSS/JS polos tanpa Node/bundler) saat ini berjalan di
`tencent-vps` dengan RAM 1,9 GB + swap 4 GB dan 2 vCPU. Ukuran di atas tetap disarankan untuk riset,
hyperopt, atau beban yang lebih besar.

## Sistem operasi

| OS | Status | Catatan |
| --- | --- | --- |
| Linux x64/ARM64 (Ubuntu 22.04+ disarankan) | Paling mudah | Dites di Linux x64 |
| Windows 10 1809+/11 x64 | **Saran: WSL 2 (Ubuntu)** | Freqtrade sangat menyarankan Docker atau WSL dibanding Windows native |
| macOS Apple Silicon | Bisa dicoba native | Semua pustaka punya paket siap pakai, tapi panduan Freqtrade masih menyarankan Docker untuk ARM64 |
| macOS Intel | Tidak disarankan | Pustaka `cryptography` tidak lagi punya paket siap pakai; pakai VPS atau VM Linux |

## Wajib

| Alat | Untuk apa | Cek |
| --- | --- | --- |
| Git | Menyimpan kode dan riwayat perubahan | `git --version` |
| uv | Memasang Python dan semua pustaka | `uv --version` |
| Python 3.13 (dipasang uv) | Bahasa utama | `uv python find 3.13` |
| Claude Code | Membangun proyek bersama Claude | `claude --version`, `claude doctor` |
| Akun Claude berbayar (Pro, Max, Ultra, Team, Enterprise) atau Console | Login Claude Code; paket gratis tidak termasuk | login saat `claude` pertama kali |

Jam komputer harus tersinkron otomatis (NTP); selisih beberapa detik bisa membuat Bybit menolak order.

## Opsional

| Alat | Fase | Untuk apa |
| --- | --- | --- |
| Docker Desktop / Docker Engine + Compose | 2 | Cara lain menjalankan bot di server |
| Tailscale | 2 | Membuka dashboard dari ponsel tanpa membuka port ke internet |
| VPS Linux | 2 | Bot jalan 24 jam. Hindari lokasi Singapura dan Hong Kong, yang ada di daftar wilayah terlarang Bybit |
| Login Claude Pro (`claude auth login`) | 3 | Penyedia bawaan agen riset `bot-agent`, memakai paket opsional `claude-agent` (sudah di grup `agent`) |
| Kunci API Anthropic | 3 | Opsional, hanya untuk `bot-agent --provider anthropic` (berbayar per pemakaian) |
| VS Code + ekstensi Python dan Ruff | semua | Editor |

Catatan: pemakaian langganan Claude Pro untuk `bot-agent` hanya untuk pemakaian pribadi dan manual; jangan dijadwalkan sebagai layanan 24 jam atau dibagikan ke orang lain.

## Langkah pemasangan

### Linux (Ubuntu/Debian) dan WSL 2

```bash
sudo apt update && sudo apt install -y git curl
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash
```

Tutup lalu buka lagi terminal, kemudian: `uv python install 3.13`.

Windows + WSL 2: di PowerShell (sebagai Administrator) jalankan `wsl --install`, restart, buka Ubuntu, lalu
jalankan perintah di atas di dalam Ubuntu. Simpan proyek di dalam sistem file Linux (`~/bybit-bot-python`),
bukan di `/mnt/c`, supaya lebih cepat.

### macOS (Apple Silicon)

```bash
xcode-select --install
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash
```

Buka lagi terminal, kemudian: `uv python install 3.13`. Jika LightGBM error soal OpenMP: `brew install libomp`.

### Windows native (tanpa WSL)

1. Git for Windows: https://git-scm.com/downloads/win
2. Di PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
irm https://claude.ai/install.ps1 | iex
```

3. Buka lagi PowerShell, kemudian: `uv python install 3.13`.

## Pustaka Python

Dipasang dengan satu perintah, `uv sync`, dengan versi persis dari `uv.lock`:

| Kelompok | Pustaka utama |
| --- | --- |
| Bot dan web | freqtrade 2026.11, ccxt 4.5.99, fastapi 0.169, pandas 3.1 |
| `lab` | lightgbm 4.7, scikit-learn 1.10, optuna 5.1 |
| `agent` | pydantic-ai-slim 2.84, anthropic 2.25 |
| `dev` | pytest 9.2, ruff 0.17, mypy 2.5 |

Di VPS yang hanya menjalankan bot: `uv sync --no-default-groups`.

## Pemeriksaan akhir

```bash
uv sync
uv run pytest
claude doctor
```
