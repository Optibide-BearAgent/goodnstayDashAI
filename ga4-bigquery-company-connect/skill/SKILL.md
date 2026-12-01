---
name: ga4-bigquery-company-connect
description: >-
  Migrate or connect GA4 and Google Cloud BigQuery (BigQuery BFF, Optibide Partner Hub,
  and Analytics Notebooks) from personal POC project aevo-512307 to any company Google
  Cloud account and GA4 property. Use when onboarding a company GCP project/organization,
  linking GA4 BigQuery Export, generating least-privilege IAM plans, configuring .env
  files, bootstrapping Silver/Gold marts, verifying cutover, or decommissioning personal
  GCP credentials (EN/VI).
---

# GA4 & BigQuery Company Connection Skill (Autonomous + Human-Gate Flow)

Connects `dashboard/bigquery-bff` (`:4000`), `dashboard/dashboard` (`:5182`), and `analytics-notebooks/` to **any company Google Cloud Project & GA4 Property** with zero code edits, strict cost guardrails, and clear `[AUTO]` vs `[APPROVAL GATE]` vs `[MANUAL]` boundaries.

**Full Bilingual Guides (CTO & Team):**
- English: [`../docs/GA4_BigQuery_Company_Connection_Guide_EN.md`](../docs/GA4_BigQuery_Company_Connection_Guide_EN.md)
- Vietnamese: [`../docs/GA4_BigQuery_Company_Connection_Guide_VI.md`](../docs/GA4_BigQuery_Company_Connection_Guide_VI.md)

**Disclosed Reference (load during Phase 1 / Production cutover):**
- Least-Privilege IAM, Auth Matrix, Production JWKS & Decommission: [`references/iam-and-security-matrix.md`](./references/iam-and-security-matrix.md)

---

## Execution Boundaries (Mandatory)

| Tag | Meaning | Rule |
| :--- | :--- | :--- |
| **`[AUTO]`** | Fully deterministic CLI/script step | Execute directly via [`scripts/company_gcp_migrate.py`](./scripts/company_gcp_migrate.py). |
| **`[APPROVAL GATE]`** | Mutates GCP billing, APIs, IAM policies, or deletes resources | Generate exact plan/script (`--dry-run` first), show summary table, and wait for explicit human approval before executing (or hand the generated script to the CTO/Admin). |
| **`[MANUAL]`** | Requires browser OAuth login, billing payment method, or GA4 Admin UI clicks | Direct the human to run [`scripts/company_onboarding_wizard.sh`](./scripts/company_onboarding_wizard.sh) or follow exact Console URLs/clicks. Never attempt to bypass browser OAuth or CAPTCHAs. |

**GCP CLI & Secret Guardrails:**
1. Validate any custom `gcloud` leaf command with `gcloud help <leaf_command>` before proposing or running it; always pass `--project=<COMPANY_GCP_PROJECT_ID>` and `--quiet`.
2. Prefer **ADC + Service Account Impersonation** locally, **Attached Service Accounts** on Cloud Run/GKE/GCE, and **Workload Identity Federation** on AWS/Azure/CI. Avoid static JSON keys.
3. Never echo, print, or commit `.env`, `BFF_JWT_SECRET`, `GA4_MP_API_SECRET`, `OPENAI_API_KEY`, or OAuth tokens. Keep `.env` files at `chmod 600`.
4. Lock `BQ_LOCATION` (`asia-southeast1`, `asia-northeast3`, `US`, `EU`) identically across GA4 BigQuery Export, OLTP dataset, Mart dataset, BFF, and Notebooks — BigQuery dataset locations cannot be changed after creation.

---

## Ordered Migration Procedure (Phases 0–6)

### Phase 0 — Pre-Flight Environment & Leakage Audit `[AUTO]`
Run the read-only audit first to inventory tools, active `gcloud` identity, ADC quota project, and any remaining personal references (`aevo-512307`, `bao-minh`):
```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py audit --json
```
**Done when:** CLI availability (`gcloud`, `bq`, `node`, `python3`), active account/project, and current `.env` state are recorded.

### Phase 1 — Company GCP Project, Billing, Auth & Least-Privilege IAM `[MANUAL + APPROVAL GATE]`
1. **`[MANUAL]`** If the human has not yet created/authenticated the company GCP project & GA4 property, have them run the interactive wizard (handles all browser steps and saves `.env.company-migration` at `chmod 600`):
   ```bash
   bash .agents/skills/ga4-bigquery-company-connect/scripts/company_onboarding_wizard.sh
   ```
   Or manually verify in Console: Company Google account signed in → Billing active → Target `GCP_PROJECT_ID` created → `BQ_LOCATION` locked → Workstation authenticated via isolated profile:
   ```bash
   gcloud config configurations create company-analytics
   gcloud auth login --update-adc
   gcloud config set core/project <COMPANY_GCP_PROJECT_ID> --quiet
   gcloud auth application-default set-quota-project <COMPANY_GCP_PROJECT_ID> --quiet
   ```
2. **`[APPROVAL GATE]`** Read [`references/iam-and-security-matrix.md`](./references/iam-and-security-matrix.md) and generate the reviewable IAM & API provisioning script (does not mutate GCP until approved & executed):
   ```bash
   python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py generate-iam-plan \
     --project-id <COMPANY_GCP_PROJECT_ID> \
     --location <BQ_LOCATION> \
     --dataset-ga4 <analytics_GA4_PROPERTY_ID> \
     --dataset-oltp <BQ_DATASET_OLTP> \
     --dataset-mart <BQ_DATASET_MART> \
     --developer-email <dev@company.com> \
     --output /tmp/provision_company_gcp_iam.sh
   ```
   Present the generated script to the CTO/GCP Admin for review and execution.
3. **`[MANUAL]`** In GCP Console Billing → Budgets & alerts, configure budget thresholds (`50%`, `80%`, `100%`) and optional BigQuery custom quota (`QueryUsagePerDay`).

**Done when:** Company project is active with billing enabled, required APIs are enabled, and 3 least-privilege Service Accounts + dataset IAM bindings exist.

### Phase 2 — Company GA4 Property & BigQuery Export Link `[MANUAL → AUTO Verify]`
1. **`[MANUAL]`** In [Google Analytics Admin](https://analytics.google.com/):
   - Select/create company GA4 Property (separate properties for Staging vs Production).
   - Copy numeric `GA4_PROPERTY_ID` and Web Stream `GA4_MEASUREMENT_ID` (`G-XXXXXXXXXX`).
   - Set **Data retention** to **14 months**.
   - *(Optional, for server-side MP events)* Create **Measurement Protocol API secret** (`GA4_MP_API_SECRET`) and store in Secret Manager.
   - Open **Admin → Product Links → BigQuery Links → Link**, pick `<COMPANY_GCP_PROJECT_ID>`, pick the **exact same `<BQ_LOCATION>`**, enable **Daily** (free up to 1M events/day) and optionally **Streaming** (`events_intraday_*`, ~$0.05/GB), and submit.
2. **`[AUTO]`** Verify GA4 dataset existence (`analytics_<GA4_PROPERTY_ID>`) and optional MP payload schema via `verify` in Phase 5.

**Done when:** `GA4_PROPERTY_ID`, `GA4_MEASUREMENT_ID`, and BigQuery Export Link are active in matching `<BQ_LOCATION>`.

### Phase 3 — BigQuery Datasets, Schemas & Medallion SQL Marts `[AUTO]`
Choose the target mode:
- **Mode A (`production`)**: Connects to real GA4 export (`analytics_<GA4_PROPERTY_ID>`) + company OLTP replica (`gns_oltp_replica`), creates `<BQ_DATASET_MART>`, and renders both full bootstrap SQL and rolling 3-day incremental Scheduled Query SQL.
- **Mode B (`demo`)**: Bootstraps the 30-day deterministic sandbox dataset directly inside the company GCP project so the CTO can verify Partner Hub live within 5 minutes before real GA4/OLTP pipelines finish.

Preview with `--dry-run` first, then run with `--apply`:
```bash
# Preview SQL rendering + warehouse bootstrap (0 mutations)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode <production|demo> \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location <BQ_LOCATION> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --dry-run

# Apply after verifying preview
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode <production|demo> \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location <BQ_LOCATION> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --apply
```
Render the production rolling 3-day Scheduled Query SQL (schedule hourly or every 15m in BigQuery Scheduled Queries / Dataform):
```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py render-sql \
  --template incremental \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --output /tmp/scheduled_incremental_marts.sql
```
**Done when:** `stg_ga4_behavior_events`, `mart_partner_branch_daily`, `mart_branch_media_and_devices`, and `mart_branch_ai_advisor_snapshots` exist in `<COMPANY_GCP_PROJECT_ID>.<BQ_DATASET_MART>` with `require_partition_filter = true`.

### Phase 4 — Zero-Code-Edit Application Cutover `[AUTO]`
Generate/update `dashboard/bigquery-bff/.env`, `analytics-notebooks/.env`, and optionally `dashboard/dashboard/.env.local` (all gitignored, `chmod 600`):
```bash
# Preview first (--dry-run is default)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location <BQ_LOCATION> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --reference-end-date <auto|2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182"

# Apply changes
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location <BQ_LOCATION> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --reference-end-date <auto|2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182" \
  --apply
```
Start services (`cd dashboard/bigquery-bff && npm run dev` and `cd dashboard/dashboard && npm run dev`). For Staging/Production deployment (Cloud Run, JWKS/RS256 auth replacement, Redis cache), follow [`references/iam-and-security-matrix.md`](./references/iam-and-security-matrix.md).

**Done when:** `.env` files exist at `chmod 600` with zero personal project IDs and BFF restarts cleanly against `<COMPANY_GCP_PROJECT_ID>`.

### Phase 5 — Automated End-to-End Verification Gate `[AUTO]`
Run the full verification check + unit tests:
```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py verify \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location <BQ_LOCATION> \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart <BQ_DATASET_MART> \
  --bff-url http://127.0.0.1:4000
```
**Done when:** Every automated check reports `PASS` (0 personal project leaks, dataset location parity confirmed, `$0` dry-run scan `< 25 MiB`, `/api/v1/health` returns target `gcpProjectId`, and unit tests pass).

### Phase 6 — Personal Account Decommissioning `[APPROVAL GATE + MANUAL]`
Only after Phase 5 passes and CTO signs off:
1. Revoke personal ADC/gcloud tokens on shared machines (`gcloud auth application-default revoke` / `gcloud auth revoke <personal-email>`).
2. Remove any personal BigQuery MCP / Tailscale tunnel references from workstation configs.
3. Keep `aevo-512307` isolated for personal/archival POC or shut down after verifying zero traffic in GCP Monitoring.

---

## Self-Test Verification (After Editing This Skill)
```bash
python3 -W error -m unittest discover -s .agents/skills/ga4-bigquery-company-connect/tests -v
bash -n .agents/skills/ga4-bigquery-company-connect/scripts/company_onboarding_wizard.sh
```
