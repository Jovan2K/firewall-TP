# LabNet Shield — Portal Pembelajaran Firewall MikroTik (TKJ)

Aplikasi media pembelajaran interaktif dengan **1 Portal Login Terpadu** (Siswa, Guru, Admin) dan database relasional tanpa data dummy.

---

## Struktur Database (`schema.sql`)
- `users`: akun pengguna (`admin`, `guru`, `siswa`) beserta hash password dan status aktif.
- `students`: nilai praktik semi-game, skor kuis, nilai akhir, XP, dan aturan firewall yang disusun siswa.
- `access_logs`: catatan aktivitas & audit akses sistem.
- `settings`: pengaturan kode masuk kelas (`class_code`).

---

## Cara Menjalankan

### 1. Server Lab Komputer (Database SQLite Terpusat — `server.py`)
1. Jalankan **`start_server.bat`** (atau `python server.py`).
2. Database **`labnet_shield.db`** otomatis terbentuk dari `schema.sql` (bersih tanpa data dummy siswa).
3. Siswa & Guru membuka alamat IP lokal yang tampil di terminal (misal `http://192.168.10.x:8000`) lewat **1 Portal Login** yang sama.

### 2. Hosting Online di Vercel
- `index.html` dan `assets/` berjalan langsung di Vercel (`🌐 Web Aktif`).
- `server.py`, `start_server.bat`, `schema.sql`, dan `*.db` dikecualikan oleh `.vercelignore`.

---

## Akun Pengelola Awal
- **Admin** *(Pantau Log Akses & Kelola Akun)*: `admin` / `admin123`
- **Guru** *(Pantau Nilai Siswa, Ekspor CSV, Atur Kode Kelas)*: `guru` / `guru123`
- **Siswa**: Registrasi langsung di tab **Daftar Siswa Baru** pada portal login menggunakan Kode Kelas (`TKJ2026`).
