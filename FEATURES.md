# Daftar Fitur LinkSentinel

LinkSentinel adalah detektor phishing yang menilai indikasi risiko sebuah URL
tanpa membukanya.

> Penilaian membantu mengenali indikasi phishing, bukan menjamin keamanan URL.

## Pemeriksaan URL (deteksi phishing)

- Analisis URL tanpa pernah membuka situsnya — aman dari risiko tautan berbahaya
- Deteksi heuristik berbasis aturan dengan 3 tingkat risiko: **Rendah (1)**, **Mencurigakan (2)**, **Tinggi (3)**
- Aturan deteksi mencakup:
  - Daftar hitam domain phishing
  - Pola verifikasi akun / halaman masuk
  - Pola promosi / hadiah
  - Penggunaan alamat IP langsung
  - Subdomain berlapis yang menyamarkan domain asli
  - TLD berisiko dan URL shortener
  - Cek HTTPS dan karakter mencurigakan (`@`)
- Setiap hasil disertai **alasan penilaian** yang mudah dibaca (Bahasa Indonesia)
- Toleran skema: URL tanpa `http://`/`https://` tetap bisa dicek (otomatis dianggap `https://`)
- Validasi input: menolak URL kosong, berspasi, atau skema tak didukung (mis. `ftp://`)
- Animasi 3 tahap saat memeriksa, dengan opsi batal
- Penanganan status gagal dan "URL tidak valid" lengkap dengan opsi coba lagi

## Riwayat pemeriksaan

- Semua hasil tersimpan otomatis dan bisa ditinjau ulang
- Pencarian berdasarkan URL / domain
- Filter per tingkat risiko (Rendah / Mencurigakan / Tinggi) dan status Gagal
- Filter "Gagal" hanya muncul bila memang ada entri gagal
- Klik entri untuk lihat detail; entri gagal langsung menjalankan pemeriksaan ulang

## Statistik

- Ringkasan total percobaan dan hasil yang tersedia
- Distribusi hasil per tingkat risiko dengan persentase dan bar visual
- Penanda khusus untuk pemeriksaan yang gagal

## Pengaturan & privasi

- Toggle "Simpan riwayat", "Peringatan risiko", dan "Notifikasi pengingat"
- Hapus semua riwayat (dengan konfirmasi)
- Seksi Tanya Jawab (FAQ) edukatif — termasuk penjelasan bahwa "not available in your region" bukan phishing

## Isolasi per pengguna (device ID anonim)

- Setiap perangkat / browser punya ID anonim, sehingga riwayat satu pengguna tidak muncul di pengguna lain
- Backend menolak request tanpa ID perangkat yang valid
- Catatan: ini pemisah tampilan, bukan autentikasi — untuk privasi sungguhan diperlukan login

## Privasi & keamanan log

- URL yang diperiksa dan ID perangkat tidak pernah tercatat ke log (access log dimatikan)
- Tidak ada informasi sensitif yang dicetak ke console

## Antarmuka

- 12 layar mobile sesuai desain Figma (splash, beranda, pemeriksaan, hasil, riwayat, statistik, pengaturan, dsb.)
- Navigasi bawah bertab, bingkai perangkat, dan status bar bergaya iOS
- Keterangan di tiap halaman bahwa penilaian membantu, bukan menjamin keamanan

## Teknis & deployment

- Backend REST API (FastAPI) + PostgreSQL, frontend React + Vite + TypeScript
- Siap deploy gratis: Vercel (frontend), Render (backend), Neon (database) — panduan lengkap di [`DEPLOY.md`](DEPLOY.md)
- Konfigurasi via environment variable (CORS, URL API, koneksi database)
