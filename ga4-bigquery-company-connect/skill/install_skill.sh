#!/usr/bin/env bash
# Installs the ga4-bigquery-company-connect AI Agent skill into `.agents/skills/`
# at the repository root (works on macOS, Linux, and WSL after `git clone`).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TARGET_DIR="$REPO_ROOT/.agents/skills/ga4-bigquery-company-connect"

mkdir -p "$TARGET_DIR"
cp -R "$SCRIPT_DIR/SKILL.md" "$SCRIPT_DIR/references" "$SCRIPT_DIR/scripts" "$SCRIPT_DIR/tests" "$TARGET_DIR/"
python3 - "$TARGET_DIR/SKILL.md" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
txt = txt.replace(
    "](../docs/GA4_BigQuery_Company_Connection_Guide_",
    "](../../../ga4-bigquery-company-connect/docs/GA4_BigQuery_Company_Connection_Guide_",
)
p.write_text(txt, encoding="utf-8")
PY
chmod +x "$TARGET_DIR/scripts/company_gcp_migrate.py" "$TARGET_DIR/scripts/company_onboarding_wizard.sh"

echo "Installed skill -> $TARGET_DIR"
echo "Run self-test:"
echo "  python3 -W error -m unittest discover -s \"$TARGET_DIR/tests\" -v"
