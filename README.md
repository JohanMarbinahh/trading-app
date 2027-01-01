# trading-app

A scanner for swing setups, a page that shows them, and a chart trainer that learns from yes and no.
Setups are something to watch, not buy signals. In tests on past prices the rules lost money on the newest months. This is not investment advice.

| Part | What it does |
|---|---|
| `scanner/massive_prices.py`, `scanner/eodhd_prices.py`, `scanner/hours.py` | fetch American and Swedish prices |
| `scanner/rules.py`, `scanner/scan_daily.py` | the patterns: pullback after a volume spike, tight and dry (VCP), volume spike |
| `scanner/build_page.py`, `page/` | the setups page |
| `scanner/trainer.py`, `trainer/` | the chart trainer |
| `scanner/daily.py` | the daily update |
| `scanner/online.py` | keeps the private online trainer and the computer in step |
| `scanner/test_*.py` | tests on past prices. Every look at the newer months is written in `scanner/results/*_log.txt` |

## Start

    python3 scanner/app.py

Then open http://localhost:8765 and http://localhost:8765/trainer/. The pages are empty until you have fetched prices with your own keys.

## Not stored here

Prices, charts and answers. The price sources allow personal use only, so keep any page built with real prices private.
The keys to Massive and EODHD are in the macOS Keychain and are never written to a file.
