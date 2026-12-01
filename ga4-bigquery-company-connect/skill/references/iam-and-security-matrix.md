# Least-Privilege IAM, Auth Strategy & Production Cutover Matrix

Consult this reference during **Phase 1 (IAM & APIs)**, **Phase 4 (Production Cutover)**, and **Phase 6 (Personal Account Decommissioning)**.

---

## 1. Required Google Cloud APIs (`--project=<COMPANY_GCP_PROJECT_ID>`)

| API Service Name | Required For | Notes |
| :--- | :--- | :--- |
| `bigquery.googleapis.com` | BigQuery SQL queries, BFF, Notebooks, GA4 Export | Core warehouse API |
| `bigquerystorage.googleapis.com` | Fast Storage Read/Write API (Notebooks `pyarrow`, OLTP CDC) | 2 TiB/month free Write API tier |
| `bigquerydatatransfer.googleapis.com` | BigQuery Scheduled Queries (rolling 3-day incremental marts) | Required for scheduled SQL refreshes |
| `iam.googleapis.com` | Managing least-privilege Service Accounts | Core IAM API |
| `iamcredentials.googleapis.com` | Short-lived tokens for Service Account Impersonation & WIF | Eliminates static JSON keys |
| `analyticsadmin.googleapis.com` | *(Optional)* Programmatic GA4 property/link inspection | Optional if linking via GA4 Admin UI |
| `secretmanager.googleapis.com` | *(Production)* Storing `BFF_JWT_SECRET`, `GA4_MP_API_SECRET`, `OPENAI_API_KEY` | Recommended for Cloud Run / GKE |

> **Approval Gate:** Never run `gcloud services enable` autonomously without explicit human consent. Present the generated script from `company_gcp_migrate.py generate-iam-plan` first.

---

## 2. Three Least-Privilege Service Accounts (Zero Over-Privileged `Owner`/`Editor`)

| Service Account | Workload | Project-Level Role | Dataset-Level Roles (Strictly Scoped) | Forbidden Access |
| :--- | :--- | :--- | :--- | :--- |
| **`gns-bq-bff-reader`** | `dashboard/bigquery-bff` (`:4000` / Cloud Run) | `roles/bigquery.jobUser` | `roles/bigquery.dataViewer` on `<BQ_DATASET_MART>` and `<BQ_DATASET_OLTP>` *(or only Authorized Views over OLTP)* | **NO access** to raw `analytics_<GA4_PROPERTY_ID>` (contains `user_pseudo_id`/raw telemetry); **NO write/DDL/DML** permissions anywhere |
| **`gns-bq-etl-runner`** | BigQuery Scheduled Queries / Dataform / CDC | `roles/bigquery.jobUser` | `roles/bigquery.dataViewer` on `analytics_<GA4_PROPERTY_ID>` + `<BQ_DATASET_OLTP>`; `roles/bigquery.dataEditor` **ONLY** on `<BQ_DATASET_MART>` | **NO write access** to raw GA4 or OLTP source datasets |
| **`gns-notebook-analyst`** | `analytics-notebooks` (JupyterLab / BigQuery Studio / Papermill) | `roles/bigquery.jobUser` + `roles/bigquery.readSessionUser` | `roles/bigquery.dataViewer` on `<BQ_DATASET_MART>` (add `roles/bigquery.dataEditor` on `<BQ_DATASET_MART>` only if publishing `mart_property_ai_insights`) | **NO write access** to OLTP or raw GA4 datasets |

### Why NOT BigQuery Row-Level Security (`CREATE ROW ACCESS POLICY`) for External Hotels?
Google Cloud's BigQuery RLS documentation explicitly states that tables with row access policies **cannot be accelerated by BI Engine**, **cannot participate in Materialized Views**, and **disable partition pruning** in several query patterns. Additionally, hotel partners authenticate with **goodNstay application JWTs** (`staff_user_id`), not Google IAM accounts (`SESSION_USER()`). Therefore:
- Isolate tenants at the BFF server using verified JWT claims (`partnerId`, `allowedBranchIds`, `canViewFinancials`) + 100% **Parameterized Queries** (`WHERE branch_id IN UNNEST(@branchIds)`).
- Combine with **Authorized Views** when exposing subsets of OLTP data to BI tools.

---

## 3. Authentication Method by Runtime Environment

| Runtime Environment | Recommended Method | What to Configure | Avoid |
| :--- | :--- | :--- | :--- |
| **Local Developer / AI Agent Workstation** | **User ADC** or **Service Account Impersonation** | `gcloud auth login --update-adc` (and optionally `gcloud config set auth/impersonate_service_account gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` after granting `roles/iam.serviceAccountTokenCreator`) | Downloading long-lived `.json` Service Account keys to laptops |
| **Google Cloud Run / GKE / Compute Engine** | **Attached Custom Service Account** | Attach `gns-bq-bff-reader@<PROJECT>.iam.gserviceaccount.com` to the Cloud Run service / GKE Workload Identity; `@google-cloud/bigquery` reads short-lived tokens automatically via metadata server | Setting `GOOGLE_APPLICATION_CREDENTIALS` with a static key or using the default Compute Engine SA |
| **AWS / Azure / GitHub Actions / On-Prem** | **Workload Identity Federation (WIF)** | Exchange external OIDC/IAM token for short-lived GCP access token via WIF credential configuration JSON (`--cred-file` / `GOOGLE_APPLICATION_CREDENTIALS` pointing to WIF config, which holds **zero** private keys) | Exporting static SA private key JSON into CI secrets |

---

## 4. Production Hardening Checklist (Beyond Local POC)

| Area | POC / Demo State | Production Company Target |
| :--- | :--- | :--- |
| **Auth / JWT** | Demo `POST /api/v1/auth/session` signing HS256 JWT via `BFF_JWT_SECRET` | Verify company API Gateway JWT via **RS256 / ES256 JWKS endpoint** (disable `/api/v1/auth/session` in `NODE_ENV=production`) |
| **Cache & Rate Limiter** | In-process RAM Maps (`BigQueryCostGuard`) | Shared **Redis / Memorystore** so 60 req/min rate limit, TTL cache, and 24h byte circuit breaker stay consistent across horizontal replicas |
| **Offline Seed Fallback** | `BFF_OFFLINE_SEED_FALLBACK=true` in dev | **`BFF_OFFLINE_SEED_FALLBACK=false`** in Staging/Production so GCP/IAM outages alert immediately instead of serving mock data |
| **CORS & CSP** | `localhost:5182`, `*.ts.net` | Lock `CORS_ALLOWED_ORIGINS` strictly to `https://partner.goodnstay.com` (or `https://partner.stag.goodnstay.com`) and remove tunnel wildcards |
| **Secrets** | Local `.env` (`chmod 600`, gitignored) | **Google Cloud Secret Manager** mounted as runtime env vars on Cloud Run / K8s External Secrets |
| **Cost Controls** | 6-layer BFF shield (25 MiB/query, 500 MiB/24h) | Keep 6-layer BFF shield **PLUS** GCP Billing Budget Alerts (`50%`/`80%`/`100%`) **PLUS** BigQuery project Custom Quota (`QueryUsagePerDay`) |
| **OLTP Sync** | Static JSONL upload (`gns_sim_oltp`) | **Datastream CDC** (PostgreSQL → BigQuery) or scheduled **BigQuery Storage Write API** sync into `<BQ_DATASET_OLTP>` |

---

## 5. Personal Account (`aevo-512307` / Minh) Decommissioning Checklist

Execute **only after** Phase 5 `verify` returns `100% PASS` on the company project:
1. Run `company_gcp_migrate.py audit` and confirm `personal_leak_count == 0` across all active `.env` files.
2. Confirm `/api/v1/health` returns `"gcpProjectId": "<COMPANY_GCP_PROJECT_ID>"` (not `aevo-512307`).
3. On any workstation that no longer needs access to Minh's personal POC:
   - `gcloud auth application-default revoke`
   - `gcloud auth revoke <personal-email>`
   - Switch active configuration: `gcloud config configurations activate <company-config>`
4. Check MCP server configs (`~/.gemini/config/mcp_config.json` or IDE settings) and update any BigQuery/GCP project flags from `aevo-512307` to `<COMPANY_GCP_PROJECT_ID>`.
5. Verify in GCP Cloud Monitoring on `aevo-512307` that BigQuery job count drops to `0` for 48 hours before archiving or deleting personal POC datasets.
