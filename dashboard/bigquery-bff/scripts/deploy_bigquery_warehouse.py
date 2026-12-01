#!/usr/bin/env python3
"""
Generic BigQuery warehouse deployer for goodNstay Optibide Partner Hub.

Loads generated GA4 daily/intraday shards and OLTP/RBAC JSONL tables into ANY target
Google Cloud Project and BigQuery location using parallel `bq load` jobs.

Usage examples:
  # Dry-run preview against a company GCP project
  python3 dashboard/bigquery-bff/scripts/deploy_bigquery_warehouse.py \
    --project-id gns-analytics-stag \
    --location asia-southeast1 \
    --dataset-ga4 gns_sim_ga4 \
    --dataset-oltp gns_oltp_replica \
    --dataset-mart gns_analytics_mart \
    --create-datasets \
    --dry-run

  # Live load (reads defaults from env vars if flags omitted)
  GCP_PROJECT_ID=gns-analytics-stag BQ_LOCATION=asia-southeast1 \
    python3 dashboard/bigquery-bff/scripts/deploy_bigquery_warehouse.py --create-datasets
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BFF_ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE_DIR = BFF_ROOT / ".generated_warehouse"
SCHEMAS_DIR = BFF_ROOT / "schemas"

PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
DATASET_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,1023}$")


def validate_project_id(project_id: str) -> str:
    cleaned = project_id.strip()
    if not PROJECT_ID_RE.match(cleaned):
        raise ValueError(
            f"Invalid GCP project ID '{cleaned}'. Expected 6-30 lowercase letters, digits, or hyphens."
        )
    return cleaned


def validate_dataset(dataset: str, flag_name: str) -> str:
    cleaned = dataset.strip()
    if not DATASET_RE.match(cleaned):
        raise ValueError(
            f"Invalid BigQuery dataset name for {flag_name}: '{cleaned}'. Must match {DATASET_RE.pattern}."
        )
    return cleaned


def ensure_dataset(project_id: str, location: str, dataset: str, dry_run: bool) -> None:
    cmd = [
        "bq",
        f"--project_id={project_id}",
        f"--location={location}",
        "mk",
        "--dataset",
        "--force",
        f"--description=goodNstay Partner Hub BigQuery dataset ({dataset})",
        f"{project_id}:{dataset}",
    ]
    if dry_run:
        print(f"[DRY-RUN] {' '.join(cmd)}")
        return
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 and "Already Exists" not in (proc.stdout + proc.stderr):
        raise RuntimeError(
            f"Failed creating dataset {project_id}:{dataset}:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )


def run_bq_load(
    project_id: str,
    location: str,
    target_table: str,
    source_jsonl: Path,
    schema_json: Path,
    extra_flags: list[str] | None = None,
    dry_run: bool = False,
) -> str:
    cmd = [
        "bq",
        f"--project_id={project_id}",
        f"--location={location}",
        "load",
        "--replace",
        "--source_format=NEWLINE_DELIMITED_JSON",
    ]
    if extra_flags:
        cmd.extend(extra_flags)
    cmd.extend([target_table, str(source_jsonl), str(schema_json)])

    if dry_run:
        print(f"[DRY-RUN] {' '.join(cmd)}")
        return target_table

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed loading {target_table}:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    return target_table


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deploy goodNstay GA4 & OLTP sandbox warehouse shards to any company GCP BigQuery project."
    )
    parser.add_argument(
        "--project-id",
        default=os.environ.get("GCP_PROJECT_ID", ""),
        help="Target GCP Project ID (or set GCP_PROJECT_ID env var).",
    )
    parser.add_argument(
        "--location",
        default=os.environ.get("BQ_LOCATION", "asia-southeast1"),
        help="Target BigQuery location (e.g., asia-southeast1, asia-northeast3, US). Default: BQ_LOCATION or asia-southeast1.",
    )
    parser.add_argument(
        "--dataset-ga4",
        default=os.environ.get("BQ_DATASET_GA4", "gns_sim_ga4"),
        help="Target GA4 raw dataset name (default: BQ_DATASET_GA4 or gns_sim_ga4).",
    )
    parser.add_argument(
        "--dataset-oltp",
        default=os.environ.get("BQ_DATASET_OLTP", "gns_sim_oltp"),
        help="Target OLTP/RBAC dataset name (default: BQ_DATASET_OLTP or gns_sim_oltp).",
    )
    parser.add_argument(
        "--dataset-mart",
        default=os.environ.get("BQ_DATASET_MART", "gns_analytics_mart"),
        help="Target Silver/Gold Mart dataset name to create when --create-datasets is set.",
    )
    parser.add_argument(
        "--create-datasets",
        action="store_true",
        help="Idempotently create target GA4, OLTP, and Mart datasets in the target location before loading.",
    )
    parser.add_argument(
        "--skip-ga4",
        action="store_true",
        help="Skip uploading mock GA4 shards (use when real GA4 BigQuery Export already populates analytics_<property_id>).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print exact bq commands without mutating Google Cloud.",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=8,
        help="Parallel bq load worker threads (default: 8).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if not args.project_id:
        raise ValueError(
            "Target project ID is required. Pass --project-id <COMPANY_GCP_PROJECT_ID> or set GCP_PROJECT_ID."
        )

    project_id = validate_project_id(args.project_id)
    location = args.location.strip()
    dataset_ga4 = validate_dataset(args.dataset_ga4, "--dataset-ga4")
    dataset_oltp = validate_dataset(args.dataset_oltp, "--dataset-oltp")
    dataset_mart = validate_dataset(args.dataset_mart, "--dataset-mart")

    if not WAREHOUSE_DIR.exists():
        raise FileNotFoundError(
            f"Generated warehouse directory not found: {WAREHOUSE_DIR}. "
            "Run `python3 dashboard/bigquery-bff/scripts/generate_bigquery_mock_data.py` first."
        )

    if args.create_datasets:
        target_datasets = [dataset_oltp, dataset_mart]
        if not args.skip_ga4:
            target_datasets.insert(0, dataset_ga4)
        for ds in dict.fromkeys(target_datasets):
            ensure_dataset(project_id, location, ds, dry_run=args.dry_run)

    jobs: list[tuple[str, Path, Path, list[str]]] = [
        (
            f"{dataset_oltp}.partner_user_branch_access",
            WAREHOUSE_DIR / "oltp" / "partner_user_branch_access.jsonl",
            SCHEMAS_DIR / "oltp_partner_user_branch_access.json",
            ["--clustering_fields=partner_id,role_key"],
        ),
        (
            f"{dataset_oltp}.partner_branches",
            WAREHOUSE_DIR / "oltp" / "partner_branches.jsonl",
            SCHEMAS_DIR / "oltp_partner_branches.json",
            ["--clustering_fields=partner_id,branch_id"],
        ),
        (
            f"{dataset_oltp}.bid_offers_and_orders",
            WAREHOUSE_DIR / "oltp" / "bid_offers_and_orders.jsonl",
            SCHEMAS_DIR / "oltp_bid_offers_and_orders.json",
            [
                "--time_partitioning_field=session_date",
                "--time_partitioning_type=DAY",
                "--clustering_fields=partner_id,branch_id,status",
            ],
        ),
        (
            f"{dataset_oltp}.payout_batches",
            WAREHOUSE_DIR / "oltp" / "payout_batches.jsonl",
            SCHEMAS_DIR / "oltp_payout_batches.json",
            ["--clustering_fields=partner_id,branch_id"],
        ),
    ]

    if not args.skip_ga4:
        ga4_schema = SCHEMAS_DIR / "ga4_events_schema.json"
        for shard_file in sorted((WAREHOUSE_DIR / "ga4").glob("events_*.jsonl")):
            table_name = shard_file.stem
            jobs.append((f"{dataset_ga4}.{table_name}", shard_file, ga4_schema, []))

        intraday_file = WAREHOUSE_DIR / "ga4_intraday" / "events_intraday_20261106.jsonl"
        if intraday_file.exists():
            jobs.append((f"{dataset_ga4}.events_intraday_20261106", intraday_file, ga4_schema, []))

    mode_label = "DRY-RUN previewing" if args.dry_run else "Uploading"
    print(f"{mode_label} {len(jobs)} BigQuery tables -> {project_id} ({location})...")
    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, args.max_workers)) as pool:
        futures = {
            pool.submit(
                run_bq_load,
                project_id,
                location,
                table,
                src,
                schema,
                flags,
                args.dry_run,
            ): table
            for table, src, schema, flags in jobs
        }
        for fut in as_completed(futures):
            tbl = fut.result()
            completed += 1
            if not args.dry_run and (completed % 5 == 0 or completed == len(jobs)):
                print(f"  [{completed}/{len(jobs)}] Loaded {tbl}")

    print(
        f"Done ({completed}/{len(jobs)} tables {'previewed' if args.dry_run else 'uploaded'} for {project_id} / {location})."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
