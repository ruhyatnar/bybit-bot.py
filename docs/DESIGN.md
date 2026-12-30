# Arah desain dashboard (`bot-web`)

Dasar gaya terminal OLED gelap dari ui-ux-pro-max (presisi tinggi, kontras AA+, kepadatan ringkas), lalu disaring dengan aturan antislop. Baca dokumen ini sebelum mengubah berkas di `src/bot_web/static/`.

**Pembacaan:** dashboard pemantauan read-only (plus satu kontrol darurat kill switch) untuk satu pemilik yang membuka dari ponsel maupun laptop.
Dial: ENERGY 1 / RHYTHM 2 / MOTION 1.

**Keputusan utama di layar ini:** memantau keadaan bot dan jarak ke batas rugi, menentukan perlu menekan kill switch atau tidak, lalu meninjau trade selesai, whitelist pasar, jurnal sinyal, dan konfigurasi aktif.

## Arsitektur B+C (5 halaman, Hash Routing)

Dashboard memakai HTML, CSS, dan JavaScript polos tanpa bundler, tanpa Node server, dan tanpa panggilan CDN eksternal. Semua aset disimpan lokal di `src/bot_web/static/vendor/` (`fira-sans-latin-400-normal.woff2`, `fira-sans-latin-600-normal.woff2`, `lightweight-charts-5.4.0.js`).

Satu `<nav id="app-nav" aria-label="Navigasi utama">` berubah bentuk otomatis berdasarkan lebar layar:
- **Desktop (>= 768px):** sidebar kiri tetap (`sticky`) berisi identitas bot, 5 tautan navigasi berikon SVG, dan catatan keamanan hanya-baca. Topbar ringkas di atas menampilkan judul halaman, badge mode, status koneksi langsung (`Live` / `Polling` / `Terputus`), waktu pembaruan terakhir, tombol tema, dan keluar.
- **Mobile (< 768px):** header atas ringkas plus navigasi bawah tetap (`fixed bottom`) berisi 5 item sejajar dengan area sentuh minimal 44x44px dan padding `env(safe-area-inset-bottom)`. Area konten utama mendapat padding bawah tambahan agar tidak tertutup bar navigasi.

Tautan aktif ditandai `aria-current="page"`, latar `--surface-alt`, garis aksen `--text` (sisi kiri di desktop, sisi atas di mobile), dan teks tebal sehingga status aktif tidak bergantung pada warna saja.

| Rute | Halaman | Isi utama |
| --- | --- | --- |
| `#/` | Ringkasan | Kalimat keadaan bot (`<h1>`, `aria-live="polite"`), status alarm saat kill switch aktif atau bot mati dengan posisi terbuka, tombol dan dialog konfirmasi kill switch, 4 KPI (laba/rugi setelah biaya dan pajak, bar rugi hari ini, bar rugi total, status dan heartbeat), grafik lilin Lightweight Charts 5.4.0 (lilin naik berongga, lilin turun penuh, rentang 72 / 200 / Semua, penanda beli/jual, tombol pindah ke `chart_pair`), dan panel posisi terbuka (`<dl>`). |
| `#/trade` | Trade | 4 KPI ringkas (trade selesai, menang/kalah, win rate, total hasil bersih), grafik laba/rugi kumulatif (`BaselineSeries`), dan tabel trade selesai dengan tata letak kartu di layar sempit (< 640px) serta paginasi bertahap. |
| `#/pasar` | Pasar | Daftar chip whitelist aktif saat ini, tabel ringkasan per pasar (klik pasar untuk membuka grafiknya di `#/`), dan tabel riwayat perubahan whitelist dari `/api/pairs`. |
| `#/sinyal` | Sinyal | Filter `Semua` / `Diterima` / `Ditolak` dengan jumlah nyata, tabel jurnal sinyal (waktu, pair, keputusan, alasan, stake, harga, stop, `shadow_p_up` yang tampil `-` saat `null`), dan catatan jujur bahwa Fase 3 ditunda sehingga `shadow_p_up` hanya untuk pengamatan. |
| `#/sistem` | Sistem | Konfigurasi dan status hanya-baca dari `/api/system`: mode, strategi, timeframe, mode pair, pair konfigurasi, modal, aturan risiko (`risk_per_trade`, `max_daily_loss`, `max_total_drawdown`, `max_open_positions`, `fee_rate`, `sell_tax_rate`), heartbeat terakhir, status kill switch, cadangan terakhir, dan order orphan (pemeriksaan terakhir, jumlah, daftar; hanya peringatan). |

## Token warna dan tema

Default adalah **OLED Dark Mode**. `static/theme.js` dimuat sinkron di `<head>` agar tema gelap aktif tanpa kedip terang. Jika pemilik menyimpan `localStorage.getItem('theme') === 'light'`, Light Mode dipakai. Tombol tema bekerja di kedua mode dan memperbarui warna grafik Lightweight Charts sekaligus.

Semua literal warna (`#hex`, `rgb(...)`) di `static/css/*.css` hanya dideklarasikan di dalam variabel CSS (`:root` dan `:root[data-theme="light"]`), sesuai pengujian `test_colours_are_only_css_variables`.

| Token | Dark (OLED default) | Light (`[data-theme="light"]`) | Kegunaan |
| --- | --- | --- | --- |
| `--bg` | `#020617` | `#f4f6f8` | Latar halaman |
| `--surface` | `#0E1223` | `#ffffff` | Panel, sidebar, header, dialog |
| `--surface-alt` | `#1E293B` | `#e8edf3` | Latar hover, chip, item nav aktif |
| `--line` | `#334155` | `#cbd5e1` | Garis pemisah struktural |
| `--control` | `#64748B` | `#64748b` | Batas kontrol interaktif (kontras non-teks >= 3:1) |
| `--track` | `#1E293B` | `#dbe2ea` | Latar batang skala rugi dan garis bantu grafik |
| `--text` | `#F8FAFC` | `#0f172a` | Teks utama dan garis penanda batas |
| `--muted` | `#94A3B8` | `#475569` | Label pendukung (kontras AA >= 4.5:1 di kedua tema) |
| `--up` | `#22C55E` | `#0f766e` | Untung, lilin naik berongga, status koneksi `Live` |
| `--down` | `#F87171` | `#b91c1c` | Rugi, lilin turun penuh, indikator stop dan offline |
| `--danger` | `#DC2626` | `#b91c1c` | Tombol kill switch dan blok alarm |
| `--danger-hover` | `#B91C1C` | `#991b1b` | Hover tombol bahaya |
| `--danger-active` | `#991B1B` | `#7f1d1d` | Active tombol bahaya dan teks tombol di dalam alarm |
| `--on-danger` | `#FFFFFF` | `#ffffff` | Teks di atas `--danger` |

### Tipografi dan ikon

- Teks antarmuka memakai **Fira Sans** lokal (400 dan 600) dengan `font-variant-numeric: tabular-nums`.
- Angka harga, stake, kode perintah, nama file cadangan, dan pair memakai stack monospace sistem (`ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`).
- Ikon memakai SVG inline minimal (`aria-hidden="true"`), tanpa emoji sebagai ikon. Setiap tombol ikon saja (di layar sempit) membawa `aria-label` yang jelas.

## Pembaruan langsung (SSE + fallback polling)

- Dashboard membuka koneksi `EventSource('/api/events')` yang mendengarkan `event: update`. Saat pembaruan datang, data halaman aktif dimuat ulang dengan debounce 250ms tanpa mencuri fokus keyboard.
- Saat tab disembunyikan (`document.hidden`), `EventSource` ditutup dan timer sambung ulang dibatalkan agar tab latar belakang tidak membebani disk; ketika tab kembali aktif, SSE disambungkan ulang dan tampilan aktif disegarkan.
- Jika `EventSource` tidak didukung atau terputus, dashboard otomatis turun ke polling 10 detik dan mencoba menyambung ulang SSE setiap 30 detik saat tab aktif.
- Indikator status di header membedakan bentuk dan teks (bukan warna saja): titik hijau penuh (`Live`), lingkaran kosong abu-abu (`Polling`), kotak merah (`Terputus`).
- Lilin berjalan di `data/chart.<mode>.json` diperbarui dari harga ticker dengan batas tulis `CHART_WRITE_INTERVAL_S = 5.0` detik dan dipertahankan saat analisis lilin tertutup baru dijalankan (`_publish_chart`) sampai lilin itu benar-benar tutup.
- Teks `Diperbarui X detik lalu` (serta umur heartbeat) diperbarui setiap 1 detik di sisi klien tanpa mengganggu `aria-live`.

## Gerak dan aksesibilitas

- Transisi hover, tombol, dan navigasi memakai `180ms ease`. Pergantian halaman memakai transisi halus `view-enter` (`180ms ease-out`).
- Kartu laba/rugi di Ringkasan memberi kedip warna singkat (`700ms`) saat nilai berubah dibanding pembacaan sebelumnya.
- Semua animasi dan transisi dibungkus atau dimatikan oleh `@media (prefers-reduced-motion: reduce)`.
- Hanya `#headline` yang memiliki `aria-live="polite"` agar pembaca layar tidak dibanjiri pengumuman tiap detik.
- Dialog konfirmasi kill switch memakai elemen `<dialog>` asli, dapat ditutup dengan `Escape`, menjelaskan bahwa kill switch permanen di dashboard (`uv run bot resume`), dan memfokuskan kembali `#headline` setelah selesai.
- Tanda `+` dan `−`, lilin naik berongga dibanding lilin turun penuh, serta label teks `Diterima` / `Ditolak` memastikan arti tidak bergantung pada warna saja.
- Tidak ada angka contoh atau klaim imbal hasil di UI. Status memuat, kosong, dan galat menyebut sebabnya dengan jujur.
