# LabNet Shield — Media Pembelajaran Firewall MikroTik (TKJ)

Media pembelajaran interaktif berbasis semi-game untuk materi **Keamanan Jaringan Dasar (Firewall Filtering MikroTik)**.

---

## Mode Penggunaan

### 1. Deploy Online di Vercel (Sudah Siap)
- File `index.html` dan folder `assets/` berjalan langsung di Vercel sebagai aplikasi web cepat (`🌐 Web Aktif`).
- File server lokal (`server.py`, `start_server.bat`) diabaikan otomatis saat build Vercel melalui `.vercelignore`.
- Menyediakan login multi-peran (**Siswa**, **Guru**, **Admin**), 8 data dummy siswa, ekspor **CSV**, serta log akses sistem.

### 2. Server Lokal Lab Komputer (Opsional — Database SQLite Multi-PC Tanpa Internet)
Cocok saat praktik di laboratorium agar seluruh PC siswa tersinkron ke 1 database **SQLite (`labnet_shield.db`)** di PC Guru:
1. Jalankan **`start_server.bat`** (atau `python server.py`).
2. Siswa membuka alamat IP lokal yang muncul di terminal (misal `http://192.168.10.x:8000`).

---

## Kredensial Pengelola Default
- **Guru** *(Pantau Siswa, Ekspor CSV, Bersihkan Dummy, Ubah Kode Kelas)*: `guru` / `guru123`
- **Admin** *(Log Keseluruhan Akses & Kelola Akun)*: `admin` / `admin123`
- **Kode Kelas Awal:** `TKJ2026` *(bisa diubah atau dikosongkan di Dashboard Guru)*
