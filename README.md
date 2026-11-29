Der wichtigste nächste Test ist die Zone 0,621–0,624. Dort können wir sehen, ob die vielen aggressiven Verkäufer tatsächlich absorbiert werden oder ob die Bid-Liquidität bei Annäherung verschwindet.


Wall-basierter Long
Long erst bei Preisbestätigung + positivem Trade-Delta + steigendem OI.
Beispiel APT: Signal ca. 0,6226, starke Bid-Wall bei 0,616.
Wall-basierter SL sinnvoll bei ca. 0,6155.
Vor Entry immer prüfen: Abstand zur nächsten Ask-Wall und CRV.
Eine Wall allein ist kein Entry-Signal.



cd /home/telgenbuescher/projects/orderbook_analyse
PYTHONPATH=src .venv/bin/python scripts/add_symbol.py NVDAUSDT \
  --days 30 --apply --with-ob1000 --restart-live \
  --skip-candles --skip-oi