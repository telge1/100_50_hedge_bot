# HLM-P2H — Developer Charts nginx deploy

## Backup

```bash
sudo cp /etc/nginx/sites-available/dash.immotel.de \
  /etc/nginx/sites-available/dash.immotel.de.bak.hlm_p2h_$(date +%Y%m%d_%H%M%S)
```

## Insert snippet

Insert the contents of `dashboard/nginx_developer_charts.location.conf` **before each**
`location /api/exchange-dashboard/` block (HTTP and HTTPS server).

## Validate and reload

```bash
sudo nginx -t && sudo systemctl reload nginx
```

## Rollback

```bash
sudo cp /etc/nginx/sites-available/dash.immotel.de.bak.hlm_p2h_<stamp> \
  /etc/nginx/sites-available/dash.immotel.de
sudo nginx -t && sudo systemctl reload nginx
```

## Verify

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  https://dash.immotel.de/developer-charts/api/health
# expect 200 (or 401 on protected paths)
```

Dev backend must listen on **127.0.0.1:3001** only (`HLM_DEV_BIND_HOST=127.0.0.1`).