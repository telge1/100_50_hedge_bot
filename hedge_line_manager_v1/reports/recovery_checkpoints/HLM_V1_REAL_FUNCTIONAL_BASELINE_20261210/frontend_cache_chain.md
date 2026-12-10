# Frontend cache chain @ `0bc51292`

| Layer | Path / token |
|-------|----------------|
| Host shell | `dashboard/templates/research_charts.html` → `research_charts.js?v=hlm-reset-setup-lifecycle-delivery-20261210` |
| Host `ASSET_V` | `research-chart-price-scale-protection-reset-setup-20261210` (`research_charts.js` iframe `pane.html?v=`) |
| TRP pane | `dashboard/static/research_trp/pane.html` → `chart.js?v=chart-price-scale-order-drag-protection-20261210` |
| Focused test guard | `test_chart_price_scale_order_drag_protection_v1.py` asserts host + pane tokens |

Do not change cache tokens during baseline-protected work unless operator explicitly requests a delivery deploy.