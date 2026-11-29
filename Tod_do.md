19.08.2026 18:55 UTC
bis
24.08.2026 16:38 UTC

oi daten fur alle 

Start: 2026-08-20T12:33:00Z
Ende:  2026-08-24T06:35:00Z
Dauer: 90 Stunden 2 Minuten
Coins: 51
Minuten: 5.402 von 5.402

Nachweise:

Candles/OI/L2: keine fehlende gemeinsame Minute
L2-Sekundencoverage: exakt 100 % bei allen Coins
Keine ungültigen L2-Zeilen
Public Trades: 51/51 Coins
Liquidationsereignisse: 51/51 Coins
Keine globale Datenlücke innerhalb des Fensters


sudo systemctl restart dashboard.service

####################################################################################################

cd /home/telgenbuescher/projects/orderbook_analyse

# Plan anzeigen (nichts schreiben)
PYTHONPATH=src .venv/bin/python scripts/add_symbol.py NEWUSDT --days 180


# + OB1000 live + Collector-Restarts
PYTHONPATH=src .venv/bin/python scripts/add_symbol.py NEWUSDT --days 180 --apply --with-ob1000 --restart-live




cd /home/telgenbuescher/projects/orderbook_analyse
PYTHONPATH=src .venv/bin/python scripts/add_symbol.py NVDAUSDT \
  --days 30 --apply --with-ob1000 --restart-live