"""
LabNet Shield - Local Lab Server (Zero-Dependency Python + SQLite)
Opsional untuk jaringan lokal lab sekolah (LAN/Wi-Fi tanpa internet).
Untuk hosting online statis, folder ini sudah siap di Vercel via index.html + assets/.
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
PORT = int(os.environ.get("PORT", "8000"))

SESSIONS = {}  # token -> {"username": str, "role": str}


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
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            pass_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','guru','siswa')),
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            kelas TEXT NOT NULL,
            jalur TEXT NOT NULL,
            skor_praktik INTEGER NOT NULL DEFAULT 0,
            skor_kuis INTEGER NOT NULL DEFAULT 0,
            nilai_akhir INTEGER NOT NULL DEFAULT 0,
            xp INTEGER NOT NULL DEFAULT 0,
            rules TEXT NOT NULL DEFAULT '',
            is_dummy INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            UNIQUE(nama, kelas)
        );
        CREATE TABLE IF NOT EXISTS access_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT NOT NULL,
            username TEXT NOT NULL,
            role TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT NOT NULL
        );
        """
    )

    cur.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('class_code', 'TKJ2026')")

    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO users(username, pass_hash, role, active, created_at) VALUES (?,?,?,?,?)",
            [
                ("admin", hash_pw("admin123"), "admin", 1, now_str()),
                ("guru", hash_pw("guru123"), "guru", 1, now_str()),
                ("andi_tkj1", hash_pw("123456"), "siswa", 1, now_str()),
                ("siti_tkj1", hash_pw("123456"), "siswa", 1, now_str()),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 0:
        seed_students(cur)

    conn.commit()
    conn.close()


def seed_students(cur):
    dummies = [
        ("Andi Pratama", "XI TKJ 1", "Pengayaan", 100, 100, 100, 120, "#0[input:Admin->winbox=accept]; #1[input:LAN->winbox=drop]", 1, "07/12/2026 08:15"),
        ("Siti Rahmawati", "XI TKJ 1", "Reguler", 100, 80, 90, 90, "#0[input:Admin->winbox=accept]; #1[forward:LAN->badweb=drop]", 1, "07/12/2026 08:22"),
        ("Bagas Saputra", "XI TKJ 1", "Pemula", 67, 80, 74, 60, "#0[input:LAN->ping=drop]", 1, "07/12/2026 08:30"),
        ("Nadia Kusuma", "XI TKJ 1", "Reguler", 100, 80, 90, 95, "#0[input:Admin->winbox=accept]; #1[input:LAN->winbox=drop]", 1, "07/12/2026 08:40"),
        ("Rizky Hidayat", "XI TKJ 2", "Pemula", 33, 60, 47, 25, "#0[input:LAN->winbox=drop] (Admin Terkunci)", 1, "07/12/2026 09:05"),
        ("Dewi Lestari", "XI TKJ 2", "Pengayaan", 100, 100, 100, 130, "#0[input:Admin->winbox=accept]; #4[input:LAN->telnet=drop]", 1, "07/12/2026 09:12"),
        ("Fajar Nugroho", "XI TKJ 2", "Reguler", 67, 80, 74, 55, "#0[input:Admin->winbox=accept]; #1[input:LAN->ping=drop]", 1, "07/12/2026 09:20"),
        ("Aulia Putri", "XI TKJ 2", "Pemula", 100, 60, 80, 85, "#0[input:Admin->winbox=accept]; #1[forward:LAN->badweb=drop]", 1, "07/12/2026 09:33"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO students
           (nama, kelas, jalur, skor_praktik, skor_kuis, nilai_akhir, xp, rules, is_dummy, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        dummies,
    )
    cur.executemany(
        "INSERT INTO access_logs(time, username, role, action, detail) VALUES (?,?,?,?,?)",
        [
            ("07/12/2026 08:05", "guru", "guru", "LOGIN_GURU", "Memantau kelas XI TKJ 1"),
            ("07/12/2026 08:15", "Andi Pratama", "siswa", "SELESAI_KUIS", "Nilai Akhir: 100 (Pengayaan)"),
            ("07/12/2026 08:30", "Bagas Saputra", "siswa", "SELESAI_PRAKTIK", "Skor Praktik: 67 (Pemula)"),
            ("07/12/2026 09:05", "Rizky Hidayat", "siswa", "SELESAI_KUIS", "Nilai Akhir: 47 (Belum Tuntas)"),
            ("07/12/2026 09:12", "Dewi Lestari", "siswa", "SELESAI_KUIS", "Nilai Akhir: 100 (Pengayaan)"),
        ],
    )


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
            tok = auth[7:].strip()
            return SESSIONS.get(tok)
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
            users = [dict(r) for r in conn.execute("SELECT id, username, role, active, created_at FROM users ORDER BY id ASC").fetchall()]
            logs = [dict(r) for r in conn.execute("SELECT * FROM access_logs ORDER BY id DESC LIMIT 150").fetchall()]
            students = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY id DESC").fetchall()]
            settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings").fetchall()}
            conn.close()
            return self._send_json(200, {"users": users, "logs": logs, "students": students, "settings": settings})

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = os.path.abspath(os.path.join(BASE_DIR, rel))
        if os.path.commonpath([BASE_DIR, target]) != BASE_DIR or not os.path.isfile(target):
            self.send_error(404, "Not Found")
            return
        if os.path.basename(target).endswith((".db", ".py", ".bat")):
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

        if path == "/api/login/staff":
            u = str(body.get("username", "")).strip()
            p = str(body.get("password", "")).strip()
            role = str(body.get("role", "")).strip()
            conn = get_conn()
            row = conn.execute(
                "SELECT id, username, pass_hash, role, active FROM users WHERE username=? AND role=?",
                (u, role),
            ).fetchone()
            conn.close()
            if not row or not row["active"] or row["pass_hash"] != hash_pw(p):
                add_log(u or "unknown", role or "unknown", "LOGIN_GAGAL", "Kredensial salah atau akun nonaktif")
                return self._send_json(401, {"error": "Username atau password salah!"})
            tok = secrets.token_hex(24)
            SESSIONS[tok] = {"username": row["username"], "role": row["role"]}
            add_log(row["username"], row["role"], f"LOGIN_{row['role'].upper()}", "Masuk ke dashboard")
            return self._send_json(200, {"token": tok, "username": row["username"], "role": row["role"]})

        if path == "/api/login/student":
            nama = str(body.get("nama", "")).strip()
            kelas = str(body.get("kelas", "")).strip()
            jalur = str(body.get("jalur", "Pemula")).strip()
            code = str(body.get("classCode", "")).strip()
            if not nama or not kelas:
                return self._send_json(400, {"error": "Nama dan kelas wajib diisi"})
            conn = get_conn()
            c_row = conn.execute("SELECT value FROM settings WHERE key='class_code'").fetchone()
            conn.close()
            expected_code = c_row["value"] if c_row else ""
            if expected_code and code.upper() != expected_code.upper():
                add_log(nama, "siswa", "LOGIN_GAGAL", f"Kode kelas salah ({code})")
                return self._send_json(403, {"error": "Kode kelas salah! Minta kode kelas ke guru."})
            add_log(nama, "siswa", "LOGIN_SISWA", f"Masuk jalur {jalur} ({kelas})")
            return self._send_json(200, {"ok": True})

        if path == "/api/log":
            add_log(
                str(body.get("user", "anon")),
                str(body.get("role", "siswa")),
                str(body.get("action", "AKTIVITAS")),
                str(body.get("detail", "")),
            )
            return self._send_json(200, {"ok": True})

        if path == "/api/student/submit":
            nama = str(body.get("nama", "")).strip()
            kelas = str(body.get("kelas", "")).strip()
            jalur = str(body.get("jalur", "Pemula")).strip()
            sp = int(body.get("skorPraktik", 0))
            sk = int(body.get("skorKuis", 0))
            na = int(body.get("nilaiAkhir", 0))
            xp_val = int(body.get("xp", 0))
            rules_txt = str(body.get("rules", ""))
            if not nama or not kelas:
                return self._send_json(400, {"error": "Data siswa tidak lengkap"})
            conn = get_conn()
            conn.execute(
                """INSERT INTO students(nama, kelas, jalur, skor_praktik, skor_kuis, nilai_akhir, xp, rules, is_dummy, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,0,?)
                   ON CONFLICT(nama, kelas) DO UPDATE SET
                     jalur=excluded.jalur, skor_praktik=excluded.skor_praktik,
                     skor_kuis=excluded.skor_kuis, nilai_akhir=excluded.nilai_akhir,
                     xp=excluded.xp, rules=excluded.rules, is_dummy=0, updated_at=excluded.updated_at""",
                (nama, kelas, jalur, sp, sk, na, xp_val, rules_txt, now_str()),
            )
            conn.commit()
            conn.close()
            add_log(nama, "siswa", "SELESAI_KUIS", f"Nilai Akhir: {na} ({jalur})")
            return self._send_json(200, {"ok": True})

        sess = self._auth_session()
        if not sess:
            return self._send_json(401, {"error": "Unauthorized"})

        if path == "/api/guru/settings" and sess["role"] in ("guru", "admin"):
            conn = get_conn()
            if "classCode" in body:
                conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('class_code', ?)", (str(body["classCode"]).strip(),))
            conn.commit()
            conn.close()
            add_log(sess["username"], sess["role"], "UBAH_KODE_KELAS", str(body.get("classCode", "")))
            return self._send_json(200, {"ok": True})

        if path == "/api/guru/clear-dummy" and sess["role"] in ("guru", "admin"):
            conn = get_conn()
            conn.execute("DELETE FROM students WHERE is_dummy=1")
            conn.commit()
            conn.close()
            add_log(sess["username"], sess["role"], "HAPUS_DUMMY", "Membersihkan data dummy untuk kelas nyata")
            return self._send_json(200, {"ok": True})

        if path == "/api/admin/users" and sess["role"] == "admin":
            op = body.get("op")
            conn = get_conn()
            if op == "add":
                u = str(body.get("username", "")).strip()
                p = str(body.get("password", "")).strip()
                r = str(body.get("role", "siswa")).strip()
                if u and p and r in ("admin", "guru", "siswa"):
                    conn.execute(
                        "INSERT OR REPLACE INTO users(username, pass_hash, role, active, created_at) VALUES (?,?,?,1,?)",
                        (u, hash_pw(p), r, now_str()),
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
                    add_log(sess["username"], "admin", "HAPUS_USER", row["username"])
            conn.commit()
            conn.close()
            return self._send_json(200, {"ok": True})

        if path == "/api/admin/reset-dummy" and sess["role"] == "admin":
            conn = get_conn()
            conn.execute("DELETE FROM students")
            conn.execute("DELETE FROM access_logs")
            seed_students(conn.cursor())
            conn.commit()
            conn.close()
            add_log(sess["username"], "admin", "RESET_DB", "Memulihkan database dummy awal")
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
    print("  LABNET SHIELD SERVER AKTIF (MODE LAB LOKAL + SQLITE)")
    print(f"  Lokal (PC Guru) : http://localhost:{PORT}")
    print(f"  Jaringan Lab    : http://{lan_ip}:{PORT}")
    print(f"  Database SQLite : {DB_PATH}")
    print("=" * 60)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
