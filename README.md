# LabNet Shield — Portal Pembelajaran Firewall MikroTik (TKJ)

Aplikasi media pembelajaran semi-game dengan **1 Portal Login Terpadu** (Siswa, Guru, Admin) dan database cloud **Supabase (PostgreSQL)** via **Vercel Serverless API (`/api/index.py`)**.

---

## Cara Menyambungkan Supabase ke Vercel

1. **Buat Tabel di Supabase:**
   - Buka proyek Supabase Anda → **SQL Editor** → **New query**.
   - Jalankan seluruh isi file **`supabase_schema.sql`**.
2. **Isi Environment Variables di Vercel:**
   - Buka Dashboard Proyek Vercel → **Settings → Environment Variables**.
   - Tambahkan:
     - `SUPABASE_URL` = *(Project URL Supabase Anda, misal `https://xxxx.supabase.co`)*
     - `SUPABASE_SERVICE_KEY` = *(Secret / Service Role Key Supabase Anda)*
3. **Push & Redeploy:**
   - Jalankan `git add .`, `git commit -m "integrasi supabase vercel"`, dan `git push`.
   - Saat dibuka di domain Vercel, badge di kanan atas akan tampil **`☁️ Supabase Cloud`**.

---

## Mode Cadangan Lokal (Opsional di Lab Sekolah)
Jika dipakai offline di jaringan LAN laboratorium tanpa internet:
- Jalankan **`start_server.bat`** (atau `python server.py`) untuk memakai database lokal **SQLite (`labnet_shield.db`)**.

---

## Akun Pengelola Awal (Otomatis Terbentuk Saat Pertama Akses)
- **Admin** *(Audit Log Keseluruhan Akses & Kelola Akun)*: `admin` / `admin123`
- **Guru** *(Pantau Nilai Siswa, Ekspor CSV, Atur Kode Kelas)*: `guru` / `guru123`
- **Siswa**: Registrasi langsung lewat tab **Daftar Siswa Baru** di portal login menggunakan Kode Kelas (`TKJ2026`).
