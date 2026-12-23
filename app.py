"""RiskTrail: a self-hosted GRC system of record for small and mid-sized organizations.

Author: Edward Owusu, CISA. License: MIT.
Run:  streamlit run app.py        (data is stored in data/risktrail.db)
Demo: set RISKTRAIL_DEMO=1          (fictional sample data, kept in memory per visitor)
"""

import io
import os
import time
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from risktrail import db
from risktrail.report import build_report

VERSION = "0.1.0"
REPO = "https://github.com/Edward-Owusu/risktrail"
IDLE_TIMEOUT = 30 * 60  # seconds


def demo_mode():
    if os.environ.get("RISKTRAIL_DEMO", "") == "1":
        return True
    try:
        return bool(st.secrets.get("demo", False))
    except Exception:
        return False


DEMO = demo_mode()
st.set_page_config(page_title="RiskTrail · GRC System of Record", page_icon="◈", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,600;8..60,700&display=swap');
:root { --ink:#171A21; --gold:#C8922A; --sand:#F6F3EE; --line:#E2DED6; --muted:#646A76; --card:#FFFFFF; }
html, body, [data-testid="stAppViewContainer"] { background: var(--sand); }
html, body, p, li, label, button, input, textarea, .stMarkdown { font-family: 'Inter', system-ui, sans-serif; }
h1, h2, h3, .sk-title { font-family: 'Source Serif 4', Georgia, serif !important; color: var(--ink); }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
[data-testid="stSidebar"] { background: var(--ink); border-right: 4px solid var(--gold); }
[data-testid="stSidebar"] * { color: #EDEAE3 !important; }
[data-testid="stSidebar"] .sk-brand { font-family:'Source Serif 4', Georgia, serif; font-size:1.55rem; font-weight:700; color:#fff !important; letter-spacing:.01em; }
[data-testid="stSidebar"] .sk-sub { font-size:.78rem; color:#B9B4A9 !important; text-transform:uppercase; letter-spacing:.14em; }
[data-testid="stSidebar"] .sk-stripe { height:6px; border-radius:3px; margin:.7rem 0 1rem;
  background: repeating-linear-gradient(90deg, #C8922A 0 18px, #2E7D5B 18px 30px, #B42318 30px 38px, #C8922A 38px 56px, #171A21 56px 60px); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] { padding:.35rem .5rem; border-radius:8px; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:has(input:checked) { background: rgba(200,146,42,.22); }
[data-testid="stSidebar"] .stButton > button { background: transparent; border: 1px solid #5A5F6B; }
.sk-kpi { background: var(--card); border:1px solid var(--line); border-radius:14px; padding: 1rem 1.1rem; }
.sk-kpi .v { font-family:'Source Serif 4', Georgia, serif; font-size:2.1rem; font-weight:700; line-height:1.1; color: var(--ink); }
.sk-kpi .l { color: var(--muted); font-size:.85rem; }
.sk-kpi.alert .v { color:#B42318; }
.sk-card { background: var(--card); border:1px solid var(--line); border-radius:14px; padding: 1.1rem 1.2rem; margin-bottom: .8rem; }
.sk-pill { display:inline-block; padding:.12rem .6rem; border-radius:999px; font-size:.75rem; font-weight:700; color:#fff; }
.sk-heat { display:grid; grid-template-columns: 34px repeat(5, 1fr); gap:4px; }
.sk-heat div { border-radius:6px; min-height:48px; display:grid; place-items:center; font-weight:700; color:#fff; font-size:1.05rem; }
.sk-heat .ax { background: transparent !important; color: var(--muted); font-size:.75rem; font-weight:600; min-height:auto; }
.sk-muted { color: var(--muted); font-size:.85rem; }
.sk-foot { color: var(--muted); font-size:.78rem; margin-top:2rem; }
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] { background: var(--gold); border-color: var(--gold); color:#fff; }
</style>
""", unsafe_allow_html=True)

ss = st.session_state


# ------------------------------------------------------------------ database
@st.cache_resource
def shared_connection(path):
    return db.connect(path)


def get_con():
    if DEMO:
        if "demo_con" not in ss:
            ss.demo_con = db.connect(":memory:")
            ss.demo_pw = db.seed_demo(ss.demo_con)
        return ss.demo_con
    return shared_connection(os.environ.get("RISKTRAIL_DB", os.path.join("data", "risktrail.db")))


con = get_con()


def pill(lvl):
    return f'<span class="sk-pill" style="background:{db.LEVEL_COLORS.get(lvl, "#98A2B3")}">{lvl}</span>'


# ------------------------------------------------------------------ first run / login
def first_run_setup():
    st.markdown('<div class="sk-title" style="font-size:2rem">Welcome to RiskTrail</div>', unsafe_allow_html=True)
    st.write("Set up your organization and the first administrator account. This only happens once.")
    with st.form("setup"):
        org = st.text_input("Organization name")
        name = st.text_input("Your full name")
        user = st.text_input("Choose a username")
        pw = st.text_input("Password", type="password", help="At least 12 characters, mixed case and a number.")
        pw2 = st.text_input("Confirm password", type="password")
        if st.form_submit_button("Create administrator", type="primary"):
            problem = db.password_problem(pw)
            if not (org and name and user):
                st.error("Fill in every field.")
            elif pw != pw2:
                st.error("The passwords do not match.")
            elif problem:
                st.error(problem)
            else:
                db.set_setting(con, "org_name", org.strip())
                db.create_user(con, user, name, "Admin", pw, actor="setup")
                st.success("Administrator created. Sign in below.")
                time.sleep(1)
                st.rerun()


def login_screen():
    left, mid, right = st.columns([1, 1.3, 1])
    with mid:
        st.markdown('<div style="height:6vh"></div><div class="sk-card" style="padding:1.6rem 1.6rem 1rem">'
                    '<div class="sk-title" style="font-size:2.4rem;line-height:1">RiskTrail</div>'
                    '<div class="sk-muted" style="letter-spacing:.14em;text-transform:uppercase;margin-top:.3rem">GRC System of Record</div>'
                    '<div style="height:6px;border-radius:3px;margin:.9rem 0;background:repeating-linear-gradient(90deg,#C8922A 0 18px,#2E7D5B 18px 30px,#B42318 30px 38px,#C8922A 38px 56px,#171A21 56px 60px)"></div>'
                    f'<p style="margin:0">{db.get_setting(con, "org_name", "")}</p>'
                    '<p class="sk-muted" style="margin:.3rem 0 0">Every risk owned, scored and on record.</p></div>',
                    unsafe_allow_html=True)
        if user_needs_setup():
            first_run_setup()
            return
        if DEMO:
            st.info("This is a public demo with a fictional company. Pick a role to explore. Nothing you enter is kept.")
            for uname, label in (("admin", "Administrator (full access)"), ("jlee", "Risk Owner (edits own risks)"),
                                 ("auditor", "Viewer / auditor (read-only)")):
                if st.button(f"Sign in as {label}", key=f"demo_{uname}", width="stretch"):
                    user, _ = db.authenticate(con, uname, ss.demo_pw)
                    start_session(user)
            return
        with st.form("login"):
            u = st.text_input("Username")
            p = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                user, err = db.authenticate(con, u, p)
                if user:
                    start_session(user)
                else:
                    st.error(err)


def user_needs_setup():
    return db.user_count(con) == 0


def start_session(user):
    ss.user = user
    ss.last_seen = time.time()
    st.rerun()


def sign_out(reason=None):
    if "user" in ss:
        db.log(con, ss.user["username"], "signed out" if not reason else reason, "session")
    for k in ("user", "edit_id"):
        ss.pop(k, None)
    st.rerun()


# ------------------------------------------------------------------ pages
def page_dashboard(user):
    rs = db.risks(con)
    live = [r for r in rs if r["status"] != "Closed"]
    st.markdown('<h1 style="margin-bottom:.2rem">Risk dashboard</h1>'
                f'<p class="sk-muted">{db.get_setting(con, "org_name")} · {date.today():%B %d, %Y}</p>',
                unsafe_allow_html=True)
    k = st.columns(5)
    vals = [("Open risks", len(live), False),
            ("Critical", sum(r["current_level"] == "Critical" for r in live), True),
            ("High", sum(r["current_level"] == "High" for r in live), False),
            ("Reviews overdue", sum(r["review_overdue"] for r in live), True),
            ("Actions overdue", sum(r["action_overdue"] for r in live), True)]
    for c, (label, v, alert) in zip(k, vals):
        c.markdown(f'<div class="sk-kpi {"alert" if alert and v else ""}"><div class="v">{v}</div>'
                   f'<div class="l">{label}</div></div>', unsafe_allow_html=True)
    st.write("")
    left, right = st.columns([1.05, 1])
    with left:
        st.markdown("### Heat map")
        view = st.segmented_control("Show", ["Inherent", "Residual"], default="Residual", label_visibility="collapsed")
        counts = {}
        for r in live:
            if view == "Residual" and r["residual"] is not None:
                key = (r["res_likelihood"], r["res_impact"])
            else:
                key = (r["likelihood"], r["impact"])
            counts[key] = counts.get(key, 0) + 1
        cells = []
        for li in range(5, 0, -1):
            cells.append(f'<div class="ax">L{li}</div>')
            for im in range(1, 6):
                n = counts.get((li, im), "")
                cells.append(f'<div style="background:{db.LEVEL_COLORS[db.level(li * im)]}" '
                             f'title="Likelihood {li}, impact {im}">{n}</div>')
        cells.append('<div class="ax"></div>' + "".join(f'<div class="ax">I{i}</div>' for i in range(1, 6)))
        st.markdown(f'<div class="sk-card"><div class="sk-heat">{"".join(cells)}</div>'
                    '<p class="sk-muted" style="margin:.6rem 0 0">L = likelihood, I = impact. Numbers are open risks.'
                    f'{" Residual uses the score after controls where assessed." if view == "Residual" else ""}</p></div>',
                    unsafe_allow_html=True)
    with right:
        st.markdown("### Open risks by category")
        if live:
            df = pd.DataFrame(live).groupby("category").size().rename("Risks").sort_values(ascending=False)
            st.bar_chart(df, color="#C8922A", horizontal=True, height=290)
        else:
            st.info("No open risks yet.")
    st.markdown("### Highest current risks")
    top = sorted(live, key=lambda r: (-r["current"], -r["inherent"]))[:6]
    if top:
        rows = "".join(
            f'<tr><td><b>{r["ref"]}</b></td><td>{r["title"]}</td><td>{r["owner_name"] or "-"}</td>'
            f'<td style="text-align:center">{r["inherent"]}</td><td style="text-align:center">{r["residual"] or "-"}</td>'
            f'<td>{pill(r["current_level"])}</td><td>{r["status"]}'
            f'{" ⚠️" if r["review_overdue"] or r["action_overdue"] else ""}</td></tr>' for r in top)
        st.markdown('<div class="sk-card" style="overflow-x:auto"><table style="width:100%;border-collapse:collapse">'
                    '<tr style="text-align:left;color:#646A76;font-size:.8rem"><th>Ref</th><th>Risk</th><th>Owner</th>'
                    '<th>Inherent</th><th>Residual</th><th>Level</th><th>Status</th></tr>'
                    f'{rows}</table></div>', unsafe_allow_html=True)
    overdue = [r for r in live if r["review_overdue"] or r["action_overdue"]]
    if overdue:
        st.warning("**Needs attention:** " + "; ".join(
            f'{r["ref"]} ({"review" if r["review_overdue"] else ""}{" & " if r["review_overdue"] and r["action_overdue"] else ""}'
            f'{"action" if r["action_overdue"] else ""} overdue, owner {r["owner_name"]})' for r in overdue))


def risk_form(user, existing=None, key="new"):
    owners = [u for u in db.users(con) if u["role"] in ("Admin", "Risk Owner") and u["active"]]
    owner_ids = [u["id"] for u in owners]
    e = existing or {}
    with st.form(f"risk_{key}"):
        st.markdown("**Identify**")
        title = st.text_input("Risk title *", e.get("title", ""), placeholder="e.g. Ransomware encrypts production systems")
        desc = st.text_area("Description (cause, event, consequence)", e.get("description") or "", height=80)
        c1, c2, c3 = st.columns(3)
        cat = c1.selectbox("Category", db.CATEGORIES,
                           index=db.CATEGORIES.index(e["category"]) if e.get("category") in db.CATEGORIES else 0)
        dept = c2.text_input("Department / area", e.get("department") or "")
        if user["role"] == "Admin":
            default_owner = e.get("owner_id", user["id"])
            owner = c3.selectbox("Risk owner", owner_ids, format_func=lambda i: next(u["full_name"] for u in owners if u["id"] == i),
                                 index=owner_ids.index(default_owner) if default_owner in owner_ids else 0)
        else:
            owner = user["id"]
            c3.text_input("Risk owner", user["full_name"], disabled=True)
        st.markdown("**Assess (inherent, before controls)**")
        c1, c2, c3 = st.columns(3)
        lik = c1.select_slider("Likelihood", options=list(db.LIKELIHOOD), value=e.get("likelihood", 3),
                               format_func=lambda v: f"{v} – {db.LIKELIHOOD[v]}")
        imp = c2.select_slider("Impact", options=list(db.IMPACT), value=e.get("impact", 3),
                               format_func=lambda v: f"{v} – {db.IMPACT[v]}")
        c3.markdown('<div class="sk-muted" style="padding-top:1.6rem">Score = likelihood × impact. '
                    'Levels: Low 1–4, Medium 5–9, High 10–14, Critical 15–25. Calculated when you save.</div>',
                    unsafe_allow_html=True)
        controls = st.text_area("Existing controls", e.get("existing_controls") or "", height=70)
        st.markdown("**Treat**")
        c1, c2, c3 = st.columns(3)
        treat = c1.selectbox("Treatment", db.TREATMENTS,
                             index=db.TREATMENTS.index(e["treatment"]) if e.get("treatment") in db.TREATMENTS else 0)
        due = c2.date_input("Action due date", value=date.fromisoformat(e["action_due"]) if e.get("action_due") else None)
        status = c3.selectbox("Status", db.STATUSES, index=db.STATUSES.index(e.get("status", "Open")))
        plan = st.text_area("Action plan", e.get("action_plan") or "", height=70)
        st.markdown("**Residual (expected after treatment)**")
        c1, c2, c3 = st.columns(3)
        rl = c1.select_slider("Residual likelihood", options=list(db.LIKELIHOOD), value=e.get("res_likelihood") or lik,
                              format_func=lambda v: f"{v} – {db.LIKELIHOOD[v]}")
        ri = c2.select_slider("Residual impact", options=list(db.IMPACT), value=e.get("res_impact") or imp,
                              format_func=lambda v: f"{v} – {db.IMPACT[v]}")
        review = c3.date_input("Next review date",
                               value=date.fromisoformat(e["next_review"]) if e.get("next_review") else date.today() + timedelta(days=90))
        fws = st.multiselect("Framework mapping", db.FRAMEWORKS,
                             default=[f for f in (e.get("frameworks") or "").split("; ") if f in db.FRAMEWORKS])
        submitted = st.form_submit_button("Save risk", type="primary")
    if submitted:
        if not title.strip():
            st.error("Give the risk a title.")
            return None
        return {"title": title.strip(), "description": desc.strip(), "category": cat, "department": dept.strip(),
                "owner_id": owner, "likelihood": lik, "impact": imp, "existing_controls": controls.strip(),
                "treatment": treat, "action_plan": plan.strip(), "action_due": due.isoformat() if due else None,
                "res_likelihood": rl, "res_impact": ri, "frameworks": "; ".join(fws), "status": status,
                "next_review": review.isoformat() if review else None}
    return None


def page_register(user):
    st.markdown("# Risk register")
    rs = db.risks(con)
    f1, f2, f3, f4, f5 = st.columns([2, 1, 1, 1, 1])
    q = f1.text_input("Search", placeholder="Title, ref, department...")
    cat = f2.multiselect("Category", db.CATEGORIES)
    lvl = f3.multiselect("Level", ["Critical", "High", "Medium", "Low"])
    stat = f4.multiselect("Status", db.STATUSES, default=["Open", "In treatment", "Accepted"])
    only = f5.selectbox("Show", ["All", "Overdue only", "My risks"])
    view = [r for r in rs
            if (not q or q.lower() in f'{r["ref"]} {r["title"]} {r["department"]} {r["description"]}'.lower())
            and (not cat or r["category"] in cat) and (not lvl or r["current_level"] in lvl)
            and (not stat or r["status"] in stat)
            and (only != "Overdue only" or r["review_overdue"] or r["action_overdue"])
            and (only != "My risks" or r["owner_id"] == user["id"])]
    table = pd.DataFrame([{
        "Ref": r["ref"], "Risk": r["title"], "Category": r["category"], "Owner": r["owner_name"],
        "Inherent": r["inherent"], "Residual": r["residual"], "Level": r["current_level"],
        "Treatment": r["treatment"], "Status": r["status"], "Next review": r["next_review"],
        "Overdue": "⚠️" if r["review_overdue"] or r["action_overdue"] else ""} for r in view])
    st.caption(f"{len(view)} of {len(rs)} risks. Select a row to open it.")
    if table.empty:
        st.info("No risks match these filters.")
        return
    styled = table.style.map(lambda v: f"color: white; background-color: {db.LEVEL_COLORS[v]}; font-weight: 600"
                             if v in db.LEVEL_COLORS and v != "-" else "", subset=["Level"])
    ev = st.dataframe(styled, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                      column_config={"Inherent": st.column_config.NumberColumn(width="small"),
                                     "Residual": st.column_config.NumberColumn(width="small"),
                                     "Overdue": st.column_config.TextColumn(width="small")})
    if ev.selection.rows:
        r = view[ev.selection.rows[0]]
        risk_detail(user, r)


def risk_detail(user, r):
    st.markdown("---")
    st.markdown(f'<h3 style="margin-bottom:.2rem">{r["ref"]} · {r["title"]}</h3>'
                f'<p>{pill(r["current_level"])} &nbsp; <span class="sk-muted">{r["category"]} · {r["department"] or "-"} · '
                f'Owner: {r["owner_name"] or "-"} · Status: {r["status"]}</span></p>', unsafe_allow_html=True)
    a, b = st.columns(2)
    a.markdown(f'<div class="sk-card"><b>Inherent</b><br>Likelihood {r["likelihood"]} × impact {r["impact"]} = '
               f'<b>{r["inherent"]}</b> {pill(r["inherent_level"])}<br><br><b>Existing controls</b><br>'
               f'{r["existing_controls"] or "-"}</div>', unsafe_allow_html=True)
    b.markdown(f'<div class="sk-card"><b>Residual</b><br>Likelihood {r["res_likelihood"] or "-"} × impact '
               f'{r["res_impact"] or "-"} = <b>{r["residual"] or "-"}</b> {pill(r["residual_level"])}<br><br>'
               f'<b>{r["treatment"] or "Treatment"}</b>: {r["action_plan"] or "-"}<br>'
               f'<span class="sk-muted">Action due {r["action_due"] or "-"}{" ⚠️ overdue" if r["action_overdue"] else ""}'
               f' · Next review {r["next_review"] or "-"}{" ⚠️ overdue" if r["review_overdue"] else ""}</span></div>',
               unsafe_allow_html=True)
    if r["frameworks"]:
        st.markdown(f'<p class="sk-muted">Frameworks: {r["frameworks"]}</p>', unsafe_allow_html=True)
    if db.can_edit(user, r):
        with st.expander("Edit this risk"):
            data = risk_form(user, r, key=f"edit_{r['id']}")
            if data:
                if user["role"] != "Admin":
                    data["owner_id"] = r["owner_id"]
                changed = db.update_risk(con, r["id"], data, user["username"])
                st.success("Saved." if changed else "No changes to save.")
                time.sleep(.6)
                st.rerun()
        if user["role"] == "Admin":
            with st.expander("Delete this risk"):
                st.write("Deleting removes the risk permanently. The deletion is recorded in the audit trail. "
                         "Closing the risk is usually better.")
                if st.checkbox(f"I understand, delete {r['ref']}", key=f"del_ok_{r['id']}"):
                    if st.button("Delete permanently", key=f"del_{r['id']}"):
                        db.delete_risk(con, r["id"], user["username"])
                        st.rerun()
    else:
        st.caption("You have read-only access to this risk.")


def page_add(user):
    st.markdown("# Add a risk")
    data = risk_form(user)
    if data:
        ref = db.add_risk(con, data, user["id"], user["username"])
        st.success(f"Risk {ref} added to the register.")


def page_reports(user):
    st.markdown("# Reports and export")
    rs = db.risks(con)
    org = db.get_setting(con, "org_name", "Organization")
    st.markdown('<div class="sk-card"><h3 style="margin-top:0">Leadership report (PDF)</h3>'
                '<p class="sk-muted">Key figures, heat map, open risks by category, the top 10 risks and every overdue '
                'review or action. Ready to send to management or the audit committee.</p></div>', unsafe_allow_html=True)
    st.download_button("Download leadership report (PDF)", build_report(org, rs, user["full_name"]),
                       file_name=f"risk-register-report-{date.today()}.pdf", mime="application/pdf", type="primary")
    db_cols = ["ref", "title", "description", "category", "department", "owner_name", "likelihood", "impact",
               "inherent", "inherent_level", "existing_controls", "treatment", "action_plan", "action_due",
               "res_likelihood", "res_impact", "residual", "residual_level", "frameworks", "status", "next_review",
               "created_at", "updated_at"]
    df = pd.DataFrame(rs, columns=db_cols) if rs else pd.DataFrame(columns=db_cols)
    st.markdown('<div class="sk-card" style="margin-top:1rem"><h3 style="margin-top:0">Export the full register</h3>'
                '<p class="sk-muted">Every risk with all fields, for analysis or backup.</p></div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    xbuf = io.BytesIO()
    df.to_excel(xbuf, index=False, sheet_name="Risk register")
    c1.download_button("Download Excel (.xlsx)", xbuf.getvalue(), file_name=f"risk-register-{date.today()}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    c2.download_button("Download CSV", df.to_csv(index=False).encode(), file_name=f"risk-register-{date.today()}.csv",
                       mime="text/csv", width="stretch")


TEMPLATE_COLS = ["title", "description", "category", "department", "owner_username", "likelihood", "impact",
                 "existing_controls", "treatment", "action_plan", "action_due", "res_likelihood", "res_impact",
                 "frameworks", "status", "next_review"]


def page_import(user):
    st.markdown("# Import risks")
    st.write("Bring in an existing spreadsheet register. Download the template, fill one risk per row, then upload it.")
    tmpl = pd.DataFrame([{
        "title": "Example: Laptop theft exposes customer data", "description": "", "category": "Cybersecurity",
        "department": "Sales", "owner_username": user["username"], "likelihood": 3, "impact": 4,
        "existing_controls": "Disk encryption", "treatment": "Mitigate", "action_plan": "Enforce encryption on all laptops",
        "action_due": (date.today() + timedelta(days=60)).isoformat(), "res_likelihood": 2, "res_impact": 3,
        "frameworks": "ISO/IEC 27001:2022", "status": "Open",
        "next_review": (date.today() + timedelta(days=90)).isoformat()}], columns=TEMPLATE_COLS)
    tb = io.BytesIO()
    tmpl.to_excel(tb, index=False)
    st.download_button("Download import template (.xlsx)", tb.getvalue(), file_name="risktrail-import-template.xlsx")
    up = st.file_uploader("Upload a completed template", type=["xlsx", "csv"])
    if not up:
        return
    try:
        df = pd.read_csv(up) if up.name.lower().endswith(".csv") else pd.read_excel(up)
    except Exception as exc:
        st.error(f"Could not read the file: {exc}")
        return
    missing = [c for c in ("title", "likelihood", "impact") if c not in df.columns]
    if missing:
        st.error(f"Missing required columns: {', '.join(missing)}. Use the template.")
        return
    owners = {u["username"]: u["id"] for u in db.users(con)}
    rows, problems = [], []
    for i, rec in df.fillna("").iterrows():
        n = i + 2
        try:
            lik, imp = int(rec["likelihood"]), int(rec["impact"])
            assert 1 <= lik <= 5 and 1 <= imp <= 5
        except Exception:
            problems.append(f"Row {n}: likelihood and impact must be whole numbers from 1 to 5.")
            continue
        if not str(rec["title"]).strip():
            problems.append(f"Row {n}: title is empty.")
            continue
        rl = int(rec["res_likelihood"]) if str(rec.get("res_likelihood", "")).strip() else None
        ri = int(rec["res_impact"]) if str(rec.get("res_impact", "")).strip() else None
        owner = owners.get(str(rec.get("owner_username", "")).strip().lower(), user["id"])
        fix = lambda v, allowed, d: v if v in allowed else d
        to_date = lambda v: pd.to_datetime(v).date().isoformat() if str(v).strip() else None
        rows.append({"title": str(rec["title"]).strip(), "description": str(rec.get("description", "")),
                     "category": fix(str(rec.get("category", "")), db.CATEGORIES, "Operational"),
                     "department": str(rec.get("department", "")), "owner_id": owner, "likelihood": lik,
                     "impact": imp, "existing_controls": str(rec.get("existing_controls", "")),
                     "treatment": fix(str(rec.get("treatment", "")), db.TREATMENTS, "Mitigate"),
                     "action_plan": str(rec.get("action_plan", "")), "action_due": to_date(rec.get("action_due", "")),
                     "res_likelihood": rl, "res_impact": ri, "frameworks": str(rec.get("frameworks", "")),
                     "status": fix(str(rec.get("status", "")), db.STATUSES, "Open"),
                     "next_review": to_date(rec.get("next_review", ""))})
    st.write(f"**{len(rows)}** risks ready to import" + (f", **{len(problems)}** rows skipped." if problems else "."))
    for p in problems:
        st.caption(p)
    if rows and st.button(f"Import {len(rows)} risks", type="primary"):
        for r in rows:
            db.add_risk(con, r, user["id"], user["username"])
        db.log(con, user["username"], "imported risks", "risk", None, {"count": len(rows), "file": up.name})
        st.success(f"Imported {len(rows)} risks.")


def page_audit(user):
    st.markdown("# Audit trail")
    st.write("Every sign-in, change and deletion, with who did it and when. Entries cannot be edited in the app.")
    log = pd.DataFrame(db.audit_entries(con, 2000))
    if log.empty:
        st.info("No activity yet.")
        return
    c1, c2 = st.columns(2)
    who = c1.multiselect("User", sorted(log["username"].unique()))
    what = c2.multiselect("Action", sorted(log["action"].unique()))
    if who:
        log = log[log["username"].isin(who)]
    if what:
        log = log[log["action"].isin(what)]
    log = log.rename(columns={"ts": "When", "username": "User", "action": "Action", "entity": "Object",
                              "entity_ref": "Ref", "details": "Details"}).drop(columns=["id"])
    st.dataframe(log, hide_index=True, width="stretch", height=480)
    st.download_button("Download audit trail (CSV)", log.to_csv(index=False).encode(),
                       file_name=f"risktrail-audit-trail-{date.today()}.csv", mime="text/csv")


def page_users(user):
    st.markdown("# Users and access")
    us = db.users(con)
    st.dataframe(pd.DataFrame([{"Name": u["full_name"], "Username": u["username"], "Role": u["role"],
                                "Active": "Yes" if u["active"] else "No",
                                "Locked": "Yes" if u["failed_logins"] >= 5 else "", "Created": u["created_at"][:10]}
                               for u in us]), hide_index=True, width="stretch")
    st.markdown('<p class="sk-muted"><b>Admin</b>: everything, including users and deletion. '
                '<b>Risk Owner</b>: adds risks and edits the risks they own. '
                '<b>Viewer</b>: read-only, plus reports and the audit trail (for auditors and leadership).</p>',
                unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        st.markdown("### Add a user")
        with st.form("add_user", clear_on_submit=True):
            n = st.text_input("Full name")
            u = st.text_input("Username")
            r = st.selectbox("Role", db.ROLES, index=1)
            p = st.text_input("Temporary password", type="password")
            if st.form_submit_button("Add user", type="primary"):
                problem = db.password_problem(p)
                if not (n and u):
                    st.error("Enter a name and username.")
                elif problem:
                    st.error(problem)
                elif any(x["username"] == u.strip().lower() for x in us):
                    st.error("That username is taken.")
                else:
                    db.create_user(con, u, n, r, p, actor=user["username"])
                    st.success(f"Added {n}. Share the temporary password securely and ask them to change it.")
    with b:
        st.markdown("### Manage a user")
        others = [x for x in us if x["id"] != user["id"]]
        if not others:
            st.caption("No other users yet.")
            return
        sel = st.selectbox("User", others, format_func=lambda x: f'{x["full_name"]} ({x["username"]})')
        role = st.selectbox("Role ", db.ROLES, index=db.ROLES.index(sel["role"]), key=f"role_{sel['id']}")
        active = st.toggle("Active", value=bool(sel["active"]), key=f"act_{sel['id']}")
        unlock = st.checkbox("Unlock account (reset failed sign-ins)", key=f"unl_{sel['id']}") if sel["failed_logins"] else False
        newpw = st.text_input("Reset password (optional)", type="password", key=f"pw_{sel['id']}")
        if st.button("Save user changes", type="primary"):
            if newpw and db.password_problem(newpw):
                st.error(db.password_problem(newpw))
            else:
                db.update_user(con, sel["id"], user["username"], role=role if role != sel["role"] else None,
                               active=active if active != bool(sel["active"]) else None, reset_lock=unlock,
                               new_password=newpw or None)
                st.success("Saved.")
                time.sleep(.6)
                st.rerun()


def page_settings(user):
    st.markdown("# Settings")
    if user["role"] == "Admin":
        with st.form("org"):
            org = st.text_input("Organization name", db.get_setting(con, "org_name"))
            if st.form_submit_button("Save", type="primary"):
                db.set_setting(con, "org_name", org.strip())
                db.log(con, user["username"], "changed organization name", "settings", None, {"to": org.strip()})
                st.success("Saved.")
    st.markdown("### Change my password")
    with st.form("mypw", clear_on_submit=True):
        cur = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password")
        new2 = st.text_input("Confirm new password", type="password")
        if st.form_submit_button("Change password"):
            ok, _ = db.authenticate(con, user["username"], cur)
            if not ok:
                st.error("Current password is incorrect.")
            elif new != new2:
                st.error("The new passwords do not match.")
            elif db.password_problem(new):
                st.error(db.password_problem(new))
            else:
                db.update_user(con, user["id"], user["username"], new_password=new)
                st.success("Password changed.")
    if not DEMO:
        st.markdown("### Backup")
        st.caption("All data lives in one file: data/risktrail.db. Back it up with your normal server backups, and keep "
                   "the folder readable only by the account that runs RiskTrail.")


# ------------------------------------------------------------------ shell
def main():
    if "user" not in ss:
        login_screen()
        return
    if time.time() - ss.get("last_seen", 0) > IDLE_TIMEOUT:
        sign_out("session timed out")
    ss.last_seen = time.time()
    user = ss.user
    pages = {"Dashboard": page_dashboard, "Risk register": page_register}
    if user["role"] in ("Admin", "Risk Owner"):
        pages["Add a risk"] = page_add
    pages["Reports & export"] = page_reports
    if user["role"] == "Admin":
        pages["Import"] = page_import
    if user["role"] in ("Admin", "Viewer"):
        pages["Audit trail"] = page_audit
    if user["role"] == "Admin":
        pages["Users & access"] = page_users
    pages["Settings"] = page_settings
    with st.sidebar:
        st.markdown('<div class="sk-brand">RiskTrail</div><div class="sk-sub">GRC System of Record</div><div class="sk-stripe"></div>',
                    unsafe_allow_html=True)
        st.markdown(f'**{user["full_name"]}**  \n{user["role"]}' + ("  \n*Demo mode*" if DEMO else ""))
        choice = st.radio("Navigate", list(pages), label_visibility="collapsed", key="nav")
        st.write("")
        if st.button("Sign out", width="stretch"):
            sign_out()
        st.markdown(f'<div class="sk-foot" style="color:#9A958A">v{VERSION} · Built by Edward Owusu, CISA<br>'
                    f'Open source (MIT)</div>', unsafe_allow_html=True)
    pages[choice](user)


main()
