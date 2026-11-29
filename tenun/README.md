# Aplikasi Rantai Pasok & Nilai Tambah Wastra Tenun Lombok (Streamlit)

Implementasi web berdasarkan dokumen SRS. Enam modul + dashboard + halaman verifikasi QR publik.

## Jalankan lokal
```bash
pip install -r requirements.txt
streamlit run app.py
```
Akun demo (PIN `1234`): `admin`, `pemasok`, `penenun1`, `penenun2`, `pemotif1`, `pemotif2`, `penjahit1`, `distributor`, `pengecer`.
Login `admin` → Dashboard → **Muat data contoh**.

## Deploy
### A. Streamlit Community Cloud (tercepat, gratis)
1. Unggah folder ini ke repositori GitHub.
2. https://share.streamlit.io → *New app* → pilih repo, file utama `app.py`.
3. *Advanced settings → Secrets*:
   ```toml
   TENUN_BASE_URL = "https://NAMA-APP-ANDA.streamlit.app"
   ```
   dan environment: `TENUN_SECRET` (rahasia tanda tangan SHA-256, WAJIB diganti), `TENUN_SHOW_DEMO=0`.
4. Catatan: disk Community Cloud **tidak permanen**; SQLite akan reset saat app restart. Untuk data nyata pakai opsi B atau ganti ke database eksternal (Postgres/Supabase).

### B. Docker / VPS / Render / Railway (data permanen)
```bash
docker build -t tenun .
docker run -p 8501:8501 -v tenun-data:/data \
  -e TENUN_SECRET="isi-rahasia-panjang" -e TENUN_BASE_URL="https://domain-anda" -e TENUN_SHOW_DEMO=0 tenun
```

## Sebelum dipakai nyata
- Ganti `TENUN_SECRET` dan PIN akun demo (hapus akun demo di tabel `users`).
- Penyusutan ATBM memakai asumsi umur 5 tahun & 6 set/tahun (bisa diubah di halaman HPP); SRS hanya menyebut investasi Rp1.500.000.
- Filosofi motif belum diisi; lengkapi bersama pemotif/penenun.

## Cakupan terhadap SRS
Tercakup: F-REQ-1.1–1.3, 2.1–2.3, 3.1–3.3, 4.1–4.2, 5.1–5.3 (versi tautan), 6.1–6.2, N-REQ-2.1 (akses peran), 2.2 (HMAC-SHA256), 3.1 (bahasa Indonesia), 3.2 (font 16pt).
Belum tercakup (butuh aplikasi mobile/layanan eksternal): mode offline-first SQLite+auto-sync, input suara/tombol gambar motif, WhatsApp Business API & Facebook API otomatis (saat ini tautan wa.me/share), notifikasi WhatsApp otomatis (saat ini tombol tautan).
