import os, re, secrets, sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path
from flask import Flask, request, redirect, session, jsonify, render_template, abort, flash
from werkzeug.security import generate_password_hash, check_password_hash

BASE = Path(__file__).parent
DB = BASE / "vending_multi.db"
KEY = BASE / "secret.key"
SALDO_AWAL = 50000      
SALDO_MIN = 100000       
if not KEY.exists():
    KEY.write_text(secrets.token_hex(32))
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or KEY.read_text()


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def rp(n):
    return "Rp " + f"{int(n):,}".replace(",", ".")


app.jinja_env.filters["rp"] = rp


def get_saldo(c):
    return int(c.execute("SELECT value FROM settings WHERE key='saldo'").fetchone()[0])


def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY,username TEXT UNIQUE,password TEXT);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT,price INTEGER,stock INTEGER,emoji TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY,invoice TEXT,total INTEGER,paid INTEGER,change_amt INTEGER,created TEXT);
        CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY,sale_id INTEGER,product TEXT,price INTEGER,qty INTEGER);""")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('saldo',?)", (str(SALDO_AWAL),))
        if not c.execute("SELECT 1 FROM admins").fetchone():
            c.execute("INSERT INTO admins(username,password) VALUES('admin',?)", (generate_password_hash("admin123"),))
        if not c.execute("SELECT 1 FROM products").fetchone():
            c.executemany("INSERT INTO products(code,name,price,stock,emoji) VALUES(?,?,?,?,?)", [
                ("A1", "Air Mineral", 5000, 12, "💧"), ("A2", "Teh Botol", 6000, 10, "🧃"), ("A3", "Kopi Susu", 12000, 8, "☕"), ("A4", "Susu Cokelat", 9000, 7, "🥛"),
                ("B1", "Keripik Kentang", 10000, 9, "🥔"), ("B2", "Roti Cokelat", 8000, 6, "🍫"), ("B3", "Biskuit", 7000, 11, "🍪"), ("B4", "Permen Mint", 3000, 15, "🍬"),
                ("C1", "Jus Jeruk", 10000, 5, "🍊"), ("C2", "Soda", 8000, 8, "🥤"), ("C3", "Mi Instan", 4500, 10, "🍜"), ("C4", "Wafer", 5000, 2, "🍫")])


def admin_only(fn):
    @wraps(fn)
    def w(*a, **k):
        return fn(*a, **k) if session.get("admin") else redirect("/login")
    return w


@app.context_processor
def ctx():
    session.setdefault("csrf", secrets.token_hex(16))
    return dict(csrf=session["csrf"])


@app.before_request
def check_csrf():
    if request.method == "POST" and request.path != "/api/buy":
        if not secrets.compare_digest(request.form.get("csrf", ""), session.get("csrf", "x")):
            abort(400, "Sesi tidak valid, muat ulang halaman.")



@app.route("/")
def home():
    with db() as c:
        ps = [dict(p) for p in c.execute("SELECT * FROM products ORDER BY code")]
    return render_template("index.html", products=ps)


class Fail(Exception):
    def __init__(self, msg, code=400, refund=False):
        super().__init__(msg)
        self.code, self.refund = code, refund


@app.route("/api/buy", methods=["POST"])
def buy():
    """Bayar satu transaksi berisi BANYAK produk. Semua langkah atomik (gagal = tidak ada yang berubah)."""
    d = request.get_json(silent=True) or {}
    try:
        paid, items = int(d["paid"]), {}
        for it in d["items"]:
            pid, qty = int(it["id"]), int(it["qty"])
            if qty < 1:
                raise ValueError
            items[pid] = items.get(pid, 0) + qty
        if not items or paid < 0:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Data pembayaran tidak valid"), 400
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        rows, total = {}, 0
        for pid, qty in items.items():
            p = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
            if not p:
                raise Fail("Produk tidak ditemukan", 404)
            if p["stock"] < qty:
                raise Fail(f"Stok {p['name']} tidak cukup (sisa {p['stock']})", 409)
            rows[pid], total = p, total + p["price"] * qty
        if paid < total:
            raise Fail(f"Uang kurang {rp(total - paid)}")
        change = paid - total
        if change > get_saldo(c):                      
            raise Fail("Saldo kembalian mesin tidak cukup. Transaksi dibatalkan, uang dikembalikan.", 409, True)
        now = datetime.now()
        inv = "VD-" + now.strftime("%y%m%d%H%M%S%f")
        sid = c.execute("INSERT INTO sales(invoice,total,paid,change_amt,created) VALUES(?,?,?,?,?)",
                        (inv, total, paid, change, now.strftime("%d-%m-%Y %H:%M:%S"))).lastrowid
        out = []
        for pid, qty in items.items():
            p = rows[pid]
            c.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, pid))
            c.execute("INSERT INTO sale_items(sale_id,product,price,qty) VALUES(?,?,?,?)", (sid, p["name"], p["price"], qty))
            out.append(dict(id=pid, name=p["name"], emoji=p["emoji"], qty=qty, stock=p["stock"] - qty))
        c.execute("UPDATE settings SET value=CAST(value AS INTEGER)+? WHERE key='saldo'", (total,))
        c.commit()
    except Fail as e:
        c.rollback()
        return jsonify(error=str(e), refund=e.refund), e.code
    finally:
        c.close()
    return jsonify(invoice=inv, total=total, change=change, items=out)






@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        with db() as c:
            a = c.execute("SELECT * FROM admins WHERE username=?", (request.form.get("username", ""),)).fetchone()
        if a and check_password_hash(a["password"], request.form.get("password", "")):
            session["admin"] = a["username"]
            return redirect("/admin/products")
        flash("Login gagal. Username atau password salah.", "err")
    return render_template("login.html")


@app.route("/logout")                 
def logout():
    session.clear()
    return redirect("/")



@app.route("/admin/products")                                   
@admin_only
def products():
    with db() as c:
        rows = c.execute("SELECT * FROM products ORDER BY code").fetchall()
    return render_template("products.html", rows=rows)


@app.route("/admin/products/new", methods=["GET", "POST"])      
@app.route("/admin/products/<int:pid>", methods=["GET", "POST"])  
@admin_only
def product_form(pid=None):
    with db() as c:
        p = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone() if pid else None
    if pid and not p:
        abort(404)
    if request.method == "POST":
        f = request.form
        try:
            price, stock = int(f["price"]), int(f["stock"])
        except (KeyError, ValueError):
            price = stock = -1
        code = f.get("code", "").upper().strip()
        if not re.fullmatch(r"[A-Z0-9]{1,4}", code) or not f.get("name", "").strip() or price <= 0 or stock < 0:
            flash("Data tidak valid: kode 1-4 huruf/angka, nama wajib diisi, harga > 0, stok tidak boleh negatif.", "err")
        else:
            vals = (code, f["name"].strip(), price, stock, f.get("emoji", "").strip() or "📦")
            try:
                with db() as c:
                    if pid:
                        c.execute("UPDATE products SET code=?,name=?,price=?,stock=?,emoji=? WHERE id=?", (*vals, pid))
                    else:
                        c.execute("INSERT INTO products(code,name,price,stock,emoji) VALUES(?,?,?,?,?)", vals)
                flash("Produk berhasil diubah." if pid else "Produk berhasil ditambahkan.", "ok")
                return redirect("/admin/products")
            except sqlite3.IntegrityError:
                flash(f"Kode slot {code} sudah dipakai produk lain.", "err")
        p = {"code": code, "name": f.get("name"), "price": f.get("price"), "stock": f.get("stock"), "emoji": f.get("emoji")}
    return render_template("form.html", p=p, editing=bool(pid))


@app.route("/admin/products/<int:pid>/delete", methods=["POST"])   
@admin_only
def delete(pid):
    with db() as c:
        gone = c.execute("DELETE FROM products WHERE id=?", (pid,)).rowcount
    flash("Produk berhasil dihapus." if gone else "Produk tidak ditemukan.", "ok" if gone else "err")
    return redirect("/admin/products")



@app.route("/admin/balance", methods=["GET", "POST"])
@admin_only
def balance():
    with db() as c:
        if request.method == "POST":
            try:
                n = int(request.form.get("amount", ""))
            except ValueError:
                n = 0
            take = request.form.get("action") == "take"
            if n <= 0:
                flash("Nominal tidak valid.", "err")
            elif take and n > get_saldo(c):
                flash("Saldo tidak cukup.", "err")
            else:
                c.execute("UPDATE settings SET value=CAST(value AS INTEGER)+? WHERE key='saldo'", (-n if take else n,))
                flash(f"Saldo berhasil {'diambil' if take else 'ditambah'}.", "ok")
            return redirect("/admin/balance")
        saldo = get_saldo(c)
    return render_template("balance.html", saldo=saldo, low=saldo < SALDO_MIN, minimum=SALDO_MIN)



@app.route("/admin/history")
@admin_only
def history():
    with db() as c:
        rows = c.execute("""SELECT s.*,(SELECT group_concat(product||' x'||qty,', ') FROM sale_items WHERE sale_id=s.id) AS items
                            FROM sales s ORDER BY s.id DESC""").fetchall()
        top = c.execute("SELECT product,SUM(qty) n FROM sale_items GROUP BY product ORDER BY n DESC LIMIT 1").fetchone()
    return render_template("history.html", rows=rows, total=sum(r["total"] for r in rows), top=top)


init()
if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
