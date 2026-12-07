"""
LabNet Shield - Production Classroom Server (Python + SQLite, Zero Dummy Data)
Menyajikan index.html, assets/, dan REST API dengan 1 Portal Login terpadu:
- POST /api/login        : 1 portal login untuk Admin, Guru, maupun Siswa
- POST /api/register     : Registrasi akun siswa baru (memerlukan Kode Kelas)
- POST /api/log          : Catat aktivitas belajar siswa
- POST /api/student/submit : Simpan hasil praktik & kuis siswa ke tabel students
- GET  /api/students     : Pantau seluruh siswa (khusus Guru & Admin)
- GET  /api/admin/overview : Audit seluruh log akses & akun pengguna (khusus Admin)
"""

import hashlib
import json
import mimetypes
import os
import secrets
import socket
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "labnet_shield.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
PORT = int(os.environ.get("PORT", "8000"))

SESSIONS = {}  # token -> {"username": str, "role": str, "full_name": str, "kelas": str}


def hash_pw(pw: str) -> str:
    return hashlib.sha256(("labnet_salt_2026:" + pw).encode("utf-8")).hexdigest()


def now_str() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        cur.executescript(f.read())

    cur.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('class_code', 'TKJ2026')")

    # Hanya inisialisasi akun pengelola jika tabel users masih kosong (TANPA data dummy siswa!)
    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO users(username, full_name, kelas, pass_hash, role, active, created_at) VALUES (?,?,?,?,?,?,?)",
            [
                ("admin", "Administrator Sistem", "-", hash_pw("admin123"), "admin", 1, now_str()),
                ("guru", "Guru Pengampu TKJ", "-", hash_pw("guru123"), "guru", 1, now_str()),
            ],
        )

    conn.commit()
    conn.close()


def add_log(username: str, role: str, action: str, detail: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO access_logs(time, username, role, action, detail) VALUES (?,?,?,?,?)",
        (now_str(), username, role, action, detail),
    )
    conn.commit()
    conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code: int, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 200_000:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        return json.loads(raw)

    def _auth_session(self):
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return SESSIONS.get(auth[7:].strip())
        return None

    def do_OPTIONS(self):
        self._send_json(200, {"ok": True})

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            conn = get_conn()
            code_row = conn.execute("SELECT value FROM settings WHERE key='class_code'").fetchone()
            conn.close()
            return self._send_json(200, {"ok": True, "mode": "server", "requireCode": bool(code_row and code_row["value"])})

        if path == "/api/students":
            sess = self._auth_session()
            if not sess or sess["role"] not in ("guru", "admin"):
                return self._send_json(401, {"error": "Unauthorized"})
            conn = get_conn()
            rows = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY id DESC").fetchall()]
            settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings").fetchall()}
            conn.close()
            return self._send_json(200, {"students": rows, "settings": settings})

        if path == "/api/admin/overview":
            sess = self._auth_session()
            if not sess or sess["role"] != "admin":
                return self._send_json(401, {"error": "Unauthorized"})
            conn = get_conn()
            users = [dict(r) for r in conn.execute("SELECT id, username, full_name, kelas, role, active, created_at FROM users ORDER BY id ASC").fetchall()]
            logs = [dict(r) for r in conn.execute("SELECT * FROM access_logs ORDER BY id DESC LIMIT 200").fetchall()]
            students = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY id DESC").fetchall()]
            conn.close()
            return self._send_json(200, {"users": users, "logs": logs, "students": students})

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = os.path.abspath(os.path.join(BASE_DIR, rel))
        if os.path.commonpath([BASE_DIR, target]) != BASE_DIR or not os.path.isfile(target):
            self.send_error(404, "Not Found")
            return
        if os.path.basename(target).endswith((".db", ".py", ".bat", ".sql")):
            self.send_error(403, "Forbidden")
            return
        ctype, _ = mimetypes.guess_type(target)
        with open(target, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON"})

        # 1 PORTAL LOGIN TUNGGAL (Admin / Guru / Siswa)
        if path == "/api/login":
            u = str(body.get("username", "")).strip()
            p = str(body.get("password", "")).strip()
            if not u or not p:
                return self._send_json(400, {"error": "Username dan password wajib diisi!"})
            conn = get_conn()
            row = conn.execute(
                "SELECT id, username, full_name, kelas, pass_hash, role, active FROM users WHERE username=?",
                (u,),
            ).fetchone()
            conn.close()
            if not row or not row["active"] or row["pass_hash"] != hash_pw(p):
                add_log(u or "unknown", "unknown", "LOGIN_GAGAL", "Username/password salah atau akun nonaktif")
                return self._send_json(401, {"error": "Username atau password salah!"})
            tok = secrets.token_hex(24)
            SESSIONS[tok] = {
                "username": row["username"],
                "role": row["role"],
                "full_name": row["full_name"] or row["username"],
                "kelas": row["kelas"] or "-",
            }
            add_log(row["username"], row["role"], f"LOGIN_{row['role'].upper()}", "Masuk melalui portal utama")
            return self._send_json(
                200,
                {
                    "token": tok,
                    "username": row["username"],
                    "role": row["role"],
                    "fullName": row["full_name"] or row["username"],
                    "kelas": row["kelas"] or "-",
                },
            )

        # REGISTRASI SISWA NYATA
        if path == "/api/register":
            nama = str(body.get("nama", "")).strip()
            kelas = str(body.get("kelas", "")).strip()
            u = str(body.get("username", "")).strip()
            p = str(body.get("password", "")).strip()
            code = str(body.get("classCode", "")).strip()
            if not nama or not kelas or not u or not p:
                return self._send_json(400, {"error": "Semua kolom wajib diisi!"})

            conn = get_conn()
            c_row = conn.execute("SELECT value FROM settings WHERE key='class_code'").fetchone()
            expected_code = c_row["value"] if c_row else ""
            if expected_code and code.upper() != expected_code.upper():
                conn.close()
                add_log(u, "siswa", "DAFTAR_GAGAL", f"Kode kelas salah ({code})")
                return self._send_json(403, {"error": "Kode kelas salah! Minta kode kelas kepada guru."})

            if conn.execute("SELECT id FROM users WHERE username=?", (u,)).fetchone():
                conn.close()
                return self._send_json(409, {"error": "Username sudah dipakai, gunakan username lain."})

            now = now_str()
            conn.execute(
                "INSERT INTO users(username, full_name, kelas, pass_hash, role, active, created_at) VALUES (?,?,?,?,?,?,?)",
                (u, nama, kelas, hash_pw(p), "siswa", 1, now),
            )
            conn.execute(
                """INSERT INTO students(username, nama, kelas, jalur, skor_praktik, skor_kuis, nilai_akhir, xp, rules, updated_at)
                   VALUES (?,?,?,'Pemula',0,0,0,0,'Belum mulai praktik',?)""",
                (u, nama, kelas, now),
            )
            conn.commit()
            conn.close()

            tok = secrets.token_hex(24)
            SESSIONS[tok] = {"username": u, "role": "siswa", "full_name": nama, "kelas": kelas}
            add_log(u, "siswa", "DAFTAR_SISWA", f"Akun baru: {nama} ({kelas})")
            return self._send_json(200, {"token": tok, "username": u, "role": "siswa", "fullName": nama, "kelas": kelas})

        sess = self._auth_session()
        if not sess:
            return self._send_json(401, {"error": "Sesi berakhir, silakan login ulang."})

        if path == "/api/log":
            add_log(sess["username"], sess["role"], str(body.get("action", "AKTIVITAS")), str(body.get("detail", "")))
            return self._send_json(200, {"ok": True})

        if path == "/api/student/submit" and sess["role"] == "siswa":
            jalur = str(body.get("jalur", "Pemula")).strip()
            sp = int(body.get("skorPraktik", 0))
            sk = int(body.get("skorKuis", 0))
            na = int(body.get("nilaiAkhir", 0))
            xp_val = int(body.get("xp", 0))
            rules_txt = str(body.get("rules", ""))
            conn = get_conn()
            conn.execute(
                """INSERT INTO students(username, nama, kelas, jalur, skor_praktik, skor_kuis, nilai_akhir, xp, rules, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(username) DO UPDATE SET
                     jalur=excluded.jalur, skor_praktik=excluded.skor_praktik,
                     skor_kuis=excluded.skor_kuis, nilai_akhir=excluded.nilai_akhir,
                     xp=excluded.xp, rules=excluded.rules, updated_at=excluded.updated_at""",
                (sess["username"], sess["full_name"], sess["kelas"], jalur, sp, sk, na, xp_val, rules_txt, now_str()),
            )
            conn.commit()
            conn.close()
            add_log(sess["username"], "siswa", "SELESAI_KUIS", f"Nilai Akhir: {na} ({jalur})")
            return self._send_json(200, {"ok": True})

        if path == "/api/guru/settings" and sess["role"] in ("guru", "admin"):
            conn = get_conn()
            if "classCode" in body:
                conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('class_code', ?)", (str(body["classCode"]).strip(),))
            conn.commit()
            conn.close()
            add_log(sess["username"], sess["role"], "UBAH_KODE_KELAS", str(body.get("classCode", "")))
            return self._send_json(200, {"ok": True})

        if path == "/api/admin/users" and sess["role"] == "admin":
            op = body.get("op")
            conn = get_conn()
            if op == "add":
                u = str(body.get("username", "")).strip()
                p = str(body.get("password", "")).strip()
                fn = str(body.get("fullName", u)).strip()
                kl = str(body.get("kelas", "-")).strip()
                r = str(body.get("role", "siswa")).strip()
                if u and p and r in ("admin", "guru", "siswa"):
                    conn.execute(
                        "INSERT OR REPLACE INTO users(username, full_name, kelas, pass_hash, role, active, created_at) VALUES (?,?,?,?,?,1,?)",
                        (u, fn, kl, hash_pw(p), r, now_str()),
                    )
                    if r == "siswa":
                        conn.execute(
                            "INSERT OR IGNORE INTO students(username, nama, kelas, jalur, updated_at) VALUES (?,?,?,'Pemula',?)",
                            (u, fn, kl, now_str()),
                        )
                    add_log(sess["username"], "admin", "TAMBAH_USER", f"{u} ({r})")
            elif op == "toggle":
                uid = int(body.get("id", 0))
                row = conn.execute("SELECT username, active FROM users WHERE id=?", (uid,)).fetchone()
                if row and row["username"] != "admin":
                    conn.execute("UPDATE users SET active=? WHERE id=?", (0 if row["active"] else 1, uid))
                    add_log(sess["username"], "admin", "UBAH_AKSES", row["username"])
            elif op == "delete":
                uid = int(body.get("id", 0))
                row = conn.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
                if row and row["username"] != "admin":
                    conn.execute("DELETE FROM users WHERE id=?", (uid,))
                    conn.execute("DELETE FROM students WHERE username=?", (row["username"],))
                    add_log(sess["username"], "admin", "HAPUS_USER", row["username"])
            conn.commit()
            conn.close()
            return self._send_json(200, {"ok": True})

        if path == "/api/admin/clear-data" and sess["role"] == "admin":
            conn = get_conn()
            conn.execute("DELETE FROM students")
            conn.execute("DELETE FROM access_logs")
            conn.commit()
            conn.close()
            add_log(sess["username"], "admin", "BERSIHKAN_DATA", "Menghapus data nilai siswa & log lama")
            return self._send_json(200, {"ok": True})

        return self._send_json(404, {"error": "Endpoint tidak ditemukan"})


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


if __name__ == "__main__":
    init_db()
    lan_ip = get_lan_ip()
    print("=" * 60)
    print("  LABNET SHIELD SERVER AKTIF (DATABASE SQLITE NYATA)")
    print(f"  Lokal (PC Guru) : http://localhost:{PORT}")
    print(f"  Jaringan Lab    : http://{lan_ip}:{PORT}")
    print(f"  Database SQLite : {DB_PATH}")
    print("=" * 60)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
