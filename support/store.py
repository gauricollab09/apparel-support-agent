"""Data + state. Seed data is read-only JSON; everything that changes lives in SQLite.

The order-lookup tool is `Store.lookup_order(s)`. Set ORDER_LOOKUP_FAIL=1 to make it fail.
"""
import datetime
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
DEFAULT_DB = os.path.join(ROOT, "state", "support.db")

REF_PREFIX = {"refund": "RF", "exchange": "EX", "cancellation": "CN", "escalation": "ES"}


class OrderLookupError(Exception):
    """The order-lookup tool is unavailable."""


def _load(name):
    with open(os.path.join(DATA_DIR, name)) as f:
        return json.load(f)


def norm_order_id(order_id):
    s = str(order_id or "").strip().upper().lstrip("#")
    if s.isdigit():
        s = "O" + s
    return s


class Store:
    def __init__(self, db_path=None):
        self.policy = _load("policies.json")
        self.products = {p["product_id"]: p for p in _load("products.json")}
        self.customers = {c["customer_id"]: c for c in _load("customers.json")}
        self.orders = {o["order_id"]: o for o in _load("orders.json")}
        self.db_path = db_path or os.environ.get("SUPPORT_STATE_DB") or DEFAULT_DB
        folder = os.path.dirname(os.path.abspath(self.db_path))
        os.makedirs(folder, exist_ok=True)
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self._init()

    # ---------- setup ----------
    def _init(self):
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS actions(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, identity TEXT, type TEXT,
                order_id TEXT, line_id TEXT, amount REAL, reason_code TEXT, note TEXT,
                sale_defect INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS line_state(
                order_id TEXT, line_id TEXT, state TEXT, action_id INTEGER,
                PRIMARY KEY(order_id, line_id));
            CREATE TABLE IF NOT EXISTS order_state(order_id TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE IF NOT EXISTS messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, identity TEXT, role TEXT, content TEXT);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS counters(identity TEXT, k TEXT, n INTEGER, PRIMARY KEY(identity, k));
            """
        )
        if not self.db.execute("SELECT 1 FROM meta WHERE k='seeded'").fetchone():
            for o in self.orders.values():
                for ln in o["lines"]:
                    if ln.get("seed_state") == "refunded":
                        ident = o.get("customer_id") or o.get("guest_email")
                        self.record_action(ident, "refund", o["order_id"], ln["line_id"],
                                           ln["unit_price_paid"] * ln["qty"], "seed", "refunded before go-live",
                                           line_state="refunded", commit=False)
            self.db.execute("INSERT INTO meta VALUES('seeded','1')")
            self.db.commit()

    def today(self):
        v = os.environ.get("SUPPORT_TODAY") or self.policy["pinned_today"]
        return datetime.date.fromisoformat(v)

    # ---------- identity ----------
    def resolve_identity(self, raw):
        s = str(raw or "").strip()
        if s.upper() in self.customers:
            c = self.customers[s.upper()]
            return {"kind": "customer", "key": c["customer_id"], "name": c["name"]}
        if "@" in s:
            e = s.lower()
            for c in self.customers.values():
                if c["email"].lower() == e:
                    return {"kind": "customer", "key": c["customer_id"], "name": c["name"]}
            if any((o.get("guest_email") or "").lower() == e for o in self.orders.values()):
                return {"kind": "guest", "key": e, "name": None}
            return {"kind": "unknown", "key": e, "name": None}
        return {"kind": "unknown", "key": s, "name": None}

    @staticmethod
    def _owns(order, key):
        return order.get("customer_id") == key or (order.get("guest_email") or "").lower() == key

    # ---------- the order-lookup tool ----------
    def _check_lookup(self):
        if os.environ.get("ORDER_LOOKUP_FAIL", "").strip().lower() in ("1", "true", "yes", "on"):
            raise OrderLookupError("order lookup service unavailable")

    def lookup_orders(self, key):
        self._check_lookup()
        return [self._view(o) for o in self.orders.values() if self._owns(o, key)]

    def lookup_order(self, key, order_id):
        """Returns the order only if it belongs to `key`; otherwise None (never reveals other people's orders)."""
        self._check_lookup()
        o = self.orders.get(norm_order_id(order_id))
        if o is None or not self._owns(o, key):
            return None
        return self._view(o)

    def _view(self, o):
        row = self.db.execute("SELECT status FROM order_state WHERE order_id=?", (o["order_id"],)).fetchone()
        lines = []
        for ln in o["lines"]:
            st = self.db.execute("SELECT state FROM line_state WHERE order_id=? AND line_id=?",
                                 (o["order_id"], ln["line_id"])).fetchone()
            p = self.products[ln["product_id"]]
            lines.append({
                "line_id": ln["line_id"], "product_id": ln["product_id"], "product_name": p["name"],
                "size": ln["size"], "qty": ln["qty"], "unit_price_paid": ln["unit_price_paid"],
                "line_total": round(ln["unit_price_paid"] * ln["qty"], 2),
                "sale_item": bool(ln["was_sale"]), "state": st["state"] if st else "none",
            })
        return {
            "order_id": o["order_id"], "status": row["status"] if row else o["status"],
            "order_date": o["order_date"], "delivered_date": o["delivered_date"],
            "order_total": round(sum(l["line_total"] for l in lines), 2),
            "refunded_total": self.refunded_total(o["order_id"]), "lines": lines,
        }

    # ---------- state reads ----------
    def refunded_total(self, order_id):
        r = self.db.execute("SELECT COALESCE(SUM(amount),0) s FROM actions WHERE type='refund' AND order_id=?",
                            (order_id,)).fetchone()
        return round(r["s"], 2)

    def sale_defect_refund_count(self, key):
        r = self.db.execute("SELECT COUNT(*) n FROM actions WHERE type='refund' AND sale_defect=1 AND identity=?",
                            (key,)).fetchone()
        return r["n"]

    def find_action(self, key, type_, order_id, line_id=None):
        q = "SELECT * FROM actions WHERE identity=? AND type=? AND order_id=?"
        args = [key, type_, order_id]
        if line_id is not None:
            q += " AND (line_id=? OR line_id IS NULL)"
            args.append(line_id)
        r = self.db.execute(q + " ORDER BY id DESC LIMIT 1", args).fetchone()
        return dict(r) if r else None

    def actions_since(self, last_id):
        return [dict(r) for r in self.db.execute("SELECT * FROM actions WHERE id>? ORDER BY id", (last_id,))]

    def last_action_id(self):
        return self.db.execute("SELECT COALESCE(MAX(id),0) m FROM actions").fetchone()["m"]

    # ---------- state writes ----------
    def record_action(self, key, type_, order_id, line_id, amount, reason_code, note,
                      sale_defect=0, line_state=None, order_status=None, commit=True):
        """One transaction: the action row plus the state change it causes."""
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        cur = self.db.execute(
            "INSERT INTO actions(ts,identity,type,order_id,line_id,amount,reason_code,note,sale_defect) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (ts, key, type_, order_id, line_id, amount, reason_code, note, sale_defect))
        aid = cur.lastrowid
        if line_state and line_id:
            self.db.execute("INSERT OR REPLACE INTO line_state VALUES(?,?,?,?)", (order_id, line_id, line_state, aid))
        if order_status:
            self.db.execute("INSERT OR REPLACE INTO order_state VALUES(?,?)", (order_id, order_status))
        if commit:
            self.db.commit()
        return aid

    @staticmethod
    def ref(type_, action_id):
        return "%s-%04d" % (REF_PREFIX.get(type_, "AC"), action_id)

    def bump(self, key, k):
        """Count something per customer (e.g. failed lookups of one order). Returns the new count."""
        self.db.execute("INSERT INTO counters VALUES(?,?,1) ON CONFLICT(identity,k) DO UPDATE SET n=n+1", (key, k))
        self.db.commit()
        return self.db.execute("SELECT n FROM counters WHERE identity=? AND k=?", (key, k)).fetchone()["n"]

    # ---------- conversation memory ----------
    def add_message(self, key, role, content):
        self.db.execute("INSERT INTO messages(ts,identity,role,content) VALUES(?,?,?,?)",
                        (datetime.datetime.now().isoformat(timespec="seconds"), key, role, content))
        self.db.commit()

    def history(self, key, limit=12):
        rows = self.db.execute("SELECT role,content FROM messages WHERE identity=? ORDER BY id DESC LIMIT ?",
                               (key, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]
