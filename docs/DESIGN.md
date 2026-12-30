# Arah desain dashboard (`bot-web`)

Dasar gaya terminal OLED gelap dari ui-ux-pro-max (presisi tinggi, kontras AA+, kepadatan ringkas), lalu disaring dengan aturan antislop. Baca dokumen ini sebelum mengubah berkas di `src/bot_web/static/`.

**Pembacaan:** dashboard pemantauan read-only (plus satu kontrol darurat kill switch) untuk satu pemilik yang membuka dari ponsel maupun laptop.
Dial: ENERGY 2 / RHYTHM 3 / MOTION 2 (naik dari ENERGY 1 / RHYTHM 2 / MOTION 1 karena pemilik menilai tampilan sekarang biasa saja dan kurang interaktif; layar ini dipakai untuk memutuskan apakah bot aman dan apakah kill switch perlu ditekan).

**Keputusan utama di layar ini:** memantau keadaan bot dan jarak ke batas rugi, menentukan perlu menekan kill switch atau tidak, lalu meninjau trade selesai, whitelist pasar, jurnal sinyal, dan konfigurasi aktif.

## Pola yang dipakai

- Pita status di atas Ringkasan: mode, berjalan atau tidak, kill switch, heartbeat beserta umurnya, dan satu angka utama `pnl_after_tax` (tanpa kartu KPI seragam).
- Bar batas dengan angka, persen, dan `role="progressbar"` (`aria-valuemin`, `aria-valuemax`, `aria-valuenow`, `aria-valuetext`): rugi harian terhadap `max_daily_loss`, drawdown total terhadap `max_total_drawdown`, serta jarak ke stop pada kartu posisi bila pair kartu sama dengan pair grafik dan lilin terakhir tersedia.
- Ambang bar batas: rasio terpakai terhadap batas `< 75%` tampil netral (`--muted`, teks `Dalam batas`); `>= 75%` memakai `--warn` pada bar dan `--warn-text` dengan teks `Mendekati batas`; `>= 100%` memakai `--down` dengan teks `Batas tercapai` (lebar bar dibatasi 100%). Bila batas 0 atau tidak tersedia, tampilkan `Batas tidak tersedia` tanpa pembagian dengan nol.
- Kartu posisi dalam grid responsif (1 kolom di layar sempit, 2 kolom, hingga 3 kolom di layar lebar) tanpa kartu bersarang. Kartu tidak dijadikan tombol selama bot hanya menulis lilin satu pair grafik.
- Grafik dengan tooltip crosshair dan kontrol zoom keyboard.
- Kontrol zoom grafik Ringkasan (`#zoom`, `role="group"`, tombol `Perbesar`, `Perkecil`, `Reset`) membatasi rentang logis 10 lilin sampai semua data, menonaktifkan tombol (`disabled`) saat mencapai batas, dan hanya mengubah tampilan lokal (bukan aksi bot); mendampingi `#ranges` dan tooltip crosshair dengan legend OHLC (`#legend`).
- Tabel yang bisa diurutkan (`aria-sort`) dan filter teks di Pasar.
- Tabel trade selesai (`#trades`) bisa diurutkan secara lokal sebelum paginasi melalui tombol `<button type="button">` di tiap `<th>` (`Ditutup`, `Pasar`, `Hasil (USDT)`, `Alasan`, `Beli`, `Jual`) dengan `aria-sort` (`ascending`/`descending`/`none`) dan indikator arah teks sederhana (`▲`/`▼`), serta satu kontrol `<select>` (`#trades-sort`, label `Urut menurut`) yang tersinkronisasi dua arah dan hanya tampil pada tata letak kartu layar sempit (`< 640px`).
- Filter teks di Pasar (`#markets-filter` dengan `<label for="markets-filter">Cari pasar</label>`, tombol `#markets-filter-reset` saat input tidak kosong, dan hitungan teks biasa `#markets-filter-count` tanpa `role="status"` atau `aria-live`) hanya menyaring tabel ringkasan per pasar (`#pairs`) secara lokal sebelum batas tampil (`PAIRS_SHOWN`), tanpa menyaring chip whitelist maupun riwayat perubahan, menampilkan hitungan `Menampilkan X dari Y pasar`, dan menampilkan pesan nol hasil yang menyebut penyebab (kata kunci tidak cocok) serta langkah berikutnya (hapus kata kunci untuk melihat semua pasar).
- Ringkasan alasan penolakan di Sinyal (`#signal-reasons`, heading `<h2>` `Alasan penolakan`, daftar `<ol>` maksimal 5 alasan terbanyak lalu `dan N alasan lain`, tanpa tombol dan tanpa `aria-live`) dihitung di klien hanya dari sinyal yang sudah dimuat (`state.latestSignals`, item `allowed === false`) tanpa terpengaruh filter `Semua`/`Diterima`/`Ditolak`, serta menampilkan label cakupan eksplisit karena `/api/signals` membatasi muatan pada 200 sinyal terbaru (`JOURNAL_SHOWN`) sehingga bukan statistik keseluruhan.
- Satu aksen amber (`--warn` / `--warn-text`) untuk keadaan mendekati batas, selalu disertai teks.

## Pola yang ditolak

- **Empat kartu statistik seragam sebagai default:** menyamaratakan prioritas metrik dan mengaburkan jarak ke batas risiko yang menentukan keputusan darurat.
- **Sidebar + baris statistik + grafik + tabel sebagai default:** susunan generik yang menunda status keselamatan bot dan posisi aktif di bawah metrik biasa.
- **Titik berdenyut tanpa keadaan nyata:** gerak terus-menerus mengalihkan perhatian tanpa mewakili perubahan status atau pembaruan data sungguhan.
- **Glow dan gradasi biru-ungu:** menurunkan keterbacaan angka di latar gelap dan mengganggu hierarki peringatan risiko.
- **Kartu bersarang:** lapisan kotak dan batas berulang menyita ruang layar (terutama di ponsel) tanpa menambah kejelasan informasi.
- **Ikon emoji:** tampil tidak seragam lintas sistem dan mengurangi presisi visual; gunakan SVG inline minimal dengan label teks atau `aria-label`.

## Sumber referensi

Dipakai sebatas referensi pola tata letak dan interaksi, tanpa menyalin kode:

- `freqtrade/frequi` — lisensi belum diperiksa
- `titouannwtt/frequi-ultimate` — lisensi belum diperiksa
- `ARC-907/candlefetch` — lisensi belum diperiksa
- `DmdMr/mt5-web-trading-journal` — lisensi belum diperiksa
- `thraizz/freqtrade-dashboard` — lisensi belum diperiksa

## Identitas visual (30 Des 2026)

Identitas tetap: palet OLED gelap, Fira Sans, dan satu aksen amber (`--warn`) yang hanya muncul saat batas rugi mendekati dan selalu disertai teks. Hierarki diperkuat dengan judul status yang lebih besar (`clamp`, sampai 2,5rem di layar lebar) dan kelompok berlabel di halaman Sistem, bukan dengan warna atau dekorasi baru. Tidak ada gradasi, glow, atau ikon hiasan baru. Tabel sinyal di layar di bawah 640px disusun dua kolom per kartu supaya kartu lebih pendek.

## Arsitektur B+C (5 halaman, Hash Routing)

Dashboard memakai HTML, CSS, dan JavaScript polos tanpa bundler, tanpa Node server, dan tanpa panggilan CDN eksternal. Semua aset disimpan lokal di `src/bot_web/static/vendor/` (`fira-sans-latin-400-normal.woff2`, `fira-sans-latin-600-normal.woff2`, `lightweight-charts-5.4.0.js`).

Satu `<nav id="app-nav" aria-label="Navigasi utama">` berubah bentuk otomatis berdasarkan lebar layar:
- **Desktop (>= 768px):** sidebar kiri tetap (`sticky`) berisi identitas bot, 5 tautan navigasi berikon SVG, dan catatan keamanan hanya-baca. Topbar ringkas di atas menampilkan judul halaman, badge mode, status koneksi langsung (`Live` / `Polling` / `Terputus`), waktu pembaruan terakhir, tombol tema, dan keluar.
- **Mobile (< 768px):** header atas ringkas plus navigasi bawah tetap (`fixed bottom`) berisi 5 item sejajar dengan area sentuh minimal 44x44px dan padding `env(safe-area-inset-bottom)`. Area konten utama mendapat padding bawah tambahan agar tidak tertutup bar navigasi.

Tautan aktif ditandai `aria-current="page"`, latar `--surface-alt`, garis aksen `--text` (sisi kiri di desktop, sisi atas di mobile), dan teks tebal sehingga status aktif tidak bergantung pada warna saja.

| Rute | Halaman | Isi utama |
| --- | --- | --- |
| `#/` | Ringkasan | Kalimat keadaan bot (`<h1>`, `aria-live="polite"`), status alarm saat kill switch aktif atau bot mati dengan posisi terbuka, tombol dan dialog konfirmasi kill switch, pita status (mode, berjalan/berhenti, kill switch, heartbeat + umur, dan angka utama `pnl_after_tax`), dua bar batas `role="progressbar"` (rugi harian dan drawdown total dengan ambang `>= 75%` amber dan `>= 100%` merah), grid responsif kartu posisi terbuka (1/2/3 kolom tanpa kartu bersarang, jarak ke stop hanya bila pair kartu sama dengan pair grafik), dan grafik lilin Lightweight Charts 5.4.0 (lilin naik berongga, lilin turun penuh, rentang 72 / 200 / Semua, penanda beli/jual, tombol pindah ke `chart_pair`). |
| `#/trade` | Trade | Ringkasan satu panel dengan empat fakta (trade selesai, menang/kalah, win rate, total hasil bersih; bukan kartu seragam), grafik laba/rugi kumulatif (`BaselineSeries`), dan tabel trade selesai dengan tata letak kartu di layar sempit (< 640px) serta paginasi bertahap. |
| `#/pasar` | Pasar | Daftar chip whitelist aktif saat ini, tabel ringkasan per pasar dengan filter teks (hanya tabel ini yang difilter; klik pasar untuk membuka grafiknya di `#/`), dan tabel riwayat perubahan whitelist dari `/api/pairs`. |
| `#/sinyal` | Sinyal | Panel alasan penolakan (dihitung dari sinyal yang dimuat, maks. 200 dari API), filter `Semua` / `Diterima` / `Ditolak` dengan jumlah nyata, tabel jurnal sinyal (waktu, pair, keputusan, alasan, stake, harga, stop, `shadow_p_up` yang tampil `-` saat `null`), dan catatan jujur bahwa Fase 3 ditunda sehingga `shadow_p_up` hanya untuk pengamatan. |
| `#/sistem` | Sistem | Dikelompokkan dalam lima bagian (Mode dan strategi, Pasar, Aturan risiko, Status bot, Cadangan dan order orphan). Konfigurasi dan status hanya-baca dari `/api/system`: mode, strategi, timeframe, mode pair, pair konfigurasi, modal, aturan risiko (`risk_per_trade`, `max_daily_loss`, `max_total_drawdown`, `max_open_positions`, `fee_rate`, `sell_tax_rate`), heartbeat terakhir, status kill switch, cadangan terakhir, dan order orphan (pemeriksaan terakhir, jumlah, daftar; hanya peringatan). |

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
| `--warn` | `#F59E0B` | `#b45309` | Aksen amber non-teks untuk keadaan mendekati batas, selalu disertai teks (kontras >= 3:1 terhadap `--bg` dan `--surface`) |
| `--warn-text` | `#FBBF24` | `#92400e` | Teks keadaan mendekati batas di atas `--surface` (kontras AA >= 4.5:1 di kedua tema) |
| `--focus` | `#60A5FA` | `#1d4ed8` | Cincin fokus keyboard (kontras non-teks >= 3:1 terhadap `--bg` dan `--surface`) |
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
