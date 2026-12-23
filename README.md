# RiskTrail

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25579141.svg)](https://doi.org/10.5281/zenodo.25579141)
[![Live demo](https://img.shields.io/badge/demo-risktrail--demo.streamlit.app-C8922A)](https://risktrail-demo.streamlit.app)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A free, self-hosted GRC system of record for small and mid-sized organizations.** Keep your risk register, scoring, treatment plans, reviews and audit trail in one place, on your own server, without paying for an enterprise GRC platform.

*RiskTrail* keeps every risk owned, scored and on record, with a full trail of who changed what and when.

**Live demo (fictional data):** https://risktrail-demo.streamlit.app

## Why self-hosted?

A risk register describes an organization's weaknesses. RiskTrail is designed so each organization **installs its own copy** and the data never leaves its network. There is no vendor cloud, no telemetry and no external database.

## Features (v0.1)

- **Risk register:** reference numbers, category, department, owner, description, existing controls, treatment (mitigate, accept, transfer, avoid), action plan, due dates, status and framework mapping (NIST CSF 2.0, ISO/IEC 27001:2022, NIST SP 800-53, SOX ITGC, HIPAA, PCI DSS, CIS Controls)
- **5×5 scoring:** inherent and residual likelihood × impact, with levels Low (1–4), Medium (5–9), High (10–14) and Critical (15–25)
- **Dashboard:** key figures, heat map (inherent or residual), risks by category, highest risks and overdue items
- **Overdue tracking:** flags missed review dates and late treatment actions
- **Leadership report:** a one-click PDF for management or the audit committee
- **Import and export:** Excel template import, plus Excel and CSV export of the full register
- **Audit trail:** every sign-in, failed sign-in, change (with old and new values) and deletion, exportable for auditors
- **Role-based access:**
  - **Admin:** everything, including users, import and deletion
  - **Risk Owner:** adds risks and edits only the risks they own
  - **Viewer:** read-only, plus reports and the audit trail (for auditors and leadership)

## Security design

- Passwords are hashed with PBKDF2-HMAC-SHA256 (240,000 iterations) and a unique salt; the minimum is 12 characters with mixed case and a number
- Accounts lock after 5 failed sign-ins until an Admin unlocks them
- Sessions sign out after 30 minutes of inactivity
- All database queries are parameterised
- The Docker image runs as a non-root user
- Streamlit usage statistics are disabled

**Your responsibilities when hosting:** serve it over HTTPS (for example behind your existing reverse proxy or VPN), restrict network access to staff, keep the `data/` folder readable only by the service account, and include `data/risktrail.db` in your backups.

## Install

### Option 1: Docker (recommended)

```bash
git clone https://github.com/Edward-Owusu/risktrail.git
cd risktrail
docker compose up -d
```

Open http://localhost:8501 (or your server's address). The first visit asks you to create the organization and the first Admin account.

### Option 2: Python

```bash
pip install -r requirements.txt
streamlit run app.py
```

Data is stored in `data/risktrail.db`. Set `RISKTRAIL_DB` to use another location.

## Demo mode

Set `RISKTRAIL_DEMO=1` (or `demo = true` in Streamlit secrets) to run with a fictional company. Each visitor gets a private, in-memory copy that is discarded when they leave. **Never use demo mode for real data.**

## Tests

```bash
python tests/test_risktrail.py
```

## Roadmap

- Findings and remediation tracker linked to risks
- Controls library with control testing and evidence
- Risk exceptions module (from the Risk Exception Tracker)
- Email reminders for overdue reviews

## Author

Edward Owusu, CISA · GRC Analyst and IT Auditor · [ORCID 0009-0002-8422-912X](https://orcid.org/0009-0002-8422-912X) · [edward-owusu.github.io](https://edward-owusu.github.io)

## License

MIT. See [LICENSE](LICENSE). Provided as is, without warranty.

## How to cite

Owusu, E. (2026). *RiskTrail: a self-hosted GRC system of record for small and mid-sized organizations* (Version 0.1.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25579141
