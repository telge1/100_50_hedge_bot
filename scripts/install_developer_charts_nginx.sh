#!/usr/bin/env bash
# HLM-P2H2 — idempotent nginx activation for /developer-charts → 127.0.0.1:3001
set -euo pipefail

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "ERROR: run as root (sudo)." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SNIPPET_FILE="${HLM_NGINX_SNIPPET:-$ROOT/dashboard/nginx_developer_charts.location.conf}"
NGINX_SITE="${HLM_NGINX_SITE:-/etc/nginx/sites-available/dash.immotel.de}"
ENABLED_LINK="${HLM_NGINX_ENABLED:-/etc/nginx/sites-enabled/dash.immotel.de}"
STAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP="${NGINX_SITE}.bak.hlm_p2h2_${STAMP}"
TMP="$(mktemp)"
RESTORED=0

cleanup() {
  rm -f "$TMP"
}
trap cleanup EXIT

log() { echo "[hlm-p2h2] $*"; }

rollback() {
  if [[ -f "$BACKUP" ]]; then
    cp -a "$BACKUP" "$NGINX_SITE"
    RESTORED=1
    log "restored backup -> $NGINX_SITE"
  fi
}

verify_prereqs() {
  [[ -f "$SNIPPET_FILE" ]] || { log "missing snippet: $SNIPPET_FILE"; exit 1; }
  [[ -f "$NGINX_SITE" ]] || { log "missing nginx site: $NGINX_SITE"; exit 1; }
  if ! ss -tln 2>/dev/null | grep -q '127.0.0.1:3001'; then
    log "ERROR: nothing listening on 127.0.0.1:3001 — start HLM dev dashboard first"
    exit 1
  fi
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 3 http://127.0.0.1:3001/api/health || true)"
  [[ "$code" == "200" ]] || { log "ERROR: dev /api/health on 3001 returned $code"; exit 1; }
}

patch_config() {
  python3 - "$NGINX_SITE" "$SNIPPET_FILE" "$TMP" <<'PY'
import re, sys
from pathlib import Path

site = Path(sys.argv[1])
snippet = Path(sys.argv[2]).read_text(encoding="utf-8").strip("\n") + "\n"
out = Path(sys.argv[3])
text = site.read_text(encoding="utf-8")
marker = "location ^~ /developer-charts/"
count = text.count(marker)
if count >= 2:
    out.write_text(text, encoding="utf-8")
    print(f"already_installed={count}")
    sys.exit(0)
if count == 1:
    print("WARN: single developer-charts block — adding second for HTTPS server")
anchor = "    location /api/exchange-dashboard/"
if anchor not in text:
  raise SystemExit("anchor not found: location /api/exchange-dashboard/")
insert = snippet if snippet.endswith("\n") else snippet + "\n"
parts = text.split(anchor)
if len(parts) < 2:
    raise SystemExit("split failed")
new_text = parts[0]
for part in parts[1:]:
    new_text += insert + anchor + part
out.write_text(new_text, encoding="utf-8")
print(f"patched_blocks={len(parts)-1}")
PY
}

verify_routing() {
  local dev_code prod_code body
  dev_code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 \
    -H 'Host: dash.immotel.de' http://127.0.0.1/developer-charts/api/health || true)"
  prod_code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 \
    -H 'Host: dash.immotel.de' http://127.0.0.1/api/health || true)"
  [[ "$dev_code" == "200" ]] || { log "routing FAIL dev prefix health=$dev_code"; return 1; }
  [[ "$prod_code" == "200" ]] || { log "routing FAIL prod /api/health=$prod_code"; return 1; }
  body="$(curl -s --connect-timeout 5 -H 'Host: dash.immotel.de' \
    http://127.0.0.1/developer-charts/openapi.json | head -c 200 || true)"
  if [[ "$body" != *"hlm"* ]] && [[ "$body" != *"openapi"* ]]; then
    log "WARN: developer-charts openapi probe inconclusive"
  fi
  log "routing OK dev=$dev_code prod=$prod_code"
}

main() {
  log "backup -> $BACKUP"
  cp -a "$NGINX_SITE" "$BACKUP"
  verify_prereqs
  patch_config
  if ! cmp -s "$NGINX_SITE" "$TMP"; then
    cp -a "$TMP" "$NGINX_SITE"
    log "installed snippet into $NGINX_SITE"
  else
    log "no file change (already installed)"
  fi
  if ! nginx -t 2>&1; then
    log "nginx -t FAILED"
    rollback
    exit 1
  fi
  systemctl reload nginx
  log "nginx reloaded"
  verify_routing || {
    log "post-reload verification failed — rolling back"
    rollback
    nginx -t && systemctl reload nginx
    exit 1
  }
  log "SUCCESS"
  log "backup_kept=$BACKUP"
  log "url=https://dash.immotel.de/developer-charts/live-charts/research"
  if [[ "$RESTORED" -eq 1 ]]; then
    log "NOTE: configuration was rolled back due to failure"
    exit 1
  fi
}

main "$@"