# GA4 & BigQuery — Company Account Migration & Autonomous Setup Kit (EN / VI)

> **Purpose / Mục đích**: Replace the personal POC Google Cloud / GA4 connection (`aevo-512307` / Minh) with **any company Google Workspace / GCP Organization & GA4 Property** — with **zero code edits**, **maximum CLI/Agent automation**, and **explicitly isolated manual browser steps** for the CTO, DevOps, and AI Agents.

---

## 1. Choose Your Language / Chọn Ngôn Ngữ Tài Liệu

| Version / Phiên bản | Audience / Đối tượng | Document / Tài liệu |
| :--- | :--- | :--- |
| **English (EN — Full Standalone Guide)** | CTO, International Engineering, DevOps, AI Agents | [`docs/GA4_BigQuery_Company_Connection_Guide_EN.md`](./docs/GA4_BigQuery_Company_Connection_Guide_EN.md) |
| **Tiếng Việt (VI — Bản Đầy Đủ 1-1)** | CTO, Team Kỹ Thuật / Data / QA Việt Nam, AI Agents | [`docs/GA4_BigQuery_Company_Connection_Guide_VI.md`](./docs/GA4_BigQuery_Company_Connection_Guide_VI.md) |
| **AI Agent Skill (`SKILL.md` + CLI + Wizard)** | Antigravity / Claude Code / Codex / AI Coding Agents | [`skill/SKILL.md`](./skill/SKILL.md) *(install into `.agents/skills/` via [`skill/install_skill.sh`](./skill/install_skill.sh))* |

---

## 2. Folder Layout / Cấu Trúc Thư Mục (`ga4-bigquery-company-connect/`)

```text
ga4-bigquery-company-connect/
├── README.md                                          # Bilingual EN/VI Quick-Start Hub (this file)
├── docs/
│   ├── GA4_BigQuery_Company_Connection_Guide_EN.md    # Standalone English Guide, Flows, IAM & CTO Prompt
│   └── GA4_BigQuery_Company_Connection_Guide_VI.md    # Standalone Vietnamese Guide (1:1 parity)
├── skill/
│   ├── SKILL.md                                       # Reusable AI Agent Skill (auto-orchestration)
│   ├── install_skill.sh                               # 1-command installer into `.agents/skills/`
│   ├── references/iam-and-security-matrix.md          # Least-Privilege IAM, Keyless Auth & Prod Cutover
│   ├── scripts/company_gcp_migrate.py                 # 6-subcommand Python 3 stdlib Automation CLI
│   ├── scripts/company_onboarding_wizard.sh           # 6-stage Interactive Human Browser Wizard
│   └── tests/test_company_gcp_migrate.py              # Unit Test Suite (`python3 -W error`)
├── sql/
│   ├── build_analytics_marts.template.sql             # Parameterized Silver + Gold bootstrap SQL
│   └── scheduled_incremental_marts.template.sql       # Rolling 3-day Incremental Scheduled Query SQL
└── templates/
    ├── bigquery-bff.env.example                       # Generic BigQuery BFF (:4000) .env template
    ├── analytics-notebooks.env.example                # Generic Jupyter Analytics .env template
    └── dashboard.env.example                          # Generic Partner Hub Frontend .env template
```

---

## 3. Kit Inventory / Danh Mục Toàn Bộ Công Cụ Đi Kèm

| Component / Thành phần | Path / Đường dẫn | Automation Level / Mức độ tự động |
| :--- | :--- | :--- |
| **English Full Guide & Flows** | [`docs/GA4_BigQuery_Company_Connection_Guide_EN.md`](./docs/GA4_BigQuery_Company_Connection_Guide_EN.md) | CTO + Agent Runbook |
| **Vietnamese Full Guide & Flows** | [`docs/GA4_BigQuery_Company_Connection_Guide_VI.md`](./docs/GA4_BigQuery_Company_Connection_Guide_VI.md) | CTO + Agent Runbook |
| **AI Agent Skill (`SKILL.md`)** | [`skill/SKILL.md`](./skill/SKILL.md) | `[AUTO]` Agent Auto-Orchestration |
| **IAM & Production Security Matrix** | [`skill/references/iam-and-security-matrix.md`](./skill/references/iam-and-security-matrix.md) | `[APPROVAL GATE]` Security Blueprint |
| **Migration Automation CLI (Python 3 stdlib)** | [`skill/scripts/company_gcp_migrate.py`](./skill/scripts/company_gcp_migrate.py) | `[AUTO]` 6 Subcommands (`audit`, `render-sql`, `generate-iam-plan`, `configure-env`, `bootstrap-warehouse`, `verify`) |
| **Interactive Human Browser Wizard (Bash)** | [`skill/scripts/company_onboarding_wizard.sh`](./skill/scripts/company_onboarding_wizard.sh) | `[MANUAL]` Guides human through browser-only OAuth, Billing & GA4 UI clicks |
| **Skill Installer for Cloned Repos** | [`skill/install_skill.sh`](./skill/install_skill.sh) | `[AUTO]` Installs skill into `.agents/skills/ga4-bigquery-company-connect/` |
| **Automated Unit Tests (CLI)** | [`skill/tests/test_company_gcp_migrate.py`](./skill/tests/test_company_gcp_migrate.py) | `[AUTO]` `python3 -W error -m unittest` |
| **Parameterized SQL Templates** | [`sql/build_analytics_marts.template.sql`](./sql/build_analytics_marts.template.sql) · [`sql/scheduled_incremental_marts.template.sql`](./sql/scheduled_incremental_marts.template.sql) | `[AUTO]` Zero hardcoded project/dataset IDs |
| **Generic Environment Templates** | [`templates/bigquery-bff.env.example`](./templates/bigquery-bff.env.example) · [`templates/analytics-notebooks.env.example`](./templates/analytics-notebooks.env.example) · [`templates/dashboard.env.example`](./templates/dashboard.env.example) | `[AUTO]` Populated cleanly via `configure-env` |

---

## 4. 30-Second Quick Start (Human + Agent Split)

```bash
# Step A [AUTO] — Install the reusable AI Agent skill locally after cloning the repo
bash ga4-bigquery-company-connect/skill/install_skill.sh

# Step B [MANUAL — ~10 min, browser OAuth + GA4 Admin clicks ONLY]
bash .agents/skills/ga4-bigquery-company-connect/scripts/company_onboarding_wizard.sh

# Step C [AUTO + APPROVAL GATE] — Hand off to your AI Agent (or run the 3 CLI commands printed at Stage 6)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py audit --json
```
