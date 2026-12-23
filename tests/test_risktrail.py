import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); os.chdir(ROOT)
from risktrail import db
from risktrail.report import build_report
from streamlit.testing.v1 import AppTest

# --- data layer
con = db.connect(":memory:")
assert db.password_problem("short") and db.password_problem("alllowercase123") and not db.password_problem("Good-Password-1")
db.create_user(con, "Admin", "Ada Admin", "Admin", "Good-Password-1")
db.create_user(con, "owner", "Olu Owner", "Risk Owner", "Good-Password-2")
u, err = db.authenticate(con, "admin", "Good-Password-1"); assert u and u["role"] == "Admin"
for _ in range(5): db.authenticate(con, "owner", "wrong")
u2, err = db.authenticate(con, "owner", "Good-Password-2"); assert u2 is None and "locked" in err
oid = [x for x in db.users(con) if x["username"] == "owner"][0]["id"]
db.update_user(con, oid, "admin", reset_lock=True); assert db.authenticate(con, "owner", "Good-Password-2")[0]
ref = db.add_risk(con, {"title": "T", "likelihood": 4, "impact": 5, "res_likelihood": 2, "res_impact": 3,
                        "owner_id": oid, "status": "Open", "next_review": "2000-01-01", "treatment": "Mitigate",
                        "action_due": "2000-01-01"}, 1, "admin")
r = db.risks(con)[0]
assert ref == "R-001" and r["inherent"] == 20 and r["inherent_level"] == "Critical" and r["residual"] == 6
assert r["current_level"] == "Medium" and r["review_overdue"] and r["action_overdue"]
assert db.can_edit({"role": "Risk Owner", "id": oid}, r) and not db.can_edit({"role": "Risk Owner", "id": 999}, r)
assert not db.can_edit({"role": "Viewer", "id": oid}, r)
assert db.update_risk(con, r["id"], {"title": "T2"}, "admin") and not db.update_risk(con, r["id"], {"title": "T2"}, "admin")
actions = [e["action"] for e in db.audit_entries(con)]
assert "updated risk" in actions and "failed sign-in" in actions and "created risk" in actions
assert [db.level(s) for s in (4, 5, 10, 15)] == ["Low", "Medium", "High", "Critical"]
pdf = build_report("Test Org", db.risks(con), "Ada"); assert pdf[:4] == b"%PDF"
print("data layer ok")

# --- demo app, each role
os.environ["RISKTRAIL_DEMO"] = "1"
for idx, role_pages in ((0, 8), (1, 5), (2, 5)):
    at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    at.button[idx].click().run(); assert not at.exception, at.exception
    nav = at.sidebar.radio[0]
    assert len(nav.options) == role_pages, (idx, nav.options)
    for page in list(nav.options):
        print("  ->", page, flush=True)
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, (page, at.exception)
    print("role", idx, "pages ok:", nav.options)

# --- real (non-demo) first-run setup
os.environ["RISKTRAIL_DEMO"] = "0"
os.environ["RISKTRAIL_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60).run()
assert not at.exception and "Welcome to RiskTrail" in "".join(m.value for m in at.markdown)
print("ALL TESTS PASSED")
