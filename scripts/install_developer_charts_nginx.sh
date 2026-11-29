#!/usr/bin/env bash
# HLM-P2H2/P2H3 — idempotent /developer-charts → 127.0.0.1:3001 (Apache :8080 + nginx :80/:443)
set -euo pipefail

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "ERROR: run as root (sudo)." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NGINX_SNIPPET="${HLM_NGINX_SNIPPET:-$ROOT/dashboard/nginx_developer_charts.location.conf}"
APACHE_SNIPPET="${HLM_APACHE_SNIPPET:-$ROOT/dashboard/apache_developer_charts.inc.conf}"
NGINX_SITE="${HLM_NGINX_SITE:-/etc/nginx/sites-available/dash.immotel.de}"
APACHE_SITE="${HLM_APACHE_SITE:-/etc/apache2/sites-available/dash.immotel.de.conf}"
DASH_PORT="${HLM_DASH_PUBLIC_PORT:-8080}"
STAMP="$(date +%Y%m%d_%H%M%S)"
TMP_NGINX="$(mktemp)"
TMP_APACHE="$(mktemp)"
NGINX_BACKUP=""
APACHE_BACKUP=""
NGINX_CHANGED=0
APACHE_CHANGED=0

cleanup() {
  rm -f "$TMP_NGINX" "$TMP_APACHE"
}
trap cleanup EXIT

log() { echo "[hlm-p2h3] $*"; }

verify_prereqs() {
  [[ -f "$APACHE_SNIPPET" ]] || { log "missing Apache snippet: $APACHE_SNIPPET"; exit 1; }
  [[ -f "$NGINX_SNIPPET" ]] || { log "missing nginx snippet: $NGINX_SNIPPET"; exit 1; }
  if ! ss -tln 2>/dev/null | grep -q '127.0.0.1:3001'; then
    log "ERROR: nothing listening on 127.0.0.1:3001 — start HLM dev dashboard first"
    exit 1
  fi
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 3 http://127.0.0.1:3001/api/health || true)"
  [[ "$code" == "200" ]] || { log "ERROR: dev /api/health on 3001 returned $code"; exit 1; }
  if ! ss -tln 2>/dev/null | grep -qE ':8080\b'; then
    log "WARN: nothing listening on :8080 — Apache public port may be down"
  fi
}

patch_nginx() {
  [[ -f "$NGINX_SITE" ]] || { log "skip nginx (no $NGINX_SITE)"; return 0; }
  python3 - "$NGINX_SITE" "$NGINX_SNIPPET" "$TMP_NGINX" <<'PY'
import sys
from pathlib import Path

site = Path(sys.argv[1])
snippet = Path(sys.argv[2]).read_text(encoding="utf-8").strip("\n") + "\n"
out = Path(sys.argv[3])
text = site.read_text(encoding="utf-8")
marker = "location ^~ /developer-charts/"
count = text.count(marker)
if count >= 2:
    out.write_text(text, encoding="utf-8")
    print(f"nginx_already_installed={count}")
    sys.exit(0)
if count == 1:
    print("nginx_warn: single developer-charts block — adding second for HTTPS server")
anchor = "    location /api/exchange-dashboard/"
if anchor not in text:
    raise SystemExit("nginx anchor not found: location /api/exchange-dashboard/")
insert = snippet if snippet.endswith("\n") else snippet + "\n"
parts = text.split(anchor)
if len(parts) < 2:
    raise SystemExit("nginx split failed")
new_text = parts[0]
for part in parts[1:]:
    new_text += insert + anchor + part
out.write_text(new_text, encoding="utf-8")
print(f"nginx_patched_blocks={len(parts)-1}")
PY
}

patch_apache() {
  [[ -f "$APACHE_SITE" ]] || { log "ERROR: missing Apache vhost $APACHE_SITE (required for :8080)"; exit 1; }
  python3 - "$APACHE_SITE" "$APACHE_SNIPPET" "$TMP_APACHE" <<'PY'
import re, sys
from pathlib import Path

site = Path(sys.argv[1])
snippet = Path(sys.argv[2]).read_text(encoding="utf-8").strip("\n") + "\n"
out = Path(sys.argv[3])
text = site.read_text(encoding="utf-8")
begin = "    # HLM_DEVELOPER_CHARTS_BEGIN"
end = "    # HLM_DEVELOPER_CHARTS_END"
block_re = re.compile(
    r"    # HLM_DEVELOPER_CHARTS_BEGIN.*?    # HLM_DEVELOPER_CHARTS_END\n",
    re.DOTALL,
)
if block_re.search(text):
    text = block_re.sub(snippet, text, count=1)
    print("apache_replaced_block=1")
else:
    anchor = "    ProxyPass / http://127.0.0.1:3000/"
    if anchor not in text:
        raise SystemExit("apache anchor not found: ProxyPass / -> 3000")
    text = text.replace(anchor, snippet + anchor, 1)
    print("apache_inserted_block=1")

ws_dev = (
    "    RewriteCond %{HTTP:Upgrade} websocket [NC]\n"
    "    RewriteCond %{HTTP:Connection} upgrade [NC]\n"
    "    RewriteCond %{REQUEST_URI} ^/developer-charts/ [NC]\n"
    '    RewriteRule ^/developer-charts/?(.*) "ws://127.0.0.1:3001/$1" [P,L]\n'
)
if "127.0.0.1:3001/$1" not in text:
    old = (
        "    RewriteCond %{HTTP:Upgrade} websocket [NC]\n"
        "    RewriteCond %{HTTP:Connection} upgrade [NC]\n"
        '    RewriteRule ^/?(.*) "ws://127.0.0.1:3000/$1" [P,L]\n'
    )
    if old not in text:
        raise SystemExit("apache websocket rewrite anchor not found")
    text = text.replace(old, ws_dev + old, 1)
    print("apache_ws_split=1")
else:
    print("apache_ws_split=already")

out.write_text(text, encoding="utf-8")
PY
}

rollback_apache() {
  if [[ -n "$APACHE_BACKUP" && -f "$APACHE_BACKUP" ]]; then
    cp -a "$APACHE_BACKUP" "$APACHE_SITE"
    log "restored Apache backup -> $APACHE_SITE"
    apache2ctl configtest && systemctl reload apache2
  fi
}

rollback_nginx() {
  if [[ -n "$NGINX_BACKUP" && -f "$NGINX_BACKUP" ]]; then
    cp -a "$NGINX_BACKUP" "$NGINX_SITE"
    log "restored nginx backup -> $NGINX_SITE"
    nginx -t && systemctl reload nginx
  fi
}

verify_routing() {
  local dev_code prod_code fail=0
  dev_code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 \
    -H 'Host: dash.immotel.de' "http://127.0.0.1:${DASH_PORT}/developer-charts/api/health" || true)"
  prod_code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 \
    -H 'Host: dash.immotel.de' "http://127.0.0.1:${DASH_PORT}/api/health" || true)"
  [[ "$dev_code" == "200" ]] || { log "routing FAIL :${DASH_PORT} dev health=$dev_code (expected 200 via 3001)"; fail=1; }
  [[ "$prod_code" == "200" ]] || { log "routing FAIL :${DASH_PORT} prod health=$prod_code"; fail=1; }
  local nf
  nf="$(curl -s -H 'Host: dash.immotel.de' "http://127.0.0.1:${DASH_PORT}/developer-charts/does-not-exist-hlm" || true)"
  if [[ "$nf" == *'"detail":"Not Found"'* ]] && [[ "$dev_code" != "200" ]]; then
    log "hint: JSON Not Found on dev prefix usually means traffic still hits prod :3000"
  fi
  local page_code
  page_code="$(curl -s -o /dev/null -w '%{http_code}' --connect-timeout 5 \
    -H 'Host: dash.immotel.de' "http://127.0.0.1:${DASH_PORT}/developer-charts/live-charts/research" || true)"
  [[ "$page_code" == "401" || "$page_code" == "200" || "$page_code" == "302" || "$page_code" == "307" ]] \
    || { log "routing WARN research page HTTP $page_code (expected 401 without cookie or redirect to login)"; }
  log "routing :${DASH_PORT} dev_health=$dev_code prod_health=$prod_code research=$page_code"
  return "$fail"
}

main() {
  verify_prereqs

  APACHE_BACKUP="${APACHE_SITE}.bak.hlm_p2h3_${STAMP}"
  log "Apache backup -> $APACHE_BACKUP"
  cp -a "$APACHE_SITE" "$APACHE_BACKUP"
  patch_apache
  if ! cmp -s "$APACHE_SITE" "$TMP_APACHE"; then
    cp -a "$TMP_APACHE" "$APACHE_SITE"
    APACHE_CHANGED=1
    log "installed Developer Charts block into $APACHE_SITE"
  else
    log "Apache unchanged (already installed)"
  fi
  if ! apache2ctl configtest 2>&1; then
    log "apache2ctl configtest FAILED — rolling back Apache"
    rollback_apache
    exit 1
  fi
  if [[ "$APACHE_CHANGED" -eq 1 ]]; then
    systemctl reload apache2
    log "Apache reloaded"
  fi

  if [[ -f "$NGINX_SITE" ]]; then
    NGINX_BACKUP="${NGINX_SITE}.bak.hlm_p2h3_${STAMP}"
    log "nginx backup -> $NGINX_BACKUP"
    cp -a "$NGINX_SITE" "$NGINX_BACKUP"
    patch_nginx
    if ! cmp -s "$NGINX_SITE" "$TMP_NGINX"; then
      cp -a "$TMP_NGINX" "$NGINX_SITE"
      NGINX_CHANGED=1
      log "installed snippet into $NGINX_SITE"
    else
      log "nginx unchanged (already installed)"
    fi
    if [[ "$NGINX_CHANGED" -eq 1 ]]; then
      if ! nginx -t 2>&1; then
        log "nginx -t FAILED — rolling back nginx only"
        rollback_nginx
      else
        systemctl reload nginx
        log "nginx reloaded"
      fi
    fi
  fi

  if ! verify_routing; then
    log "post-reload verification failed — rolling back Apache"
    rollback_apache
    rollback_nginx
    exit 1
  fi

  log "SUCCESS"
  log "public_url=http://dash.immotel.de:${DASH_PORT}/developer-charts/live-charts/research"
  [[ -n "$APACHE_BACKUP" ]] && log "apache_backup_kept=$APACHE_BACKUP"
  [[ -n "$NGINX_BACKUP" ]] && log "nginx_backup_kept=$NGINX_BACKUP"
}

main "$@"