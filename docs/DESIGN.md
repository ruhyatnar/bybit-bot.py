# Arah desain dashboard (`bot-web`)

Dasar dari plugin ui-ux-pro-max (gaya Swiss minimal, kepadatan 7, gerak 2), lalu disaring dengan aturan
plugin antislop. Baca file ini sebelum mengubah `src/bot_web/static/`.

**Pembacaan:** dashboard pemantauan untuk satu pemilik yang membuka sebentar dari ponsel atau laptop.
Dial: ENERGY 1 / RHYTHM 2 / MOTION 1.

**Keputusan yang dibuat di layar ini:** perlu menekan kill switch atau tidak.

| Pilihan | Alasan |
| --- | --- |
| Judul halaman adalah kalimat keadaan bot | Jawaban atas pertanyaan utama terbaca tanpa menafsirkan ikon |
| Skala rugi dengan garis batas (motif) | Aturan risiko adalah inti bot ini; jarak ke batas lebih berguna daripada angka rugi saja |
| Tanpa sidebar dan tanpa deretan kartu | Hanya ada satu halaman, jadi garis tipis dan jarak sudah cukup memisahkan bagian |
| Fira Sans dengan angka tabular, disimpan lokal | Angka sejajar di tabel; dashboard tetap jalan tanpa internet dan tanpa memanggil Google |
| Netral slate, hijau toska untuk naik/untung, merah untuk turun/rugi/bahaya | Arti merah dan hijau sudah dikenal di grafik harga; tidak ada warna hiasan lain |
| Tanda + dan −, lilin naik berongga | Arti tidak bergantung pada warna saja |
| Terang dan gelap, mengikuti sistem, dengan tombol | Dibuka siang di luar ruangan dan malam hari |
| Tidak ada animasi selain perubahan warna tombol | Data berubah tiap 10 detik; gerak lain hanya mengganggu |

Warna ada di `static/app.css` sebagai variabel. Grafik membaca variabel yang sama.
Tidak ada angka contoh di UI: jika data belum ada, halaman menyebut sebabnya dan langkah berikutnya.
