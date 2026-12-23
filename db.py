"""Data layer for RiskTrail: SQLite storage, users, risks and the audit trail.

All queries are parameterised. Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes.
"""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta

ROLES = ("Admin", "Risk Owner", "Viewer")
CATEGORIES = ("Cybersecurity", "Operational", "Compliance", "Third-party", "Financial", "Strategic", "Privacy")
TREATMENTS = ("Mitigate", "Accept", "Transfer", "Avoid")
STATUSES = ("Open", "In treatment", "Accepted", "Closed")
FRAMEWORKS = ("NIST CSF 2.0", "ISO/IEC 27001:2022", "NIST SP 800-53", "SOX ITGC", "HIPAA", "PCI DSS", "CIS Controls")
LIKELIHOOD = {1: "Rare", 2: "Unlikely", 3: "Possible", 4: "Likely", 5: "Almost certain"}
IMPACT = {1: "Insignificant", 2: "Minor", 3: "Moderate", 4: "Major", 5: "Severe"}
PBKDF2_ITERATIONS = 240_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS risks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    category TEXT,
    department TEXT,
    owner_id INTEGER REFERENCES users(id),
    likelihood INTEGER NOT NULL,
    impact INTEGER NOT NULL,
    existing_controls TEXT,
    treatment TEXT,
    action_plan TEXT,
    action_due TEXT,
    res_likelihood INTEGER,
    res_impact INTEGER,
    frameworks TEXT,
    status TEXT NOT NULL DEFAULT 'Open',
    next_review TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    username TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_ref TEXT,
    details TEXT
);
"""

RISK_FIELDS = ("title", "description", "category", "department", "owner_id", "likelihood", "impact",
               "existing_controls", "treatment", "action_plan", "action_due", "res_likelihood", "res_impact",
               "frameworks", "status", "next_review")


# ---------------------------------------------------------------- scoring
def level(score):
    if score is None:
        return "-"
    if score >= 15:
        return "Critical"
    if score >= 10:
        return "High"
    if score >= 5:
        return "Medium"
    return "Low"


LEVEL_COLORS = {"Critical": "#B42318", "High": "#E07A1F", "Medium": "#E8B931", "Low": "#3F8F5A", "-": "#98A2B3"}


# ---------------------------------------------------------------- connection
def connect(path):
    """Open (and create if needed) the database. Use ':memory:' for demo sessions."""
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    con.commit()
    return con


def now():
    return datetime.now().isoformat(timespec="seconds")


def get_setting(con, key, default=""):
    row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(con, key, value):
    con.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))
    con.commit()


# ---------------------------------------------------------------- audit trail
def log(con, username, action, entity, entity_ref=None, details=None):
    con.execute("INSERT INTO audit_log(ts, username, action, entity, entity_ref, details) VALUES (?,?,?,?,?,?)",
                (now(), username, action, entity, entity_ref, json.dumps(details or {}, default=str)))
    con.commit()


def audit_entries(con, limit=500):
    return [dict(r) for r in con.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]


# ---------------------------------------------------------------- users
def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS).hex()


def password_problem(password):
    if len(password) < 12:
        return "Use at least 12 characters."
    if password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        return "Mix upper- and lower-case letters and at least one number."
    return None


def user_count(con):
    return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(con, username, full_name, role, password, actor="system"):
    assert role in ROLES
    salt = secrets.token_hex(16)
    con.execute("INSERT INTO users(username, full_name, role, pw_hash, salt, created_at) VALUES (?,?,?,?,?,?)",
                (username.strip().lower(), full_name.strip(), role, _hash(password, salt), salt, now()))
    con.commit()
    log(con, actor, "created user", "user", username.strip().lower(), {"role": role})


def authenticate(con, username, password):
    """Return the user row, or None. Locks the account after 5 failed attempts."""
    row = con.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),)).fetchone()
    if not row:
        _hash(password, secrets.token_hex(16))  # keep timing similar for unknown users
        return None, "Incorrect username or password."
    if not row["active"]:
        return None, "This account is disabled. Ask an administrator."
    if row["failed_logins"] >= 5:
        return None, "This account is locked after 5 failed attempts. Ask an administrator to reset it."
    if hmac.compare_digest(_hash(password, row["salt"]), row["pw_hash"]):
        con.execute("UPDATE users SET failed_logins = 0 WHERE id = ?", (row["id"],))
        con.commit()
        log(con, row["username"], "signed in", "session")
        return dict(row), None
    con.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE id = ?", (row["id"],))
    con.commit()
    log(con, row["username"], "failed sign-in", "session")
    return None, "Incorrect username or password."


def users(con):
    return [dict(r) for r in con.execute("SELECT id, username, full_name, role, active, failed_logins, created_at "
                                         "FROM users ORDER BY full_name")]


def update_user(con, user_id, actor, role=None, active=None, reset_lock=False, new_password=None):
    u = con.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    changes = {}
    if role is not None:
        con.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id)); changes["role"] = role
    if active is not None:
        con.execute("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id)); changes["active"] = bool(active)
    if reset_lock:
        con.execute("UPDATE users SET failed_logins = 0 WHERE id = ?", (user_id,)); changes["unlocked"] = True
    if new_password:
        salt = secrets.token_hex(16)
        con.execute("UPDATE users SET pw_hash = ?, salt = ?, failed_logins = 0 WHERE id = ?",
                    (_hash(new_password, salt), salt, user_id)); changes["password"] = "reset"
    con.commit()
    if changes:
        log(con, actor, "updated user", "user", u["username"], changes)


# ---------------------------------------------------------------- risks
def next_ref(con):
    row = con.execute("SELECT ref FROM risks ORDER BY id DESC LIMIT 1").fetchone()
    n = int(row["ref"].split("-")[1]) + 1 if row else 1
    return f"R-{n:03d}"


def add_risk(con, data, actor_id, actor_name):
    ref = next_ref(con)
    vals = [data.get(f) for f in RISK_FIELDS]
    con.execute(f"INSERT INTO risks(ref, {', '.join(RISK_FIELDS)}, created_by, created_at, updated_at) "
                f"VALUES (?, {', '.join('?' * len(RISK_FIELDS))}, ?, ?, ?)", [ref, *vals, actor_id, now(), now()])
    con.commit()
    log(con, actor_name, "created risk", "risk", ref, {"title": data.get("title")})
    return ref


def update_risk(con, risk_id, data, actor_name):
    old = dict(con.execute("SELECT * FROM risks WHERE id = ?", (risk_id,)).fetchone())
    changed = {f: {"from": old.get(f), "to": data.get(f)} for f in RISK_FIELDS
               if f in data and str(old.get(f) or "") != str(data.get(f) or "")}
    if not changed:
        return False
    sets = ", ".join(f"{f} = ?" for f in changed)
    con.execute(f"UPDATE risks SET {sets}, updated_at = ? WHERE id = ?",
                [data[f] for f in changed] + [now(), risk_id])
    con.commit()
    log(con, actor_name, "updated risk", "risk", old["ref"], changed)
    return True


def delete_risk(con, risk_id, actor_name):
    r = con.execute("SELECT ref, title FROM risks WHERE id = ?", (risk_id,)).fetchone()
    con.execute("DELETE FROM risks WHERE id = ?", (risk_id,))
    con.commit()
    log(con, actor_name, "deleted risk", "risk", r["ref"], {"title": r["title"]})


def risks(con):
    rows = con.execute("""SELECT r.*, u.full_name AS owner_name FROM risks r
                          LEFT JOIN users u ON u.id = r.owner_id ORDER BY r.id""").fetchall()
    out = []
    today = date.today().isoformat()
    for r in rows:
        d = dict(r)
        d["inherent"] = d["likelihood"] * d["impact"]
        d["residual"] = (d["res_likelihood"] * d["res_impact"]) if d["res_likelihood"] and d["res_impact"] else None
        d["inherent_level"] = level(d["inherent"])
        d["residual_level"] = level(d["residual"])
        d["current"] = d["residual"] if d["residual"] is not None else d["inherent"]
        d["current_level"] = level(d["current"])
        live = d["status"] != "Closed"
        d["review_overdue"] = bool(live and d["next_review"] and d["next_review"] < today)
        d["action_overdue"] = bool(live and d["treatment"] == "Mitigate" and d["action_due"]
                                   and d["action_due"] < today and d["status"] != "Accepted")
        out.append(d)
    return out


def can_edit(user, risk):
    return user["role"] == "Admin" or (user["role"] == "Risk Owner" and risk["owner_id"] == user["id"])


# ---------------------------------------------------------------- demo data
def seed_demo(con):
    """Fictional organisation and risks for the public demo. Never used for real installs."""
    set_setting(con, "org_name", "Northwind Manufacturing (demo)")
    demo_pw = "Demo-Password-2026"
    for u, n, r in (("admin", "Alex Morgan", "Admin"), ("jlee", "Jordan Lee", "Risk Owner"),
                    ("spatel", "Sam Patel", "Risk Owner"), ("auditor", "Casey Rivera", "Viewer")):
        create_user(con, u, n, r, demo_pw, actor="demo-seed")
    ids = {r["username"]: r["id"] for r in users(con)}
    t = date.today()
    d = lambda days: (t + timedelta(days=days)).isoformat()
    sample = [
        ("Ransomware encrypts production and ERP systems", "Cybersecurity", "IT", "jlee", 4, 5,
         "Endpoint protection; nightly backups", "Mitigate", "Test offline backup restores quarterly; segment OT network",
         d(25), 3, 4, "NIST CSF 2.0; CIS Controls", "In treatment", d(40)),
        ("Former employees keep access after leaving", "Cybersecurity", "HR / IT", "jlee", 4, 4,
         "Manual offboarding ticket", "Mitigate", "Automate account disable from HR separation event",
         d(-10), 2, 3, "ISO/IEC 27001:2022; SOX ITGC", "In treatment", d(-3)),
        ("Phishing leads to compromised email accounts", "Cybersecurity", "All staff", "spatel", 4, 4,
         "MFA on email; annual training", "Mitigate", "Quarterly phishing simulations; report button",
         d(60), 2, 4, "NIST CSF 2.0", "In treatment", d(90)),
        ("Key raw-material supplier suffers cyber incident", "Third-party", "Procurement", "spatel", 3, 4,
         "Supplier questionnaire at onboarding", "Mitigate", "Annual security review of critical suppliers",
         d(120), 3, 4, "ISO/IEC 27001:2022", "Open", d(30)),
        ("Shadow IT: unapproved cloud apps store company data", "Compliance", "Sales", "jlee", 3, 3,
         "Acceptable use policy", "Mitigate", "Discover SaaS usage; publish approved app list",
         d(45), 2, 2, "NIST CSF 2.0", "Open", d(14)),
        ("Legacy server cannot be patched", "Cybersecurity", "Production", "jlee", 3, 4,
         "Isolated VLAN; restricted access", "Accept", "Exception approved until replacement in Q3",
         None, 3, 3, "NIST SP 800-53", "Accepted", d(-20)),
        ("Payment fraud through supplier bank-detail change", "Financial", "Finance", "spatel", 3, 5,
         "Two-person approval for new vendors", "Mitigate", "Call-back verification on any bank-detail change",
         d(-5), 3, 5, "SOX ITGC", "In treatment", d(20)),
        ("Customer data exposed through misconfigured storage", "Privacy", "IT", "jlee", 2, 5,
         "Cloud storage set to private", "Mitigate", "Monthly configuration scan",
         d(30), 1, 4, "ISO/IEC 27001:2022", "Open", d(60)),
        ("Single IT administrator is a key-person dependency", "Operational", "IT", "spatel", 4, 3,
         "Some documentation", "Mitigate", "Cross-train backup admin; document runbooks",
         d(75), 2, 2, "NIST CSF 2.0", "Open", d(45)),
        ("Cyber insurance does not cover ransomware payments", "Financial", "Finance", "spatel", 2, 3,
         "Policy in place", "Transfer", "Review policy wording at renewal", d(150), 2, 2, "", "Open", d(150)),
        ("Old customer portal retired", "Operational", "Sales", "jlee", 2, 2, "Portal decommissioned", "Avoid",
         "Completed", None, 1, 1, "", "Closed", None),
    ]
    for (title, cat, dept, owner, l, i, ctrl, treat, plan, due, rl, ri, fw, status, review) in sample:
        add_risk(con, {"title": title, "description": "", "category": cat, "department": dept,
                       "owner_id": ids[owner], "likelihood": l, "impact": i, "existing_controls": ctrl,
                       "treatment": treat, "action_plan": plan, "action_due": due, "res_likelihood": rl,
                       "res_impact": ri, "frameworks": fw, "status": status, "next_review": review},
                 ids["admin"], "demo-seed")
    return demo_pw
