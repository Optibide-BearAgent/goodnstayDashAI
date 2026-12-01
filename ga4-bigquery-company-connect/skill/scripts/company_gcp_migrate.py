#!/usr/bin/env python3
"""
goodNstay GA4 & BigQuery Company Connection Automation CLI.

Replaces personal POC GCP/GA4 settings (`aevo-512307` / Minh) with ANY company
Google Cloud Project & GA4 Property across:
  - dashboard/bigquery-bff (`.env`, SQL marts, datasets)
  - analytics-notebooks (`.env`)
  - dashboard/dashboard (optional `.env.local`)

Subcommands:
  audit               Pre-flight read-only check of CLI tools, gcloud auth, ADC & personal leaks
  render-sql          Render parameterized Silver+Gold bootstrap or 3-day incremental SQL
  generate-iam-plan   Generate reviewable least-privilege gcloud/bq IAM & API script (Approval Gate)
  configure-env       Idempotently preview/write chmod-600 .env files (dry-run by default)
  bootstrap-warehouse Create datasets, optionally load demo shards, and build SQL marts
  verify              End-to-end automated verification (hygiene, GCP/BQ, $0 dry-run, BFF health, GA4 MP)

Zero external Python dependencies (100% Python 3 stdlib). Never prints secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any

PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
DATASET_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,1023}$")
LOCATION_RE = re.compile(r"^[A-Za-z0-9-]+$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GA4_PROPERTY_RE = re.compile(r"^\d{5,20}$")
GA4_MEASUREMENT_RE = re.compile(r"^G-[A-Za-z0-9]{6,20}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

PERSONAL_LEAK_MARKERS = (
    "aevo-512307",
    "bao-minh-nguyens-macbook-pro",
    "tail6930d7.ts.net",
)

SECRET_ENV_KEYS = {
    "BFF_JWT_SECRET",
    "OPENAI_API_KEY",
    "GA4_MP_API_SECRET",
    "JIRA_API_TOKEN",
    "GNS_STAG_PASSWORD",
}

REQUIRED_GCP_APIS = (
    "bigquery.googleapis.com",
    "bigquerystorage.googleapis.com",
    "bigquerydatatransfer.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "secretmanager.googleapis.com",
)


def find_repo_root(start: Path | None = None) -> Path:
    current = (start or Path(__file__).resolve()).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "dashboard" / "bigquery-bff").is_dir():
            return candidate
    raise FileNotFoundError(
        "Could not locate repository root containing `dashboard/bigquery-bff/`. "
        "Pass `--repo-root <path>` explicitly."
    )


def validate_project_id(value: str) -> str:
    cleaned = value.strip()
    if not PROJECT_ID_RE.match(cleaned):
        raise ValueError(
            f"Invalid GCP project ID '{cleaned}'. Must be 6-30 chars [a-z0-9-], starting with a letter."
        )
    return cleaned


def validate_dataset(value: str, label: str = "dataset") -> str:
    cleaned = value.strip()
    if not DATASET_RE.match(cleaned):
        raise ValueError(
            f"Invalid BigQuery dataset identifier for {label}: '{cleaned}'. "
            f"Must match {DATASET_RE.pattern}."
        )
    return cleaned


def validate_location(value: str) -> str:
    cleaned = value.strip()
    if not LOCATION_RE.match(cleaned):
        raise ValueError(
            f"Invalid BigQuery location '{cleaned}'. Examples: asia-southeast1, asia-northeast3, US, EU."
        )
    return cleaned


def validate_iso_date(value: str, label: str = "date") -> str:
    cleaned = value.strip()
    if not ISO_DATE_RE.match(cleaned):
        raise ValueError(f"Invalid {label} '{cleaned}'. Expected YYYY-MM-DD.")
    date.fromisoformat(cleaned)
    return cleaned


def validate_reference_end_date(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned == "auto":
        return "auto"
    return validate_iso_date(value, "reference-end-date")


def parse_dotenv_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        val = raw_val.strip()
        if len(val) >= 2 and ((val[0] == "'" and val[-1] == "'") or (val[0] == '"' and val[-1] == '"')):
            val = val[1:-1]
        if key:
            result[key] = val
    return result


def upsert_dotenv_file(path: Path, updates: dict[str, str], dry_run: bool = True) -> dict[str, Any]:
    """Idempotently upsert KEY=VALUE entries in a .env file with chmod 600, never echoing secrets."""
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    rendered_content = "\n".join(new_lines) + "\n"
    redacted_preview = {
        k: ("<REDACTED_SECRET>" if k in SECRET_ENV_KEYS else v)
        for k, v in updates.items()
    }

    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered_content, encoding="utf-8")
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)

    return {
        "path": str(path),
        "action": "DRY_RUN" if dry_run else "WRITTEN_CHMOD_600",
        "updatedKeys": sorted(updates.keys()),
        "preview": redacted_preview,
    }


def _run_cmd(cmd: list[str], timeout: int = 30, stdin_text: str | None = None) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError:
        return 127, "", f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout}s: {' '.join(cmd)}"


def inspect_adc_metadata() -> dict[str, Any]:
    """Read ONLY non-secret metadata (type, quota_project_id) from local ADC file."""
    gac_env = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    default_adc = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    adc_path = Path(gac_env).expanduser() if gac_env else default_adc
    if not adc_path.exists():
        return {
            "source": "GOOGLE_APPLICATION_CREDENTIALS" if gac_env else "default_adc",
            "exists": False,
            "path": str(adc_path),
        }
    try:
        raw = json.loads(adc_path.read_text(encoding="utf-8"))
        cred_type = str(raw.get("type", "unknown"))
        return {
            "source": "GOOGLE_APPLICATION_CREDENTIALS" if gac_env else "default_adc",
            "exists": True,
            "path": str(adc_path),
            "credentialType": cred_type,
            "quotaProjectId": raw.get("quota_project_id"),
            "serviceAccountEmail": raw.get("client_email"),
            "warningStaticJsonKey": cred_type == "service_account",
        }
    except Exception as exc:
        return {
            "source": "GOOGLE_APPLICATION_CREDENTIALS" if gac_env else "default_adc",
            "exists": True,
            "path": str(adc_path),
            "error": f"Unable to parse ADC JSON: {type(exc).__name__}",
        }


def scan_env_personal_leaks(repo_root: Path) -> list[dict[str, str]]:
    """Scan active local .env files for leftover personal POC identifiers."""
    targets = [
        repo_root / "dashboard" / "bigquery-bff" / ".env",
        repo_root / "analytics-notebooks" / ".env",
        repo_root / "dashboard" / "dashboard" / ".env.local",
        repo_root / "dashboard" / "dashboard" / ".env",
    ]
    findings: list[dict[str, str]] = []
    for path in targets:
        if not path.exists():
            continue
        parsed = parse_dotenv_file(path)
        for key, val in parsed.items():
            if key in SECRET_ENV_KEYS:
                continue
            lowered = val.lower()
            for marker in PERSONAL_LEAK_MARKERS:
                if marker in lowered:
                    findings.append(
                        {
                            "file": str(path.relative_to(repo_root)),
                            "key": key,
                            "marker": marker,
                        }
                    )
    return findings


def render_sql_template(
    repo_root: Path,
    template_kind: str,
    project_id: str,
    dataset_ga4: str,
    dataset_oltp: str,
    dataset_mart: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    pid = validate_project_id(project_id)
    ds_ga4 = validate_dataset(dataset_ga4, "dataset_ga4")
    ds_oltp = validate_dataset(dataset_oltp, "dataset_oltp")
    ds_mart = validate_dataset(dataset_mart, "dataset_mart")

    sql_dir = repo_root / "dashboard" / "bigquery-bff" / "sql"
    if template_kind == "bootstrap":
        tpl_path = sql_dir / "build_analytics_marts.template.sql"
    elif template_kind == "incremental":
        tpl_path = sql_dir / "scheduled_incremental_marts.template.sql"
    else:
        raise ValueError(f"Unsupported template kind '{template_kind}'. Expected 'bootstrap' or 'incremental'.")

    if not tpl_path.exists():
        raise FileNotFoundError(f"SQL template not found: {tpl_path}")

    resolved_end = validate_iso_date(end_date, "end_date") if end_date else date.today().isoformat()
    resolved_start = (
        validate_iso_date(start_date, "start_date")
        if start_date
        else (date.fromisoformat(resolved_end) - timedelta(days=29)).isoformat()
    )
    if date.fromisoformat(resolved_start) > date.fromisoformat(resolved_end):
        raise ValueError(f"start_date ({resolved_start}) cannot be after end_date ({resolved_end}).")

    replacements = {
        "{{GCP_PROJECT_ID}}": pid,
        "{{BQ_DATASET_GA4}}": ds_ga4,
        "{{BQ_DATASET_OLTP}}": ds_oltp,
        "{{BQ_DATASET_MART}}": ds_mart,
        "{{START_DATE}}": resolved_start,
        "{{END_DATE}}": resolved_end,
        "{{START_SUFFIX}}": resolved_start.replace("-", ""),
        "{{END_SUFFIX}}": resolved_end.replace("-", ""),
    }

    sql_text = tpl_path.read_text(encoding="utf-8")
    for placeholder, val in replacements.items():
        sql_text = sql_text.replace(placeholder, val)

    leftovers = re.findall(r"\{\{[A-Z0-9_]+\}\}", sql_text)
    if leftovers:
        raise RuntimeError(f"Unresolved SQL placeholders remain: {sorted(set(leftovers))}")

    return sql_text


def build_iam_provisioning_script(
    project_id: str,
    location: str,
    dataset_ga4: str,
    dataset_oltp: str,
    dataset_mart: str,
    developer_email: str | None = None,
    enable_secret_manager: bool = True,
) -> str:
    pid = validate_project_id(project_id)
    loc = validate_location(location)
    ds_ga4 = validate_dataset(dataset_ga4, "dataset_ga4")
    ds_oltp = validate_dataset(dataset_oltp, "dataset_oltp")
    ds_mart = validate_dataset(dataset_mart, "dataset_mart")
    if developer_email:
        if not EMAIL_RE.match(developer_email.strip()):
            raise ValueError(f"Invalid --developer-email '{developer_email}'.")
        developer_email = developer_email.strip()

    apis = list(REQUIRED_GCP_APIS)
    if not enable_secret_manager and "secretmanager.googleapis.com" in apis:
        apis.remove("secretmanager.googleapis.com")

    bff_sa = f"gns-bq-bff-reader@{pid}.iam.gserviceaccount.com"
    etl_sa = f"gns-bq-etl-runner@{pid}.iam.gserviceaccount.com"
    nb_sa = f"gns-notebook-analyst@{pid}.iam.gserviceaccount.com"

    lines = [
        "#!/usr/bin/env bash",
        "# ==============================================================================",
        "# goodNstay Company GCP APIs, Datasets & Least-Privilege IAM Provisioning Plan",
        f"# Target Project : {pid}",
        f"# BigQuery Region: {loc}",
        f"# Datasets       : GA4={ds_ga4} | OLTP={ds_oltp} | Mart={ds_mart}",
        "#",
        "# APPROVAL GATE: Review every command below before executing as GCP Project Admin.",
        "# Zero static Service Account JSON keys are created by this script.",
        "# ==============================================================================",
        "set -euo pipefail",
        "",
        f"PROJECT_ID='{pid}'",
        f"BQ_LOCATION='{loc}'",
        f"DATASET_GA4='{ds_ga4}'",
        f"DATASET_OLTP='{ds_oltp}'",
        f"DATASET_MART='{ds_mart}'",
        "",
        "echo '[1/5] Verifying target project & billing status...'",
        'gcloud projects describe "$PROJECT_ID" --format="json(projectId,name,lifecycleState)"',
        'gcloud billing projects describe "$PROJECT_ID" --format="json(billingAccountName,billingEnabled)"',
        "",
        "echo '[2/5] Enabling required Google Cloud APIs...'",
        "gcloud services enable \\",
    ]
    for api in apis:
        lines.append(f"  {api} \\")
    lines.append('  --project="$PROJECT_ID" --quiet')
    lines.extend(
        [
            "",
            "echo '[3/5] Creating 3 least-privilege Service Accounts (idempotent)...'",
            'gcloud iam service-accounts describe "' + bff_sa + '" --project="$PROJECT_ID" >/dev/null 2>&1 || \\',
            '  gcloud iam service-accounts create gns-bq-bff-reader \\',
            '    --display-name="goodNstay BigQuery BFF Reader" \\',
            '    --description="Read-only Gold Mart & RBAC serving account for dashboard/bigquery-bff" \\',
            '    --project="$PROJECT_ID" --quiet',
            "",
            'gcloud iam service-accounts describe "' + etl_sa + '" --project="$PROJECT_ID" >/dev/null 2>&1 || \\',
            '  gcloud iam service-accounts create gns-bq-etl-runner \\',
            '    --display-name="goodNstay BigQuery ETL Runner" \\',
            '    --description="Scheduled Query / Dataform account writing Silver & Gold marts" \\',
            '    --project="$PROJECT_ID" --quiet',
            "",
            'gcloud iam service-accounts describe "' + nb_sa + '" --project="$PROJECT_ID" >/dev/null 2>&1 || \\',
            '  gcloud iam service-accounts create gns-notebook-analyst \\',
            '    --display-name="goodNstay Analytics Notebooks Runner" \\',
            '    --description="JupyterLab / Papermill analytics & AI insights publishing account" \\',
            '    --project="$PROJECT_ID" --quiet',
            "",
            "echo '[4/5] Granting project-level jobUser / readSessionUser roles (NO project-wide dataViewer)...'",
            f'gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:{bff_sa}" --role="roles/bigquery.jobUser" --condition=None --quiet',
            f'gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:{etl_sa}" --role="roles/bigquery.jobUser" --condition=None --quiet',
            f'gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:{nb_sa}" --role="roles/bigquery.jobUser" --condition=None --quiet',
            f'gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:{nb_sa}" --role="roles/bigquery.readSessionUser" --condition=None --quiet',
            "",
            "echo '[5/5] Creating OLTP & Mart datasets (if absent) and applying strict dataset-level IAM...'",
            'bq --project_id="$PROJECT_ID" --location="$BQ_LOCATION" mk --dataset --force "${PROJECT_ID}:${DATASET_OLTP}"',
            'bq --project_id="$PROJECT_ID" --location="$BQ_LOCATION" mk --dataset --force "${PROJECT_ID}:${DATASET_MART}"',
            "",
            "# BFF Reader: read-only on Mart & OLTP (ZERO access to raw GA4 dataset!)",
            f'bq add-iam-policy-binding -d --member="serviceAccount:{bff_sa}" --role="roles/bigquery.dataViewer" "${{PROJECT_ID}}:${{DATASET_MART}}"',
            f'bq add-iam-policy-binding -d --member="serviceAccount:{bff_sa}" --role="roles/bigquery.dataViewer" "${{PROJECT_ID}}:${{DATASET_OLTP}}"',
            "",
            "# ETL Runner: read-only on OLTP (+ GA4 once GA4 BigQuery Link creates it), editor ONLY on Mart",
            f'bq add-iam-policy-binding -d --member="serviceAccount:{etl_sa}" --role="roles/bigquery.dataViewer" "${{PROJECT_ID}}:${{DATASET_OLTP}}"',
            f'bq add-iam-policy-binding -d --member="serviceAccount:{etl_sa}" --role="roles/bigquery.dataEditor" "${{PROJECT_ID}}:${{DATASET_MART}}"',
            'if bq --project_id="$PROJECT_ID" show --format=none "${PROJECT_ID}:${DATASET_GA4}" >/dev/null 2>&1; then',
            f'  bq add-iam-policy-binding -d --member="serviceAccount:{etl_sa}" --role="roles/bigquery.dataViewer" "${{PROJECT_ID}}:${{DATASET_GA4}}"',
            "else",
            '  echo "NOTE: Dataset ${PROJECT_ID}:${DATASET_GA4} does not exist yet (GA4 link takes up to 24h). Re-run the line below once created:"',
            f'  echo "  bq add-iam-policy-binding -d --member=\\"serviceAccount:{etl_sa}\\" --role=\\"roles/bigquery.dataViewer\\" \\"${{PROJECT_ID}}:${{DATASET_GA4}}\\""',
            "fi",
            "",
            "# Notebook Analyst: read/write ONLY on Mart (never mutates OLTP or raw GA4)",
            f'bq add-iam-policy-binding -d --member="serviceAccount:{nb_sa}" --role="roles/bigquery.dataEditor" "${{PROJECT_ID}}:${{DATASET_MART}}"',
        ]
    )

    if developer_email:
        lines.extend(
            [
                "",
                f"echo '[Optional] Enabling keyless Service Account Impersonation for developer {developer_email}...'",
                f'gcloud iam service-accounts add-iam-policy-binding "{bff_sa}" \\',
                f'  --member="user:{developer_email}" \\',
                '  --role="roles/iam.serviceAccountTokenCreator" \\',
                '  --project="$PROJECT_ID" --condition=None --quiet',
                f'gcloud iam service-accounts add-iam-policy-binding "{nb_sa}" \\',
                f'  --member="user:{developer_email}" \\',
                '  --role="roles/iam.serviceAccountTokenCreator" \\',
                '  --project="$PROJECT_ID" --condition=None --quiet',
                "",
                "echo 'Developer can now test locally WITHOUT static JSON keys:'",
                f"echo '  gcloud config set auth/impersonate_service_account {bff_sa}'",
            ]
        )

    lines.extend(["", "echo 'Provisioning plan completed successfully.'", ""])
    return "\n".join(lines)


def cmd_audit(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    tools = {
        name: shutil.which(name)
        for name in ("gcloud", "bq", "node", "npm", "python3")
    }

    active_account = None
    active_project = None
    if tools["gcloud"]:
        rc, out, _ = _run_cmd(["gcloud", "config", "get-value", "account"])
        if rc == 0 and out and out != "(unset)":
            active_account = out
        rc, out, _ = _run_cmd(["gcloud", "config", "get-value", "core/project"])
        if rc == 0 and out and out != "(unset)":
            active_project = out

    adc_meta = inspect_adc_metadata()
    env_leaks = scan_env_personal_leaks(repo_root)

    bff_env = repo_root / "dashboard" / "bigquery-bff" / ".env"
    nb_env = repo_root / "analytics-notebooks" / ".env"
    dash_env = repo_root / "dashboard" / "dashboard" / ".env.local"

    return {
        "command": "audit",
        "repoRoot": str(repo_root),
        "tools": tools,
        "gcloud": {
            "activeAccount": active_account,
            "activeProject": active_project,
            "pointsToPersonalPoc": active_project == "aevo-512307",
        },
        "adc": adc_meta,
        "envFiles": {
            "bigqueryBffEnvExists": bff_env.exists(),
            "analyticsNotebooksEnvExists": nb_env.exists(),
            "dashboardEnvLocalExists": dash_env.exists(),
        },
        "personalLeaksInActiveEnv": env_leaks,
        "personalLeakCount": len(env_leaks),
    }


def cmd_render_sql(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    sql_text = render_sql_template(
        repo_root=repo_root,
        template_kind=args.template,
        project_id=args.project_id,
        dataset_ga4=args.dataset_ga4,
        dataset_oltp=args.dataset_oltp,
        dataset_mart=args.dataset_mart,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    output_path: str | None = None
    if args.output:
        out_file = Path(args.output).expanduser().resolve()
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(sql_text, encoding="utf-8")
        output_path = str(out_file)
    return {
        "command": "render-sql",
        "template": args.template,
        "outputPath": output_path,
        "lineCount": len(sql_text.splitlines()),
        "sql": None if output_path else sql_text,
    }


def cmd_generate_iam_plan(args: argparse.Namespace, _repo_root: Path) -> dict[str, Any]:
    script_text = build_iam_provisioning_script(
        project_id=args.project_id,
        location=args.location,
        dataset_ga4=args.dataset_ga4,
        dataset_oltp=args.dataset_oltp,
        dataset_mart=args.dataset_mart,
        developer_email=args.developer_email,
        enable_secret_manager=not args.skip_secret_manager,
    )
    output_path: str | None = None
    if args.output:
        out_file = Path(args.output).expanduser().resolve()
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(script_text, encoding="utf-8")
        os.chmod(out_file, stat.S_IRWXU)
        output_path = str(out_file)
    return {
        "command": "generate-iam-plan",
        "approvalGateRequired": True,
        "outputPath": output_path,
        "script": None if output_path else script_text,
    }


def cmd_configure_env(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    pid = validate_project_id(args.project_id)
    loc = validate_location(args.location)
    ds_ga4 = validate_dataset(args.dataset_ga4, "dataset_ga4")
    ds_oltp = validate_dataset(args.dataset_oltp, "dataset_oltp")
    ds_mart = validate_dataset(args.dataset_mart, "dataset_mart")
    ref_end = validate_reference_end_date(args.reference_end_date)

    ga4_prop = (args.ga4_property_id or "").strip()
    if ga4_prop and not GA4_PROPERTY_RE.match(ga4_prop):
        raise ValueError(f"Invalid --ga4-property-id '{ga4_prop}'. Expected numeric GA4 Property ID.")
    ga4_meas = (args.ga4_measurement_id or "").strip()
    if ga4_meas and not GA4_MEASUREMENT_RE.match(ga4_meas):
        raise ValueError(f"Invalid --ga4-measurement-id '{ga4_meas}'. Expected format G-XXXXXXXXXX.")

    dry_run = not args.apply

    bff_env_path = repo_root / "dashboard" / "bigquery-bff" / ".env"
    existing_bff = parse_dotenv_file(bff_env_path)
    existing_secret = existing_bff.get("BFF_JWT_SECRET", "")
    jwt_secret = (
        existing_secret
        if len(existing_secret) >= 32 and "replace-with" not in existing_secret.lower()
        else secrets.token_hex(32)
    )

    bff_updates: dict[str, str] = {
        "NODE_ENV": args.node_env,
        "GCP_PROJECT_ID": pid,
        "BQ_LOCATION": loc,
        "BQ_DATASET_GA4": ds_ga4,
        "BQ_DATASET_OLTP": ds_oltp,
        "BQ_DATASET_MART": ds_mart,
        "BQ_REFERENCE_END_DATE": ref_end,
        "BFF_JWT_SECRET": jwt_secret,
        "BQ_ENABLE_DRY_RUN_PREFLIGHT": "true",
        "BQ_MAX_BYTES_BILLED": str(args.max_bytes_billed),
        "BQ_DAILY_BYTE_BUDGET": str(args.daily_byte_budget),
        "BFF_OFFLINE_SEED_FALLBACK": "false" if args.node_env == "production" else "true",
    }
    if ga4_prop:
        bff_updates["GA4_PROPERTY_ID"] = ga4_prop
    if ga4_meas:
        bff_updates["GA4_MEASUREMENT_ID"] = ga4_meas
    if args.cors_origins:
        bff_updates["CORS_ALLOWED_ORIGINS"] = args.cors_origins.strip()

    nb_env_path = repo_root / "analytics-notebooks" / ".env"
    nb_updates: dict[str, str] = {
        "GCP_PROJECT_ID": pid,
        "BQ_LOCATION": loc,
        "BQ_DATASET_MART": ds_mart,
        "BQ_MAX_BYTES_BILLED": str(args.max_bytes_billed),
        "DATA_SOURCE_MODE": "auto",
        "ALLOW_BQ_WRITEBACK": "false",
    }

    results = [
        upsert_dotenv_file(bff_env_path, bff_updates, dry_run=dry_run),
        upsert_dotenv_file(nb_env_path, nb_updates, dry_run=dry_run),
    ]

    if args.write_frontend_env:
        dash_env_path = repo_root / "dashboard" / "dashboard" / ".env.local"
        dash_updates: dict[str, str] = {
            "VITE_BIGQUERY_BFF_URL": args.bff_public_url.strip(),
            "VITE_ENABLE_VIEWPORT_DEMO_TOOLS": "false" if args.node_env == "production" else "true",
        }
        if ga4_meas:
            dash_updates["VITE_GA4_MEASUREMENT_ID"] = ga4_meas
        results.append(upsert_dotenv_file(dash_env_path, dash_updates, dry_run=dry_run))

    return {
        "command": "configure-env",
        "mode": "DRY_RUN" if dry_run else "APPLIED",
        "files": results,
    }


def cmd_bootstrap_warehouse(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    pid = validate_project_id(args.project_id)
    loc = validate_location(args.location)
    ds_ga4 = validate_dataset(args.dataset_ga4, "dataset_ga4")
    ds_oltp = validate_dataset(args.dataset_oltp, "dataset_oltp")
    ds_mart = validate_dataset(args.dataset_mart, "dataset_mart")
    dry_run = not args.apply

    start_date = args.start_date or ("2026-10-08" if args.mode == "demo" else None)
    end_date = args.end_date or ("2026-11-06" if args.mode == "demo" else None)

    rendered_sql = render_sql_template(
        repo_root=repo_root,
        template_kind="bootstrap",
        project_id=pid,
        dataset_ga4=ds_ga4,
        dataset_oltp=ds_oltp,
        dataset_mart=ds_mart,
        start_date=start_date,
        end_date=end_date,
    )

    planned_steps: list[dict[str, Any]] = []
    datasets_to_create = [ds_oltp, ds_mart] + ([ds_ga4] if args.mode == "demo" else [])
    for ds in dict.fromkeys(datasets_to_create):
        cmd = [
            "bq",
            f"--project_id={pid}",
            f"--location={loc}",
            "mk",
            "--dataset",
            "--force",
            f"{pid}:{ds}",
        ]
        planned_steps.append({"step": f"create_dataset:{ds}", "command": cmd})

    if args.mode == "demo":
        gen_script = repo_root / "dashboard" / "bigquery-bff" / "scripts" / "generate_bigquery_mock_data.py"
        dep_script = repo_root / "dashboard" / "bigquery-bff" / "scripts" / "deploy_bigquery_warehouse.py"
        planned_steps.append({"step": "generate_demo_jsonl", "command": [sys.executable, str(gen_script)]})
        planned_steps.append(
            {
                "step": "deploy_demo_tables",
                "command": [
                    sys.executable,
                    str(dep_script),
                    f"--project-id={pid}",
                    f"--location={loc}",
                    f"--dataset-ga4={ds_ga4}",
                    f"--dataset-oltp={ds_oltp}",
                    f"--dataset-mart={ds_mart}",
                ],
            }
        )

    bq_sql_cmd = [
        "bq",
        f"--project_id={pid}",
        f"--location={loc}",
        "query",
        "--use_legacy_sql=false",
    ]
    planned_steps.append({"step": "build_silver_and_gold_marts", "command": bq_sql_cmd, "sqlLines": len(rendered_sql.splitlines())})

    if dry_run:
        return {
            "command": "bootstrap-warehouse",
            "mode": args.mode,
            "status": "DRY_RUN",
            "plannedSteps": planned_steps,
        }

    executed: list[dict[str, Any]] = []
    for item in planned_steps:
        step_name = item["step"]
        cmd = item["command"]
        stdin_text = rendered_sql if step_name == "build_silver_and_gold_marts" else None
        rc, out, err = _run_cmd(cmd, timeout=300, stdin_text=stdin_text)
        if rc != 0 and not (step_name.startswith("create_dataset:") and "Already Exists" in (out + err)):
            raise RuntimeError(f"Step '{step_name}' failed (exit {rc}):\nSTDOUT: {out}\nSTDERR: {err}")
        executed.append({"step": step_name, "status": "OK"})

    return {
        "command": "bootstrap-warehouse",
        "mode": args.mode,
        "status": "APPLIED",
        "executedSteps": executed,
    }


def _http_json_request(
    url: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[int, dict[str, Any] | str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            return exc.code, raw
        finally:
            exc.close()


def cmd_verify(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    pid = validate_project_id(args.project_id)
    loc = validate_location(args.location)
    ds_ga4 = validate_dataset(args.dataset_ga4, "dataset_ga4")
    ds_oltp = validate_dataset(args.dataset_oltp, "dataset_oltp")
    ds_mart = validate_dataset(args.dataset_mart, "dataset_mart")

    checks: list[dict[str, Any]] = []

    def add_check(name: str, status: str, detail: str, extra: dict[str, Any] | None = None) -> None:
        entry: dict[str, Any] = {"check": name, "status": status, "detail": detail}
        if extra:
            entry["details"] = extra
        checks.append(entry)

    # 1. Active .env personal-account leakage check
    leaks = scan_env_personal_leaks(repo_root)
    if leaks:
        add_check("env_zero_personal_leaks", "FAIL", f"Found {len(leaks)} personal POC references in active .env files.", {"leaks": leaks})
    else:
        add_check("env_zero_personal_leaks", "PASS", "Zero personal POC markers found in active .env files.")

    # 2. .env chmod 600 check
    insecure_perms: list[str] = []
    for rel in ("dashboard/bigquery-bff/.env", "analytics-notebooks/.env"):
        p = repo_root / rel
        if p.exists():
            mode = stat.S_IMODE(p.stat().st_mode)
            if mode & 0o077:
                insecure_perms.append(f"{rel} (mode {oct(mode)})")
    if insecure_perms:
        add_check("env_file_permissions", "WARN", f"Restrict permissions with chmod 600: {', '.join(insecure_perms)}")
    else:
        add_check("env_file_permissions", "PASS", "Existing .env files have restricted owner-only permissions.")

    # 3. BigQuery dataset location & existence check
    if not args.skip_gcp:
        for label, ds in (("ga4", ds_ga4), ("oltp", ds_oltp), ("mart", ds_mart)):
            rc, out, err = _run_cmd(
                ["bq", f"--project_id={pid}", "show", "--format=json", f"{pid}:{ds}"],
                timeout=20,
            )
            if rc != 0:
                status = "WARN" if label == "ga4" else "FAIL"
                add_check(
                    f"bq_dataset_{label}",
                    status,
                    f"Dataset {pid}:{ds} not accessible ({err or out})."
                    + (" Note: GA4 BigQuery Export creates analytics_<id> within 24h." if label == "ga4" else ""),
                )
            else:
                meta = json.loads(out)
                actual_loc = str(meta.get("location", ""))
                if actual_loc.lower() != loc.lower():
                    add_check(
                        f"bq_dataset_{label}",
                        "FAIL",
                        f"Location mismatch on {pid}:{ds}: expected '{loc}', actual '{actual_loc}'.",
                    )
                else:
                    add_check(f"bq_dataset_{label}", "PASS", f"Dataset {pid}:{ds} verified in location '{actual_loc}'.")

        # 4. Partition filter + $0 Dry-Run cost check on Gold Mart
        mart_tbl = f"{pid}.{ds_mart}.mart_partner_branch_daily"
        rc, out, err = _run_cmd(
            ["bq", f"--project_id={pid}", "show", "--format=json", f"{pid}:{ds_mart}.mart_partner_branch_daily"],
            timeout=20,
        )
        if rc != 0:
            add_check("bq_gold_mart_table", "FAIL", f"Gold Mart {mart_tbl} missing or unreadable: {err or out}")
        else:
            tbl_meta = json.loads(out)
            req_pf = bool(tbl_meta.get("requirePartitionFilter", False))
            add_check(
                "bq_gold_mart_partition_filter",
                "PASS" if req_pf else "WARN",
                f"requirePartitionFilter={req_pf} on {mart_tbl}.",
            )
            dry_sql = (
                f"SELECT metric_date, branch_id, total_bids FROM `{mart_tbl}` "
                "WHERE metric_date BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY) AND CURRENT_DATE() LIMIT 5"
            )
            rc_dry, out_dry, err_dry = _run_cmd(
                [
                    "bq",
                    f"--project_id={pid}",
                    f"--location={loc}",
                    "query",
                    "--use_legacy_sql=false",
                    "--dry_run",
                    "--format=json",
                    dry_sql,
                ],
                timeout=20,
            )
            if rc_dry != 0:
                add_check("bq_dry_run_cost_guard", "FAIL", f"Dry-run failed: {err_dry or out_dry}")
            else:
                dry_meta = json.loads(out_dry)
                est_bytes = int(dry_meta.get("statistics", {}).get("totalBytesProcessed", 0))
                within_cap = est_bytes <= args.max_bytes_billed
                add_check(
                    "bq_dry_run_cost_guard",
                    "PASS" if within_cap else "FAIL",
                    f"$0 Dry-Run estimate: {est_bytes} bytes (cap: {args.max_bytes_billed} bytes).",
                    {"estimatedBytesProcessed": est_bytes, "maxBytesBilled": args.max_bytes_billed},
                )
    else:
        add_check("gcp_bq_live_checks", "SKIPPED", "Skipped via --skip-gcp.")

    # 5. Live BFF /api/v1/health verification
    if args.bff_url:
        health_url = args.bff_url.rstrip("/") + "/api/v1/health"
        try:
            status_code, payload = _http_json_request(health_url, timeout=8)
            if status_code == 200 and isinstance(payload, dict) and payload.get("ok") is True:
                proj_ok = payload.get("gcpProjectId") == pid
                loc_ok = str(payload.get("bqLocation", "")).lower() == loc.lower()
                dry_ok = bool(payload.get("costGuard", {}).get("enableDryRunPreflight"))
                all_ok = proj_ok and loc_ok and dry_ok
                add_check(
                    "bff_health_endpoint",
                    "PASS" if all_ok else "FAIL",
                    f"BFF /api/v1/health project={payload.get('gcpProjectId')} location={payload.get('bqLocation')} dryRun={dry_ok}.",
                    {"expectedProject": pid, "expectedLocation": loc},
                )
            else:
                add_check("bff_health_endpoint", "FAIL", f"Unexpected HTTP {status_code} from {health_url}.")
        except Exception as exc:
            add_check("bff_health_endpoint", "WARN", f"Could not reach {health_url}: {type(exc).__name__} ({exc}). Start BFF to verify live.")

    # 6. Optional GA4 Measurement Protocol debug validation (reads secret from ENV only)
    mp_secret = os.environ.get("GA4_MP_API_SECRET", "").strip()
    if args.ga4_measurement_id and mp_secret:
        if not GA4_MEASUREMENT_RE.match(args.ga4_measurement_id.strip()):
            add_check("ga4_mp_debug_validation", "FAIL", f"Invalid GA4 Measurement ID '{args.ga4_measurement_id}'.")
        else:
            qs = urllib.parse.urlencode(
                {"measurement_id": args.ga4_measurement_id.strip(), "api_secret": mp_secret}
            )
            debug_url = f"https://www.google-analytics.com/debug/mp/collect?{qs}"
            probe_body = {
                "client_id": "1234567890.1700000000",
                "validation_behavior": "ENFORCE_RECOMMENDATIONS",
                "events": [
                    {
                        "name": "offer_browse_click",
                        "params": {
                            "session_id": "1700000000",
                            "engagement_time_msec": 100,
                            "branch_id": "br_smoke_test",
                            "offer_id": "OFR-SMOKE-01",
                        },
                    }
                ],
            }
            try:
                st, mp_resp = _http_json_request(debug_url, method="POST", body=probe_body, timeout=10)
                msgs = mp_resp.get("validationMessages", []) if isinstance(mp_resp, dict) else ["non-json"]
                if st == 200 and not msgs:
                    add_check("ga4_mp_debug_validation", "PASS", "GA4 /debug/mp/collect returned 0 validationMessages.")
                else:
                    add_check("ga4_mp_debug_validation", "FAIL", f"GA4 MP debug returned HTTP {st}: {msgs}")
            except Exception as exc:
                add_check("ga4_mp_debug_validation", "FAIL", f"GA4 MP debug check failed: {type(exc).__name__}")
    elif args.ga4_measurement_id:
        add_check(
            "ga4_mp_debug_validation",
            "SKIPPED",
            "Set GA4_MP_API_SECRET in environment (not CLI args) to validate Measurement Protocol via /debug/mp/collect.",
        )

    fail_count = sum(1 for c in checks if c["status"] == "FAIL")
    warn_count = sum(1 for c in checks if c["status"] == "WARN")
    return {
        "command": "verify",
        "targetProject": pid,
        "targetLocation": loc,
        "overall": "PASS" if fail_count == 0 else "FAIL",
        "summary": {
            "pass": sum(1 for c in checks if c["status"] == "PASS"),
            "warn": warn_count,
            "fail": fail_count,
            "skipped": sum(1 for c in checks if c["status"] == "SKIPPED"),
        },
        "checks": checks,
    }


def build_parser() -> argparse.ArgumentParser:
    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument(
        "--repo-root",
        dest="sub_repo_root",
        default=None,
        help="Explicit repo root path (auto-detected by default).",
    )
    sub_common.add_argument(
        "--json",
        dest="sub_json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON output.",
    )

    parser = argparse.ArgumentParser(
        description="goodNstay GA4 & BigQuery Company Connection Automation CLI",
    )
    parser.add_argument(
        "--repo-root",
        dest="parent_repo_root",
        default=None,
        help="Explicit repo root path (auto-detected by default).",
    )
    parser.add_argument(
        "--json",
        dest="parent_json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON output.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # audit
    sub.add_parser(
        "audit",
        parents=[sub_common],
        help="Pre-flight read-only check of tools, gcloud auth, ADC & personal leaks.",
    )

    # render-sql
    p_sql = sub.add_parser("render-sql", parents=[sub_common], help="Render parameterized Silver/Gold SQL template.")
    p_sql.add_argument("--template", choices=("bootstrap", "incremental"), default="bootstrap")
    p_sql.add_argument("--project-id", required=True)
    p_sql.add_argument("--dataset-ga4", required=True)
    p_sql.add_argument("--dataset-oltp", default="gns_oltp_replica")
    p_sql.add_argument("--dataset-mart", default="gns_analytics_mart")
    p_sql.add_argument("--start-date", default=None, help="YYYY-MM-DD (bootstrap only; default today-29d)")
    p_sql.add_argument("--end-date", default=None, help="YYYY-MM-DD (bootstrap only; default today)")
    p_sql.add_argument("--output", default=None, help="Write rendered SQL to file path instead of stdout.")

    # generate-iam-plan
    p_iam = sub.add_parser("generate-iam-plan", parents=[sub_common], help="Generate reviewable least-privilege gcloud/bq IAM script.")
    p_iam.add_argument("--project-id", required=True)
    p_iam.add_argument("--location", default="asia-southeast1")
    p_iam.add_argument("--dataset-ga4", required=True)
    p_iam.add_argument("--dataset-oltp", default="gns_oltp_replica")
    p_iam.add_argument("--dataset-mart", default="gns_analytics_mart")
    p_iam.add_argument("--developer-email", default=None, help="Optional dev email for keyless SA Impersonation.")
    p_iam.add_argument("--skip-secret-manager", action="store_true")
    p_iam.add_argument("--output", default=None, help="Write executable bash script (chmod 700) to file.")

    # configure-env
    p_env = sub.add_parser("configure-env", parents=[sub_common], help="Preview/write chmod-600 .env files for BFF & Notebooks.")
    p_env.add_argument("--project-id", required=True)
    p_env.add_argument("--location", default="asia-southeast1")
    p_env.add_argument("--dataset-ga4", required=True)
    p_env.add_argument("--dataset-oltp", default="gns_oltp_replica")
    p_env.add_argument("--dataset-mart", default="gns_analytics_mart")
    p_env.add_argument("--reference-end-date", default="auto", help="'auto' (live) or 'YYYY-MM-DD' (demo).")
    p_env.add_argument("--ga4-property-id", default="")
    p_env.add_argument("--ga4-measurement-id", default="")
    p_env.add_argument("--node-env", choices=("development", "staging", "production"), default="development")
    p_env.add_argument("--cors-origins", default="")
    p_env.add_argument("--max-bytes-billed", type=int, default=26_214_400)
    p_env.add_argument("--daily-byte-budget", type=int, default=524_288_000)
    p_env.add_argument("--write-frontend-env", action="store_true")
    p_env.add_argument("--bff-public-url", default="http://127.0.0.1:4000")
    p_env.add_argument("--apply", action="store_true", help="Write changes to disk (default is dry-run).")

    # bootstrap-warehouse
    p_boot = sub.add_parser("bootstrap-warehouse", parents=[sub_common], help="Create datasets & build Silver/Gold SQL marts.")
    p_boot.add_argument("--mode", choices=("production", "demo"), default="production")
    p_boot.add_argument("--project-id", required=True)
    p_boot.add_argument("--location", default="asia-southeast1")
    p_boot.add_argument("--dataset-ga4", required=True)
    p_boot.add_argument("--dataset-oltp", default="gns_oltp_replica")
    p_boot.add_argument("--dataset-mart", default="gns_analytics_mart")
    p_boot.add_argument("--start-date", default=None)
    p_boot.add_argument("--end-date", default=None)
    p_boot.add_argument("--apply", action="store_true", help="Execute live bq commands (default is dry-run).")

    # verify
    p_ver = sub.add_parser("verify", parents=[sub_common], help="Run automated end-to-end verification suite.")
    p_ver.add_argument("--project-id", required=True)
    p_ver.add_argument("--location", default="asia-southeast1")
    p_ver.add_argument("--dataset-ga4", required=True)
    p_ver.add_argument("--dataset-oltp", default="gns_oltp_replica")
    p_ver.add_argument("--dataset-mart", default="gns_analytics_mart")
    p_ver.add_argument("--bff-url", default="http://127.0.0.1:4000")
    p_ver.add_argument("--ga4-measurement-id", default="")
    p_ver.add_argument("--max-bytes-billed", type=int, default=26_214_400)
    p_ver.add_argument("--skip-gcp", action="store_true", help="Skip live bq commands (offline/unit verification).")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.repo_root = args.sub_repo_root or args.parent_repo_root
    args.json = bool(args.sub_json or args.parent_json)
    repo_root = (
        Path(args.repo_root).expanduser().resolve()
        if args.repo_root
        else find_repo_root()
    )

    handlers = {
        "audit": cmd_audit,
        "render-sql": cmd_render_sql,
        "generate-iam-plan": cmd_generate_iam_plan,
        "configure-env": cmd_configure_env,
        "bootstrap-warehouse": cmd_bootstrap_warehouse,
        "verify": cmd_verify,
    }
    try:
        result = handlers[args.subcommand](args, repo_root)
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"ok": True, **result}, indent=2, ensure_ascii=False))
    else:
        if args.subcommand == "render-sql" and result.get("sql"):
            print(result["sql"])
        elif args.subcommand == "generate-iam-plan" and result.get("script"):
            print(result["script"])
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))

    if args.subcommand == "verify" and result.get("overall") != "PASS":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
