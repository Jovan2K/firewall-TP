"""
LabNet Shield - Vercel Serverless API Backend (Supabase PostgreSQL REST)
Zero external pip dependencies (Python stdlib only).
Environment Variables di Vercel:
- SUPABASE_URL         : https://xxxx.supabase.co
- SUPABASE_SERVICE_KEY : Service Role / Secret Key Supabase
- SESSION_SECRET       : (Opsional) string acak untuk tanda tangan token
"""

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = (os.environ.get("SUPABASE_SERVICE_KEY", "") or os.environ.get("SUPABASE_ANON_KEY", "")).strip()
TOKEN_SECRET = (os.environ.get("SESSION_SECRET") or SUPABASE_KEY or "labnet_fallback_secret_2026").encode("utf-8")


def key_role_warning() -> str:
    if SUPABASE_KEY.startswith("sb_publishable_"):
        return "Env SUPABASE_SERVICE_KEY masih berisi Publishable key (sb_publishable_...). Ganti dengan Secret key (sb_secret_...) atau service_role key dari Supabase -> Settings -> API."
    if SUPABASE_KEY.startswith("eyJ") and SUPABASE_KEY.count(".") >= 2:
        try:
            seg = SUPABASE_KEY.split(".")[1]
            seg += "=" * (-len(seg) % 4)
            claims = json.loads(base64.urlsafe_b64decode(seg).decode("utf-8"))
            if claims.get("role") == "anon":
                return "Env SUPABASE_SERVICE_KEY masih berisi key 'anon' (public). Ganti dengan key 'service_role' (secret) di Supabase -> Settings -> API."
        except Exception:
            pass
    return ""


def hash_pw(pw: str) -> str:
    return hashlib.sha256(("labnet_salt_2026:" + pw).encode("utf-8")).hexdigest()


def make_token(user_dict: dict) -> str:
    payload = {
        "username": user_dict["username"],
        "role": user_dict["role"],
        "full_name": user_dict.get("full_name") or user_dict["username"],
        "kelas": user_dict.get("kelas") or "-",
        "exp": int(time.time()) + 43200,  # 12 jam
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(TOKEN_SECRET, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_token(token: str):
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(TOKEN_SECRET, b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        pad = "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def sb_req(path: str, method: str = "GET", body=None, prefer: str = None):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL atau SUPABASE_SERVICE_KEY belum diatur di Environment Variables Vercel.")
    url = f"{SUPABASE_URL}/rest/v1/{path.lstrip('/')}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    # Secret key baru Supabase (sb_secret_...) tidak memakai header Authorization Bearer
    if not SUPABASE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if prefer:
        headers["Prefer"] = prefer
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            err_obj = json.loads(raw)
        except Exception:
            err_obj = {"message": raw}
        return e.code, err_obj


def sb_err_msg(res, status: int) -> str:
    if isinstance(res, dict):
        return str(res.get("message") or res.get("error") or res.get("hint") or res)
    return f"HTTP {status}: {res}"


def ensure_initial_staff():
    """Pastikan akun admin & guru awal serta kode kelas tersedia tanpa dummy siswa."""
    st, rows = sb_req("users?username=in.(admin,guru)&select=username")
    if st != 200 or not isinstance(rows, list):
        return
    existing = {r["username"] for r in rows}
    to_add = []
    if "admin" not in existing:
        to_add.append({
            "username": "admin",
            "full_name": "Administrator Sistem",
            "kelas": "-",
            "pass_hash": hash_pw("admin123"),
            "role": "admin",
            "active": True,
        })
    if "guru" not in existing:
        to_add.append({
            "username": "guru",
            "full_name": "Guru Pengampu TKJ",
            "kelas": "-",
            "pass_hash": hash_pw("guru123"),
            "role": "guru",
            "active": True,
        })
    if to_add:
        sb_req("users?on_conflict=username", "POST", to_add, prefer="resolution=ignore-duplicates")
    sb_req("settings?on_conflict=key", "POST", [{"key": "class_code", "value": "TKJ2026"}], prefer="resolution=ignore-duplicates")


def add_log(username: str, role: str, action: str, detail: str):
    try:
        sb_req("access_logs", "POST", {"username": username, "role": role, "action": action, "detail": detail})
    except Exception:
        pass


class handler(BaseHTTPRequestHandler):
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
        return json.loads(self.rfile.read(length).decode("utf-8", errors="ignore"))

    def _auth_session(self):
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return verify_token(auth[7:].strip())
        return None

    def _route_path(self) -> str:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        route = qs.get("route", [""])[0].strip()
        if route:
            return route if route.startswith("/") else "/" + route
        return parsed.path

    def do_OPTIONS(self):
        self._send_json(200, {"ok": True})

    def do_GET(self):
        path = self._route_path()

        if not SUPABASE_URL or not SUPABASE_KEY:
            if path == "/api/health":
                return self._send_json(200, {"ok": False, "mode": "unconfigured", "error": "Env SUPABASE_URL / SUPABASE_SERVICE_KEY belum diisi di Vercel."})
            return self._send_json(500, {"error": "Konfigurasi Supabase belum diisi di Environment Variables Vercel."})

        try:
            if path == "/api/health":
                key_warn = key_role_warning()
                if key_warn:
                    return self._send_json(500, {"ok": False, "mode": "error", "error": key_warn})
                ensure_initial_staff()
                st_cfg, rows = sb_req("settings?key=eq.class_code&select=value")
                if st_cfg != 200:
                    msg = sb_err_msg(rows, st_cfg)
                    if "permission denied" in msg.lower():
                        msg += " — Pastikan Env SUPABASE_SERVICE_KEY di Vercel diisi key 'service_role' / Secret key (sb_secret_...), bukan anon/publishable, dan Redeploy Vercel."
                    return self._send_json(500, {"ok": False, "mode": "error", "error": f"Koneksi Supabase gagal: {msg}"})
                has_code = bool(rows and isinstance(rows, list) and rows[0].get("value"))
                return self._send_json(200, {"ok": True, "mode": "supabase", "requireCode": has_code})

            if path == "/api/students":
                sess = self._auth_session()
                if not sess or sess["role"] not in ("guru", "admin"):
                    return self._send_json(401, {"error": "Unauthorized"})
                st_stu, students = sb_req("students?select=*&order=id.desc")
                if st_stu != 200 or not isinstance(students, list):
                    return self._send_json(500, {"error": f"Gagal membaca tabel students: {sb_err_msg(students, st_stu)}"})
                st_cfg, cfg_rows = sb_req("settings?select=key,value")
                if st_cfg != 200 or not isinstance(cfg_rows, list):
                    return self._send_json(500, {"error": f"Gagal membaca tabel settings: {sb_err_msg(cfg_rows, st_cfg)}"})
                settings = {r["key"]: r["value"] for r in cfg_rows}
                return self._send_json(200, {"students": students, "settings": settings})

            if path == "/api/admin/overview":
                sess = self._auth_session()
                if not sess or sess["role"] != "admin":
                    return self._send_json(401, {"error": "Unauthorized"})
                st_u, users = sb_req("users?select=id,username,full_name,kelas,role,active,created_at&order=id.asc")
                st_l, logs = sb_req("access_logs?select=*&order=id.desc&limit=200")
                st_s, students = sb_req("students?select=*&order=id.desc")
                if st_u != 200 or not isinstance(users, list):
                    return self._send_json(500, {"error": f"Gagal membaca tabel users: {sb_err_msg(users, st_u)}"})
                return self._send_json(200, {
                    "users": users,
                    "logs": logs if isinstance(logs, list) else [],
                    "students": students if isinstance(students, list) else [],
                })

            return self._send_json(404, {"error": f"Endpoint tidak ditemukan: {path}"})
        except Exception as ex:
            return self._send_json(500, {"error": str(ex)})

    def do_POST(self):
        path = self._route_path()
        if not SUPABASE_URL or not SUPABASE_KEY:
            return self._send_json(500, {"error": "Konfigurasi Supabase belum diisi di Environment Variables Vercel."})

        try:
            body = self._read_json()
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON"})

        try:
            if path == "/api/login":
                ensure_initial_staff()
                u = str(body.get("username", "")).strip()
                p = str(body.get("password", "")).strip()
                if not u or not p:
                    return self._send_json(400, {"error": "Username dan password wajib diisi!"})
                q_u = urllib.parse.quote(u, safe="")
                _, rows = sb_req(f"users?username=eq.{q_u}&select=id,username,full_name,kelas,pass_hash,role,active")
                row = rows[0] if rows and isinstance(rows, list) else None
                if not row or not row.get("active") or row.get("pass_hash") != hash_pw(p):
                    add_log(u or "unknown", "unknown", "LOGIN_GAGAL", "Username/password salah atau akun nonaktif")
                    return self._send_json(401, {"error": "Username atau password salah!"})
                tok = make_token(row)
                add_log(row["username"], row["role"], f"LOGIN_{row['role'].upper()}", "Masuk melalui portal utama")
                return self._send_json(200, {
                    "token": tok,
                    "username": row["username"],
                    "role": row["role"],
                    "fullName": row.get("full_name") or row["username"],
                    "kelas": row.get("kelas") or "-",
                })

            if path == "/api/register":
                ensure_initial_staff()
                nama = str(body.get("nama", "")).strip()
                kelas = str(body.get("kelas", "")).strip()
                u = str(body.get("username", "")).strip()
                p = str(body.get("password", "")).strip()
                code = str(body.get("classCode", "")).strip()
                if not nama or not kelas or not u or not p:
                    return self._send_json(400, {"error": "Semua kolom wajib diisi!"})

                _, cfg_rows = sb_req("settings?key=eq.class_code&select=value")
                expected_code = cfg_rows[0]["value"] if cfg_rows and isinstance(cfg_rows, list) else ""
                if expected_code and code.upper() != expected_code.upper():
                    add_log(u, "siswa", "DAFTAR_GAGAL", f"Kode kelas salah ({code})")
                    return self._send_json(403, {"error": "Kode kelas salah! Minta kode kelas kepada guru."})

                q_u = urllib.parse.quote(u, safe="")
                _, exist = sb_req(f"users?username=eq.{q_u}&select=id")
                if exist and isinstance(exist, list) and len(exist) > 0:
                    return self._send_json(409, {"error": "Username sudah dipakai, gunakan username lain."})

                st_u, res_u = sb_req("users", "POST", {
                    "username": u, "full_name": nama, "kelas": kelas,
                    "pass_hash": hash_pw(p), "role": "siswa", "active": True,
                })
                if st_u not in (200, 201, 204):
                    return self._send_json(500, {"error": f"Gagal membuat akun di database: {sb_err_msg(res_u, st_u)}"})

                st_st, res_st = sb_req("students?on_conflict=username", "POST", {
                    "username": u, "nama": nama, "kelas": kelas, "jalur": "Pemula",
                    "skor_praktik": 0, "skor_kuis": 0, "nilai_akhir": 0, "xp": 0, "rules": "Belum mulai praktik",
                }, prefer="resolution=merge-duplicates")
                if st_st not in (200, 201, 204):
                    return self._send_json(500, {"error": f"Gagal mendaftarkan profil siswa: {sb_err_msg(res_st, st_st)}"})
                add_log(u, "siswa", "DAFTAR_SISWA", f"Akun baru: {nama} ({kelas})")
                tok = make_token({"username": u, "role": "siswa", "full_name": nama, "kelas": kelas})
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
                st_sub, res_sub = sb_req("students?on_conflict=username", "POST", {
                    "username": sess["username"],
                    "nama": sess["full_name"],
                    "kelas": sess["kelas"],
                    "jalur": jalur,
                    "skor_praktik": sp,
                    "skor_kuis": sk,
                    "nilai_akhir": na,
                    "xp": xp_val,
                    "rules": rules_txt,
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }, prefer="resolution=merge-duplicates")
                if st_sub not in (200, 201, 204):
                    return self._send_json(500, {"error": f"Gagal menyimpan nilai ke Supabase: {sb_err_msg(res_sub, st_sub)}"})
                add_log(sess["username"], "siswa", "SELESAI_KUIS", f"Nilai Akhir: {na} ({jalur})")
                return self._send_json(200, {"ok": True})

            if path == "/api/guru/settings" and sess["role"] in ("guru", "admin"):
                if "classCode" in body:
                    st_set, res_set = sb_req("settings?on_conflict=key", "POST", {"key": "class_code", "value": str(body["classCode"]).strip()}, prefer="resolution=merge-duplicates")
                    if st_set not in (200, 201, 204):
                        return self._send_json(500, {"error": f"Gagal menyimpan kode kelas: {sb_err_msg(res_set, st_set)}"})
                    add_log(sess["username"], sess["role"], "UBAH_KODE_KELAS", str(body.get("classCode", "")))
                return self._send_json(200, {"ok": True})

            if path == "/api/admin/users" and sess["role"] == "admin":
                op = body.get("op")
                if op == "add":
                    u = str(body.get("username", "")).strip()
                    p = str(body.get("password", "")).strip()
                    fn = str(body.get("fullName", u)).strip()
                    kl = str(body.get("kelas", "-")).strip()
                    r = str(body.get("role", "siswa")).strip()
                    if u and p and r in ("admin", "guru", "siswa"):
                        sb_req("users?on_conflict=username", "POST", {
                            "username": u, "full_name": fn, "kelas": kl,
                            "pass_hash": hash_pw(p), "role": r, "active": True,
                        }, prefer="resolution=merge-duplicates")
                        if r == "siswa":
                            sb_req("students?on_conflict=username", "POST", {
                                "username": u, "nama": fn, "kelas": kl, "jalur": "Pemula",
                            }, prefer="resolution=ignore-duplicates")
                        add_log(sess["username"], "admin", "TAMBAH_USER", f"{u} ({r})")
                elif op == "toggle":
                    uid = int(body.get("id", 0))
                    _, rows = sb_req(f"users?id=eq.{uid}&select=username,active")
                    if rows and rows[0]["username"] != "admin":
                        sb_req(f"users?id=eq.{uid}", "PATCH", {"active": not rows[0]["active"]})
                        add_log(sess["username"], "admin", "UBAH_AKSES", rows[0]["username"])
                elif op == "delete":
                    uid = int(body.get("id", 0))
                    _, rows = sb_req(f"users?id=eq.{uid}&select=username")
                    if rows and rows[0]["username"] != "admin":
                        uname = urllib.parse.quote(rows[0]["username"], safe="")
                        sb_req(f"users?id=eq.{uid}", "DELETE")
                        sb_req(f"students?username=eq.{uname}", "DELETE")
                        add_log(sess["username"], "admin", "HAPUS_USER", rows[0]["username"])
                return self._send_json(200, {"ok": True})

            if path == "/api/admin/clear-data" and sess["role"] == "admin":
                sb_req("students?id=gt.0", "DELETE")
                sb_req("access_logs?id=gt.0", "DELETE")
                add_log(sess["username"], "admin", "BERSIHKAN_DATA", "Menghapus seluruh data nilai & log")
                return self._send_json(200, {"ok": True})

            return self._send_json(404, {"error": "Endpoint tidak ditemukan"})
        except Exception as ex:
            return self._send_json(500, {"error": str(ex)})
