# GA4 & Google Cloud BigQuery — Company Account Connection & Migration Guide (English)

> **Version**: `v1.0` · **Audience**: CTO, Engineering Leadership, DevOps / GCP Admin, GA4 Admin, and Autonomous AI Coding Agents  
> **Vietnamese 1:1 Equivalent**: [`GA4_BigQuery_Company_Connection_Guide_VI.md`](./GA4_BigQuery_Company_Connection_Guide_VI.md)  
> **Reusable AI Agent Skill**: [`../skill/SKILL.md`](../skill/SKILL.md) (install via `bash ga4-bigquery-company-connect/skill/install_skill.sh`)  
> **Core Principle**: **Zero code edits required** to switch from the personal POC (`aevo-512307` / Minh) to **any company GCP Organization & GA4 Property**. Every step below is explicitly tagged **`[AUTO]`**, **`[APPROVAL GATE]`**, or **`[MANUAL]`**.

---

## 0. Executive Summary (1-Minute Overview for CTO & Agents)

During the initial POC phase, the analytics stack (`dashboard/bigquery-bff` `:4000`, `dashboard/dashboard` `:5182`, and `analytics-notebooks/`) connected to a personal Google Cloud project (`aevo-512307`, `US` region) authenticated under Minh's personal Google account, using simulated GA4/OLTP datasets (`gns_sim_ga4`, `gns_sim_oltp`).

The repository has been refactored so that **every project ID, BigQuery region, dataset name, rolling date window, CORS allowlist, and GA4 identifier is 100% configuration-driven**. Replacing the personal account with your company's Google account now requires:

1. **~10 minutes of strictly manual human browser actions (`[MANUAL]`)**: Signing in to your company Google Workspace account, confirming GCP Billing + Region lock, running OAuth CLI login, and clicking **Link** in GA4 Admin → BigQuery Links (guided end-to-end by an interactive bash wizard).
2. **1 Security Review (`[APPROVAL GATE]`)**: Reviewing and executing a generated, auditable least-privilege IAM & API enablement bash script (3 scoped Service Accounts, **zero static JSON keys**).
3. **100% Automated Execution (`[AUTO]`)**: An AI Agent (or one engineer running `company_gcp_migrate.py`) renders parameterized Silver/Gold SQL, bootstraps datasets/marts (either **Production Real GA4/OLTP** or **5-Minute Company Sandbox Demo**), generates `chmod 600` `.env` files across all services, and runs the automated verification gate.

---

## 1. Current Personal POC vs. Generic Company Target Mapping

Everything previously tied to Minh's personal account is cataloged below with its exact company replacement:

| Layer / Component | Personal POC State (Legacy / To Replace) | Generic Company Target (Zero Code Edits) | Configured Via |
| :--- | :--- | :--- | :--- |
| **Google Identity** | Minh's personal Google account (`@gmail.com`) | Company Google Workspace / Cloud Identity (`cto@<company>`, DevOps group) | Isolated `gcloud` named configuration (`company-analytics`) |
| **GCP Project ID** | `aevo-512307` | `<COMPANY_GCP_PROJECT_ID>` (recommend separate `*-stag` & `*-prod`) | `GCP_PROJECT_ID` in `.env` / Cloud Run env |
| **BigQuery Region** | `US` (POC default for BigQuery MCP) | `<BQ_LOCATION>` (`asia-southeast1` Singapore, `asia-northeast3` Seoul, or `US`) — **IRREVERSIBLE** | `BQ_LOCATION` in `.env` (must match GA4 Export!) |
| **Raw GA4 Dataset** | `gns_sim_ga4` (30 synthetic JSONL shards) | `analytics_<GA4_PROPERTY_ID>` (native GA4 BigQuery Export `events_*` + `events_intraday_*`) | `BQ_DATASET_GA4` |
| **OLTP + RBAC Dataset** | `gns_sim_oltp` (4 synthetic JSONL tables) | `<BQ_DATASET_OLTP>` (e.g. `gns_oltp_replica` fed by Datastream CDC / Storage Write API) | `BQ_DATASET_OLTP` |
| **Serving Gold Marts** | `gns_analytics_mart` (static snapshot `2026-10-08..11-06`) | `<BQ_DATASET_MART>` (`gns_analytics_mart`) refreshed by **3-day Incremental Scheduled Query** | `BQ_DATASET_MART` + `scheduled_incremental_marts.template.sql` |
| **BFF Date Window** | Hardcoded `2026-10-08` .. `2026-11-06` | Dynamic rolling window ending UTC today (`BQ_REFERENCE_END_DATE=auto`) | `BQ_REFERENCE_END_DATE` |
| **Workload Auth** | Personal `gcloud auth application-default login` | Local: Company ADC / **SA Impersonation** · GCP Prod: **Attached SA** · AWS/CI: **Workload Identity Federation** | Zero static `.json` keys |
| **GA4 Collection** | Simulated events only | Company GA4 Property (`GA4_PROPERTY_ID`, `G-XXXXXXXXXX`, optional MP `GA4_MP_API_SECRET`) | `GA4_PROPERTY_ID`, `GA4_MEASUREMENT_ID`, Secret Manager |
| **Public Tunnel / CORS** | Personal Tailscale `*.tail6930d7.ts.net` | Company domains (`https://partner.stag.<company>`, `https://partner.<company>`) | `CORS_ALLOWED_ORIGINS`, `VIEWPORT_ALLOWED_ORIGINS` |
| **Cost Guardrails** | 6-Layer BFF Shield (`25 MiB/query`, `500 MiB/24h`) | 6-Layer BFF Shield **+** GCP Billing Budget Alerts (`50%/80%/100%`) **+** BQ Custom Quota | `.env` + GCP Console Billing |

---

## 2. End-to-End Architecture & Autonomous Migration Flow

```mermaid
flowchart TB
    subgraph P0["Phase 0 · Pre-Flight Audit [AUTO]"]
        A0["Agent / CLI runs:\ncompany_gcp_migrate.py audit --json\nChecks CLIs, active account, ADC, personal leaks"]
    end

    subgraph P1["Phase 1 · Company GCP, Billing & IAM [MANUAL + APPROVAL GATE]"]
        M1["[MANUAL — Human / CTO]\n1. Sign in Company Google Account\n2. Create/Pick GCP Project + Active Billing\n3. Lock BQ_LOCATION (e.g. asia-southeast1)\n4. Set Billing Budget Alerts (50/80/100%)\n5. Run isolated gcloud auth login --update-adc"]
        G1["[APPROVAL GATE — Agent Generates, Admin Runs]\ncompany_gcp_migrate.py generate-iam-plan\nEnables APIs + Creates 3 Least-Privilege SAs\n+ Dataset-Scoped IAM (Zero static JSON keys)"]
        M1 --> G1
    end

    subgraph P2["Phase 2 · Company GA4 & BigQuery Export [MANUAL -> AUTO Verify]"]
        M2["[MANUAL — GA4 Admin in Browser]\n1. Pick/Create Company GA4 Property + Web Stream\n2. Copy GA4_PROPERTY_ID & G-XXXXXXXXXX\n3. Set Data Retention = 14 months\n4. Optional: Create MP api_secret (Secret Manager)\n5. Admin -> BigQuery Links -> Link to same BQ_LOCATION\n   (Daily free <=1M/day + optional Streaming)"]
    end

    subgraph P3["Phase 3 · BigQuery Warehouse & SQL Marts [AUTO]"]
        A3["Agent / CLI runs:\ncompany_gcp_migrate.py bootstrap-warehouse\n• Mode A (production): Real analytics_<id> + OLTP\n• Mode B (demo): 5-Min Company Sandbox Bootstrap\n+ Render 3-Day Incremental Scheduled Query SQL"]
    end

    subgraph P4["Phase 4 · Zero-Code-Edit App Cutover [AUTO]"]
        A4["Agent / CLI runs:\ncompany_gcp_migrate.py configure-env --apply\nWrites chmod-600 .env for:\n• dashboard/bigquery-bff/.env\n• analytics-notebooks/.env\n• dashboard/dashboard/.env.local (optional)"]
    end

    subgraph P5["Phase 5 · End-to-End Verification Gate [AUTO]"]
        A5["Agent / CLI runs:\ncompany_gcp_migrate.py verify\n• 0 personal leaks (aevo-512307)\n• Dataset location parity + partition filter\n• $0 Dry-Run scan < 25 MiB\n• Live BFF /api/v1/health = Company Project\n• Optional GA4 /debug/mp/collect = 0 errors"]
    end

    subgraph P6["Phase 6 · Decommission Personal POC [APPROVAL GATE + MANUAL]"]
        M6["[MANUAL / APPROVAL GATE]\nRevoke personal ADC/gcloud tokens\nUpdate IDE MCP configs\nConfirm 0 traffic on aevo-512307 for 48h"]
    end

    A0 --> M1
    G1 --> M2
    M2 --> A3
    A3 --> A4
    A4 --> A5
    A5 -->|"100% PASS"| M6
```

---

## 3. Master Automation vs. Manual Responsibility Matrix

Every task across the entire cutover is classified below so neither humans nor AI Agents waste time guessing who owns what:

| Step | Phase | Mode | Owner | Exact Tool / URL / Command | Output / Completion Gate | Est. Time |
| :--- | :--- | :---: | :--- | :--- | :--- | :---: |
| **0.1** | Phase 0 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py audit --json` | JSON inventory of tools, active account/project, ADC, personal leaks | 10s |
| **1.1** | Phase 1 | **`[MANUAL]`** | CTO / GCP Admin | [GCP Console — Create Project](https://console.cloud.google.com/projectcreate) & [Billing](https://console.cloud.google.com/billing) | Company `GCP_PROJECT_ID` active with `billingEnabled: true` & locked `BQ_LOCATION` | 3 min |
| **1.2** | Phase 1 | **`[MANUAL]`** | CTO / GCP Admin | [GCP Billing Budgets](https://console.cloud.google.com/billing/budgets) | Monthly budget alert (`50%`, `80%`, `100%`) + optional BQ `QueryUsagePerDay` quota | 2 min |
| **1.3** | Phase 1 | **`[MANUAL]`** | Engineer / CTO | `company_onboarding_wizard.sh` (or `gcloud auth login --update-adc`) | Browser OAuth completed under isolated `company-analytics` gcloud config | 1 min |
| **1.4** | Phase 1 | **`[APPROVAL GATE]`** | Agent generates → Admin runs | `company_gcp_migrate.py generate-iam-plan --output /tmp/provision_company_gcp_iam.sh` | Required APIs enabled + 3 least-privilege SAs + dataset-scoped IAM applied | 2 min |
| **2.1** | Phase 2 | **`[MANUAL]`** | GA4 / Marketing Admin | [Google Analytics Admin](https://analytics.google.com/) → Data Streams & Data Retention | Captured `GA4_PROPERTY_ID`, `G-XXXXXXXXXX`, retention = 14m, optional `GA4_MP_API_SECRET` | 2 min |
| **2.2** | Phase 2 | **`[MANUAL]`** | GA4 Admin + GCP Owner | GA4 Admin → Product Links → **BigQuery Links** | Link created to `<COMPANY_GCP_PROJECT_ID>` in **exact same `<BQ_LOCATION>`** (Daily + optional Streaming) | 2 min |
| **2.3** | Phase 2 | **`[MANUAL]`** | Web / Mobile FE Team | Deploy `gtag.js` / GTM with `G-XXXXXXXXXX` + forward `client_id` / `session_id` | Live events visible in **GA4 DebugView** & arriving in `analytics_<id>` | 15–30 min *(async)* |
| **3.1** | Phase 3 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py bootstrap-warehouse --mode <production\|demo> --apply` | Datasets created + Silver (`stg_ga4_behavior_events`) & 3 Gold Marts built | 1–3 min |
| **3.2** | Phase 3 | **`[AUTO]`** → **`[APPROVAL GATE]`** | Agent renders → DevOps schedules | `company_gcp_migrate.py render-sql --template incremental --output /tmp/scheduled_incremental_marts.sql` | Rolling 3-day incremental Scheduled Query / Dataform job active (`gns-bq-etl-runner`) | 2 min |
| **4.1** | Phase 4 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py configure-env ... --apply` | `chmod 600` `.env` written for `bigquery-bff`, `analytics-notebooks`, optional frontend | 5s |
| **4.2** | Phase 4 | **`[AUTO]`** | AI Agent / DevOps | Restart BFF (`:4000`) + Partner Hub (`:5182`) (or deploy to Cloud Run) | Services start cleanly with target `GCP_PROJECT_ID` | 30s |
| **5.1** | Phase 5 | **`[AUTO]`** | AI Agent / CLI | `company_gcp_migrate.py verify ...` + BFF/Notebook/Dashboard tests | `overall: "PASS"` (`0` leaks, `$0` dry-run `< 25 MiB`, `/api/v1/health` verified) | 1 min |
| **6.1** | Phase 6 | **`[MANUAL]`** / **`[APPROVAL GATE]`** | Engineer / Minh | `gcloud auth application-default revoke` + `gcloud auth revoke` + update MCP | Zero active dependency on personal account `aevo-512307` | 2 min |

> **Total Human Manual Effort**: **~10–12 minutes** (or run the interactive wizard `company_onboarding_wizard.sh` once and let your AI Agent run everything else!).

---

## 4. Phase-by-Phase Execution Runbook

### Prerequisites (One-Time Setup on Any Fresh Clone)
```bash
# Install the reusable AI Agent skill locally into `.agents/skills/`
bash ga4-bigquery-company-connect/skill/install_skill.sh
```

Required host tools: `gcloud` CLI, `bq` CLI (bundled with Google Cloud SDK), `node` (`>= 20`), `npm`, `python3` (`>= 3.10`).
*(Note for AI Agents: Never autonomously install `gcloud` CLI; if missing, ask the user for explicit consent and link the [Google Cloud CLI Install Guide](https://cloud.google.com/sdk/docs/install)).*

---

### Phase 0 — Pre-Flight Audit `[AUTO]`

Run the read-only audit to see current active credentials and detect any remaining personal POC markers:

```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py audit --json
```

**Expected result**: A clean JSON summary showing tool paths, whether `gcloud` still points to `aevo-512307`, local ADC metadata (never printing tokens), and any `.env` files containing personal IDs.

---

### Phase 1 — Company GCP Project, Billing, Auth & Least-Privilege IAM `[MANUAL + APPROVAL GATE]`

#### Option 1 (Recommended for Humans): Run the 6-Stage Interactive Browser Wizard `[MANUAL]`
This wizard opens every required Console / GA4 URL in your browser, tells you exactly what to click, securely captures public IDs and hidden secrets (`chmod 600`), runs isolated `gcloud` login, and prints the exact automated handoff commands at the end:

```bash
bash .agents/skills/ga4-bigquery-company-connect/scripts/company_onboarding_wizard.sh
```

#### Option 2 (Manual Console Steps + CLI):
1. **`[MANUAL]`** Sign in at [Google Cloud Console](https://console.cloud.google.com/) with your **company Google Workspace account**.
2. **`[MANUAL]`** Create or select your company project (`<COMPANY_GCP_PROJECT_ID>`, e.g. `gns-analytics-stag` or `gns-analytics-prod`) under your company Organization/Folder.
3. **`[MANUAL]`** Link an active **Cloud Billing Account** at [GCP Billing](https://console.cloud.google.com/billing).
   - *Why required?* Free BigQuery Sandbox auto-expires tables after **60 days** and blocks GA4 Streaming Export (`events_intraday_*`). Note that BigQuery still includes **1 TiB/month free query scans + 10 GiB/month free storage** on billed projects!
4. **`[MANUAL]`** Lock your **BigQuery Location** (`BQ_LOCATION`):
   - **Recommended for goodNstay (Vietnam / Korea / APAC)**: `asia-southeast1` (Singapore) or `asia-northeast3` (Seoul).
   - **CRITICAL**: BigQuery datasets cannot be moved between locations after creation. GA4 Export, OLTP Replica, and Gold Marts **MUST** share the exact same `BQ_LOCATION`.
5. **`[MANUAL]`** Create a monthly **Billing Budget Alert** (`50%`, `80%`, `100%`) at [GCP Billing Budgets](https://console.cloud.google.com/billing/budgets) and optionally cap project-level BigQuery quota (`QueryUsagePerDay`) in **IAM & Admin → Quotas & System Limits**.
6. **`[MANUAL]`** Authenticate your workstation with an **isolated named `gcloud` configuration** (so company credentials never collide with personal accounts):
   ```bash
   gcloud config configurations create company-analytics
   gcloud auth login --update-adc
   gcloud config set core/project <COMPANY_GCP_PROJECT_ID> --quiet
   gcloud auth application-default set-quota-project <COMPANY_GCP_PROJECT_ID> --quiet
   ```
7. **`[APPROVAL GATE]`** Generate the reviewable least-privilege API & IAM provisioning script (creates **zero** static JSON keys):
   ```bash
   python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py generate-iam-plan \
     --project-id <COMPANY_GCP_PROJECT_ID> \
     --location asia-southeast1 \
     --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
     --dataset-oltp gns_oltp_replica \
     --dataset-mart gns_analytics_mart \
     --developer-email dev@yourcompany.com \
     --output /tmp/provision_company_gcp_iam.sh
   ```
   **CTO / GCP Admin reviews `/tmp/provision_company_gcp_iam.sh`**, then executes it:
   ```bash
   bash /tmp/provision_company_gcp_iam.sh
   ```

---

### Phase 2 — Company GA4 Property & BigQuery Export Link `[MANUAL]`

Because Google Analytics 4 linking requires interactive organization permissions in Google Analytics Admin, this phase is **explicitly manual**:

1. **`[MANUAL]`** Open [Google Analytics](https://analytics.google.com/) using your company Google account (with **Editor** or **Administrator** role on the GA4 property + **Owner** on `<COMPANY_GCP_PROJECT_ID>`).
2. **`[MANUAL]`** Create/select separate GA4 Properties for **Staging** and **Production** (never mix staging QA traffic into production analytics!).
3. **`[MANUAL]`** Record two public identifiers:
   - **GA4 Property ID** (`Admin → Property Settings` → numeric ID, e.g., `412345678`)
   - **Measurement ID** (`Admin → Data collection and modification → Data streams → Web` → `G-XXXXXXXXXX`)
4. **`[MANUAL]`** Increase **Event Data Retention** from the default 2 months to **14 months** (`Admin → Data collection and modification → Data retention`).
5. **`[MANUAL — Optional for Backend Server Events]`** For server-side Measurement Protocol events (`auto_bid`, `offer_ttl_expired`, `payment_complete` webhooks):
   - Go to `Admin → Data streams → Web → Measurement Protocol API secrets → Create`.
   - Store the secret in **Google Cloud Secret Manager** (never commit to Git, never put in `VITE_*` frontend variables!).
   - Always validate MP payloads against `POST https://www.google-analytics.com/debug/mp/collect` with `"validation_behavior": "ENFORCE_RECOMMENDATIONS"` (production `/mp/collect` silently returns `HTTP 204` even on malformed payloads!).
6. **`[MANUAL — CRITICAL]`** Link GA4 → BigQuery Export:
   - Go to `Admin → Product Links → BigQuery Links → Link`.
   - Click **Choose a BigQuery project** → select `<COMPANY_GCP_PROJECT_ID>`.
   - Select **BigQuery Data Location** = **exact same `<BQ_LOCATION>`** locked in Phase 1.
   - Check **Daily** export (`events_YYYYMMDD` — **\$0** up to 1,000,000 events/day on GA4 Standard; backfills late events for 72h).
   - *(Recommended for real-time "Today" KPIs)* Check **Streaming** export (`events_intraday_YYYYMMDD` — unlimited events/day, ~\$0.05/GB ≈ \$0.08 per 1M events; requires active Billing Account).
   - Click **Submit**. Google automatically creates dataset `analytics_<GA4_PROPERTY_ID>` (within 24h for Daily; ~15 minutes for Streaming after the first event).
7. **`[MANUAL — Frontend Team]`** Install `gtag.js` or GTM using the company `G-XXXXXXXXXX` Measurement ID, emit the canonical 45 events (`docs/analytics-and-schema/goodNstay_Dashboard_Event_Metadata_Mapping.md`), respect GA4 limits (`<= 25` params/event, `<= 40` char names, `<= 100` char string values), and forward `client_id` + `session_id` to backend for MP stitching.

---

### Phase 3 — BigQuery Warehouse & Medallion SQL Marts `[AUTO]`

Choose **Mode A (Production Real Data)** or **Mode B (5-Minute Company Sandbox Demo)**:

#### Mode A — Production / Staging with Real Company GA4 + OLTP Replica `[AUTO]`
Prerequisites: `analytics_<GA4_PROPERTY_ID>` has at least 1 `events_*` table and `<BQ_DATASET_OLTP>` contains your 4 synced OLTP/RBAC tables (`partner_user_branch_access`, `partner_branches`, `bid_offers_and_orders`, `payout_batches` — schemas in `dashboard/bigquery-bff/schemas/oltp_*.json`).

```bash
# 1. Dry-run preview (0 mutations)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode production \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart

# 2. Apply initial Silver + Gold build
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode production \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart \
  --apply

# 3. Render the Production Rolling 3-Day Incremental Scheduled Query SQL
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py render-sql \
  --template incremental \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --dataset-ga4 analytics_<GA4_PROPERTY_ID> \
  --dataset-oltp gns_oltp_replica \
  --dataset-mart gns_analytics_mart \
  --output /tmp/scheduled_incremental_marts.sql
```

Then schedule `/tmp/scheduled_incremental_marts.sql` in **BigQuery Studio → Scheduled queries** (or Dataform) every **15–60 minutes** running as `gns-bq-etl-runner@<COMPANY_GCP_PROJECT_ID>.iam.gserviceaccount.com`. It unions finalized `events_*` with today's `events_intraday_*` (deduplicating finalized dates) and only refreshes the rolling 3-day window!

#### Mode B — 5-Minute Company Sandbox Bootstrap (Verify Live Dashboard Immediately!) `[AUTO]`
If the CTO wants to see the full Optibide Partner Hub working on the company's GCP account **today** before real GA4/OLTP CDC streams are live:

```bash
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py bootstrap-warehouse \
  --mode demo \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 gns_sim_ga4 \
  --dataset-oltp gns_sim_oltp \
  --dataset-mart gns_analytics_mart \
  --apply
```

This creates all 3 datasets in `<BQ_LOCATION>`, generates & loads 30 days of synthetic GA4 + OLTP/RBAC tables (0% PII), and builds all 4 partitioned/clustered Silver & Gold marts automatically!

---

### Phase 4 — Zero-Code-Edit Application Cutover `[AUTO]`

Generate/update all gitignored `.env` files (`chmod 600`, auto-generating a cryptographically secure 64-hex-char `BFF_JWT_SECRET`):

```bash
# 1. Dry-run preview first (secrets always redacted)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <analytics_GA4_PROPERTY_ID_or_gns_sim_ga4> \
  --dataset-oltp <gns_oltp_replica_or_gns_sim_oltp> \
  --dataset-mart gns_analytics_mart \
  --reference-end-date <auto_or_2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182"

# 2. Apply to disk (chmod 600)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py configure-env \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <analytics_GA4_PROPERTY_ID_or_gns_sim_ga4> \
  --dataset-oltp <gns_oltp_replica_or_gns_sim_oltp> \
  --dataset-mart gns_analytics_mart \
  --reference-end-date <auto_or_2026-11-06> \
  --ga4-property-id <GA4_PROPERTY_ID> \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --cors-origins "http://localhost:5182,http://127.0.0.1:5182" \
  --apply
```

> **Tip**: Use `--reference-end-date auto` for live company GA4/OLTP data (rolling UTC today / 7d / 30d). Use `--reference-end-date 2026-11-06` only when running Mode B (the 30-day deterministic sandbox demo).

Start the services locally (or deploy `dashboard/bigquery-bff` to Cloud Run with the attached `gns-bq-bff-reader` Service Account):
```bash
# Terminal 1 — BigQuery BFF (:4000, auto-loads dashboard/bigquery-bff/.env)
cd dashboard/bigquery-bff && npm run dev

# Terminal 2 — Optibide Partner Hub (:5182)
cd dashboard/dashboard && npm run dev
```

---

### Phase 5 — Automated End-to-End Verification Gate `[AUTO]`

Run the automated verifier (checks zero personal leaks, `chmod 600`, dataset location parity, `requirePartitionFilter`, `\$0` dry-run scan `< 25 MiB`, live BFF `/api/v1/health`, and optional GA4 MP `/debug/mp/collect`):

```bash
# Optional: export GA4_MP_API_SECRET via environment (never pass secret on CLI args)
python3 .agents/skills/ga4-bigquery-company-connect/scripts/company_gcp_migrate.py verify \
  --project-id <COMPANY_GCP_PROJECT_ID> \
  --location asia-southeast1 \
  --dataset-ga4 <BQ_DATASET_GA4> \
  --dataset-oltp <BQ_DATASET_OLTP> \
  --dataset-mart gns_analytics_mart \
  --bff-url http://127.0.0.1:4000 \
  --ga4-measurement-id <G-XXXXXXXXXX> \
  --json
```

Also run the automated test gates:
```bash
# 1. BigQuery BFF unit & viewport tests
cd dashboard/bigquery-bff && npm run typecheck && npm run test:unit && node --test dist/tests/viewport-embed.test.js

# 2. Analytics Notebooks unit tests
analytics-notebooks/.venv/bin/python -W error -m unittest discover -s analytics-notebooks/tests -v

# 3. Migration skill unit tests
python3 -W error -m unittest discover -s .agents/skills/ga4-bigquery-company-connect/tests -v

# 4. Inspect live health JSON directly
curl -sS http://127.0.0.1:4000/api/v1/health | python3 -m json.tool
```

**Expected `/api/v1/health` proof**: `"ok": true`, `"gcpProjectId": "<COMPANY_GCP_PROJECT_ID>"`, `"bqLocation": "<BQ_LOCATION>"`, `"datasets": { "ga4": "...", "oltp": "...", "mart": "..." }`, `"enableDryRunPreflight": true`, `"cumulativeEstimatedUsd": 0`.

---

## 5. Least-Privilege IAM, Keyless Auth & Cost Guardrails

### 5.1 Three Scoped Service Accounts (Zero Static JSON Keys)

| Service Account | Service | Project Role | Dataset Roles (Strict) | Explicitly Denied |
| :--- | :--- | :--- | :--- | :--- |
| **`gns-bq-bff-reader`** | `dashboard/bigquery-bff` | `roles/bigquery.jobUser` | `dataViewer` on `<BQ_DATASET_MART>` & `<BQ_DATASET_OLTP>` | **NO access** to raw `analytics_<id>`; **NO write/DDL/DML** anywhere |
| **`gns-bq-etl-runner`** | Scheduled Queries / Dataform | `roles/bigquery.jobUser` | `dataViewer` on GA4 + OLTP; `dataEditor` **ONLY** on `<BQ_DATASET_MART>` | **NO write** to raw GA4 or OLTP source datasets |
| **`gns-notebook-analyst`** | `analytics-notebooks` | `roles/bigquery.jobUser`, `roles/bigquery.readSessionUser` | `dataEditor` **ONLY** on `<BQ_DATASET_MART>` (for AI insights writeback) | **NO write** to raw GA4 or OLTP datasets |

### 5.2 Keyless Authentication Matrix by Environment

- **Local Development / AI Agent**: `gcloud auth login --update-adc` + optional **Service Account Impersonation** (`gcloud config set auth/impersonate_service_account gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` with `roles/iam.serviceAccountTokenCreator`). Zero downloaded `.json` private keys.
- **GCP Production (Cloud Run / GKE / GCE)**: **Attach** `gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` directly to the Cloud Run service (or GKE Workload Identity). `@google-cloud/bigquery` automatically obtains short-lived tokens from the metadata server.
- **AWS / Azure / GitHub Actions / On-Prem**: Use **Workload Identity Federation (WIF)** credential config JSON (contains zero private keys).

### 5.3 Multi-Layer Cost Shield (Expected Cost: `~$1–$5 / month` at 10M Events / 200 Hotels)
1. **BFF 6-Layer Cost Guard (`costGuard.ts`)**: (1) Static SQL safety guard (blocks `SELECT *`, DML/DDL, multi-statement), (2) Per-user rate limiter (`60 req/min`, Force Refresh `10/min`), (3) Two-tier TTL cache (`60s` today / `15m` history) + Singleflight anti-stampede + BigQuery 24h native cache (`\$0`), (4) Rolling 24h circuit breaker (`500 MiB/24h` ≈ `\$0.003/day`), (5) `\$0` Dry-Run Pre-Flight before every query, (6) Hard per-query `maximumBytesBilled` (`25 MiB` default, clamped `<= 100 MiB`) + `10s` timeout.
2. **Warehouse Partitioning**: `PARTITION BY metric_date` + `require_partition_filter = true` + `CLUSTER BY partner_id, branch_id` (~43 KB per query).
3. **GCP Console Layer**: Billing Budget Alerts (`50%`, `80%`, `100%`) + BigQuery Project Custom Quota (`QueryUsagePerDay`).

---

## 6. Production Hardening Checklist (Staging → Production)

Before serving live hotel partners on `https://partner.goodnstay.com`:

- [ ] **Replace Demo Auth (`/api/v1/auth/session`)**: Verify your company API Gateway JWT via **RS256/ES256 JWKS** and disable the demo profile login route when `NODE_ENV=production`.
- [ ] **Externalize Cache & Rate Limiter to Redis**: Move `BigQueryCostGuard` cache/rate-limit/24h-budget maps to **Redis / Memorystore** for multi-instance Cloud Run/K8s deployments.
- [ ] **Disable Seed Fallback in Production**: Keep `BFF_OFFLINE_SEED_FALLBACK=false` so GCP/IAM errors surface immediately in monitoring instead of silently rendering demo seed data.
- [ ] **Lock CORS & CSP**: Set `CORS_ALLOWED_ORIGINS=https://partner.goodnstay.com` and `VIEWPORT_ALLOWED_ORIGINS=https://bi.goodnstay.com`; remove local/tunnel wildcards.
- [ ] **Mount Secrets via Secret Manager**: Store `BFF_JWT_SECRET`, `GA4_MP_API_SECRET`, and `OPENAI_API_KEY` in Google Cloud Secret Manager.
- [ ] **Real OLTP Sync**: Stream PostgreSQL OLTP tables (`partner_user_branch_access`, `partner_branches`, `bid_offers_and_orders`, `payout_batches`) into `<BQ_DATASET_OLTP>` via **Datastream CDC** or **BigQuery Storage Write API** (2 TiB/month free tier).
- [ ] **BI Tool Plug-In (Optional)**: Set `VIEWPORT_PROVIDER=superset|metabase|looker` + `VIEWPORT_OVERVIEW_EMBED_URL` / `VIEWPORT_DEEP_EMBED_URL` in BFF `.env` — zero Frontend changes required!

---

## 7. Troubleshooting Matrix

| Symptom / Error | Root Cause | Exact Fix |
| :--- | :--- | :--- |
| `Not found: Dataset ... in location asia-southeast1` | GA4 BigQuery Link was created in `US` while BFF/Mart uses `asia-southeast1` (or vice versa) | Verify location via `bq show --format=json <PROJECT>:<DATASET>`. Recreate the mismatched dataset/link so GA4, OLTP, Mart, and `BQ_LOCATION` match **100%**. |
| `analytics_<GA4_PROPERTY_ID>` missing right after linking | GA4 Daily Export takes up to **24 hours** to create its first daily shard | Enable **Streaming Export** (`events_intraday_*`, appears in ~15 min after first event), OR use Mode B (`--mode demo`) while waiting for first GA4 batch. |
| `403 Access Denied: User does not have bigquery.jobs.create` | Principal lacks project-level `roles/bigquery.jobUser` (having `dataViewer` alone is insufficient!) | Grant `roles/bigquery.jobUser` on `<COMPANY_GCP_PROJECT_ID>` (included in `generate-iam-plan`). |
| `PERMISSION_DENIED: quota project` on local laptop | ADC quota project still points to old `aevo-512307` or user lacks `serviceusage.services.use` | Run `gcloud auth application-default set-quota-project <COMPANY_GCP_PROJECT_ID> --quiet` or re-run `gcloud auth login --update-adc`. |
| `Cannot query over table without a filter over column(s) 'metric_date'` | Safety feature `require_partition_filter = true` working as designed | Always include `WHERE metric_date BETWEEN @startDate AND @endDate` in ad-hoc SQL queries. |
| Live company dashboard returns `0` rows on real data | `BQ_REFERENCE_END_DATE` left at demo date `2026-11-06` instead of `auto` | Set `BQ_REFERENCE_END_DATE=auto` in `dashboard/bigquery-bff/.env` and restart BFF. |
| `HTTP 400 BQ_COST_LIMIT_EXCEEDED` | Query dry-run exceeded `BQ_MAX_BYTES_BILLED` (`25 MiB`) — **\$0 billed!** | Confirm query reads Gold Mart (`mart_*`) with `metric_date` partition filter, never raw `events_*`. |
| GA4 Measurement Protocol returns `204` but events don't appear | Production `/mp/collect` silently accepts invalid payloads | Send test payload to `POST https://www.google-analytics.com/debug/mp/collect` and fix every item in `validationMessages[]` (ensure `client_id`, `session_id`, `engagement_time_msec` are present). |

---

## 8. Decommissioning Personal Account (`aevo-512307` / Minh) & Rollback

### Safe Decommissioning (Run ONLY After Phase 5 Passes)
1. Confirm `company_gcp_migrate.py audit --json` reports `"personalLeakCount": 0` and `"pointsToPersonalPoc": false`.
2. On shared machines, revoke personal credentials:
   ```bash
   gcloud auth application-default revoke
   gcloud auth revoke <personal-email>
   gcloud config configurations activate company-analytics
   ```
3. Check IDE / MCP configs (`~/.gemini/config/mcp_config.json`, etc.) and update any BigQuery/GCP project flags from `aevo-512307` to `<COMPANY_GCP_PROJECT_ID>`.
4. Monitor GCP Cloud Monitoring on `aevo-512307` for **48 hours** to verify `0` incoming BigQuery jobs before archiving or deleting personal POC datasets.

### Instant Rollback Plan (Zero Downtime)
Because zero code was changed to bind a specific project, rolling back (e.g., to a previous staging project or offline seed mode) takes **< 30 seconds**:
- Switch `GCP_PROJECT_ID`, `BQ_LOCATION`, `BQ_DATASET_*` in `dashboard/bigquery-bff/.env` (or revert Cloud Run revision to the previous revision) and restart BFF.
- For immediate frontend continuity during any warehouse outage, Partners can toggle `Local JSON` or rely on the previous Cloud Run revision.

---

## 9. Copy-Paste CTO → AI Agent Handoff Prompt (English)

> Paste the block below into Antigravity, Claude Code, or Codex after completing the 10-minute manual steps (or right after running `company_onboarding_wizard.sh`):

```text
Activate the `ga4-bigquery-company-connect` skill (if not installed in `.agents/skills/`, install it first with `bash ga4-bigquery-company-connect/skill/install_skill.sh`).

Migrate our goodNstay GA4 & BigQuery stack (`dashboard/bigquery-bff`, `analytics-notebooks`, `dashboard/dashboard`) from the personal POC (`aevo-512307`) to our company GCP & GA4 account using these target parameters:
- Company GCP_PROJECT_ID: <YOUR_COMPANY_GCP_PROJECT_ID>
- Locked BQ_LOCATION: <asia-southeast1 | asia-northeast3 | US>
- Mode: <production | demo>
- GA4_PROPERTY_ID: <NUMERIC_GA4_PROPERTY_ID>
- GA4_MEASUREMENT_ID: <G-XXXXXXXXXX>
- BQ_DATASET_GA4: <analytics_GA4_PROPERTY_ID or gns_sim_ga4>
- BQ_DATASET_OLTP: <gns_oltp_replica or gns_sim_oltp>
- BQ_DATASET_MART: gns_analytics_mart
- BQ_REFERENCE_END_DATE: <auto | 2026-11-06>
- CORS_ALLOWED_ORIGINS: <https://partner.stag.goodnstay.com,http://localhost:5182>
- Developer Email (for keyless SA Impersonation, optional): <dev@company.com>

Execution rules:
1. Run Phase 0 `audit --json` first.
2. Respect [MANUAL] and [APPROVAL GATE] boundaries: generate the IAM & API script (`/tmp/provision_company_gcp_iam.sh`) and pause for my approval before mutating GCP IAM/APIs/Billing.
3. Run all [AUTO] steps (`bootstrap-warehouse`, `render-sql --template incremental`, `configure-env --apply`, and `verify --json`) with `--dry-run` preview first.
4. Never print or commit any secrets or static JSON keys.
5. Report a clear PASS/FAIL verification table and list any remaining manual steps.
```
