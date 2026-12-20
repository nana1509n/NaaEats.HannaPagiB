import os, secrets, sqlite3, time
from functools import wraps
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
# Secret diambil dari environment variable, tidak ditulis di source code
app.config.update(SECRET_KEY=os.environ["SECRET_KEY"],
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
DB = os.environ.get("DB_PATH", "data/naaeats.db")
gagal = {}  # username -> (jumlah gagal, waktu terakhir)

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def tutup(_):
    if "db" in g:
        g.db.close()

def run(sql, *args):
    cur = db().execute(sql, args)
    db().commit()
    return cur

def log(aksi):
    user = session.get("user", "-")
    run("INSERT INTO log(user, aksi) VALUES (?, ?)", user, aksi)
    app.logger.warning("user=%s aksi=%s", user, aksi)

def init_db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    run("CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, password TEXT, role TEXT)")
    run("CREATE TABLE IF NOT EXISTS menu(id INTEGER PRIMARY KEY, nama TEXT, harga INTEGER, deskripsi TEXT, tersedia INTEGER)")
    run("CREATE TABLE IF NOT EXISTS pesanan(id INTEGER PRIMARY KEY, user TEXT, meja INTEGER, isi TEXT, total INTEGER, status TEXT)")
    run("CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, waktu TEXT DEFAULT CURRENT_TIMESTAMP, user TEXT, aksi TEXT)")
    for role in ("admin", "kasir", "customer"):
        pw = os.environ[role.upper() + "_PASSWORD"]
        if len(pw) < 8:
            raise RuntimeError(f"Password {role} minimal 8 karakter")
        run("INSERT OR IGNORE INTO users VALUES (?, ?, ?)", role, generate_password_hash(pw), role)
    if not run("SELECT 1 FROM menu").fetchone():
        for m in [("Nasi Goreng Naa", 28000, "Telur, ayam suwir, kerupuk"),
                  ("Mie Ayam Bakso", 25000, "Bakso sapi dan pangsit"),
                  ("Es Teh Manis", 6000, "Teh melati dingin")]:
            run("INSERT INTO menu(nama, harga, deskripsi, tersedia) VALUES (?,?,?,1)", *m)

# Authentication dan authorization (RBAC)
def perlu(*roles):
    def deko(f):
        @wraps(f)
        def wrap(*a, **k):
            if "role" not in session:
                return redirect(url_for("login"))
            if session["role"] not in roles:
                log("AKSES DITOLAK " + request.path)
                abort(403)
            return f(*a, **k)
        return wrap
    return deko

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)

@app.template_filter("rp")
def rp(n):
    return "Rp" + f"{n:,}".replace(",", ".")

@app.errorhandler(403)
def ditolak(_):
    return render_template("denied.html"), 403

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nama = request.form["username"][:30]
        n, waktu = gagal.get(nama, (0, 0))
        if n >= 5 and time.time() - waktu < 60:
            flash("Terlalu banyak percobaan, tunggu 1 menit")
        else:
            u = run("SELECT * FROM users WHERE username=?", nama).fetchone()
            if u and check_password_hash(u["password"], request.form["password"]):
                gagal.pop(nama, None)
                session.clear()
                session.update(user=u["username"], role=u["role"])
                log("LOGIN")
                return redirect("/")
            gagal[nama] = (n + 1, time.time())
            log("LOGIN GAGAL " + nama)
            flash("Username atau password salah")
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/")
@perlu("admin", "kasir", "customer")
def menu():
    return render_template("menu.html", menu=run("SELECT * FROM menu").fetchall())

@app.post("/pesan")
@perlu("customer")
def pesan():
    isi, total = [], 0
    for m in run("SELECT * FROM menu WHERE tersedia=1").fetchall():
        q = request.form.get(f"q{m['id']}", 0, type=int)
        if 0 < q <= 50:
            isi.append(f"{m['nama']} x{q}")
            total += q * m["harga"]  # harga dihitung di server
    meja = request.form.get("meja", 0, type=int)
    if not isi or meja < 1:
        flash("Isi nomor meja dan jumlah pesanan")
        return redirect("/")
    run("INSERT INTO pesanan(user, meja, isi, total, status) VALUES (?,?,?,?,'Baru')",
        session["user"], meja, ", ".join(isi), total)
    log("PESAN")
    return redirect(url_for("pesanan"))

@app.get("/pesanan")
@perlu("admin", "kasir", "customer")
def pesanan():
    if session["role"] == "customer":
        data = run("SELECT * FROM pesanan WHERE user=? ORDER BY id DESC", session["user"])
    else:
        data = run("SELECT * FROM pesanan ORDER BY id DESC")
    return render_template("pesanan.html", data=data.fetchall())

@app.post("/pesanan/<int:id>")
@perlu("admin", "kasir")
def status(id):
    s = request.form["status"]
    if s not in ("Diproses", "Selesai", "Dibayar"):
        abort(400)
    run("UPDATE pesanan SET status=? WHERE id=?", s, id)
    log(f"STATUS pesanan {id} {s}")
    return redirect(url_for("pesanan"))

@app.get("/admin")
@perlu("admin")
def admin():
    return render_template("admin.html",
        menu=run("SELECT * FROM menu").fetchall(),
        pemasukan=run("SELECT COALESCE(SUM(total),0) FROM pesanan WHERE status='Dibayar'").fetchone()[0],
        logs=run("SELECT * FROM log ORDER BY id DESC LIMIT 20").fetchall())

@app.post("/admin/menu")
@app.post("/admin/menu/<int:id>")
@perlu("admin")
def simpan(id=None):
    f = request.form
    if id and f.get("hapus"):
        run("DELETE FROM menu WHERE id=?", id)
    else:
        nama, harga = f.get("nama", "").strip(), f.get("harga", 0, type=int)
        if not nama or harga <= 0:
            flash("Nama dan harga wajib diisi")
            return redirect(url_for("admin"))
        data = (nama, harga, f.get("deskripsi", ""), 1 if f.get("tersedia") else 0)
        if id:
            run("UPDATE menu SET nama=?, harga=?, deskripsi=?, tersedia=? WHERE id=?", *data, id)
        else:
            run("INSERT INTO menu(nama, harga, deskripsi, tersedia) VALUES (?,?,?,?)", *data)
    log("UBAH MENU")
    return redirect(url_for("admin"))

with app.app_context():
    init_db()
