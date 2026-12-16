# Suku Sports Engine

Automated multi-bookmaker odds discrepancy engine, Dixon-Coles Bayesian form model, self-auditing tracker, and PDF Matchday Magazine publisher.
https://mutie886.github.io/Soccer-matchday-intelligence/

## Architecture
1. **`betika_scraper/`** — Pre-match soccer ingestion & Betradar market standardization (`data/betika_odds.db`)
2. **`odibets_scraper/`** — Pre-match soccer ingestion & line movement capture (`data/odibets_odds.db`)
3. **`odds_comparator/`** — Cross-bookie fixture pairing, vig removal, consensus probabilities, and steam/trap detection (`data/unified_odds.db`)
4. **`history_intelligence/`** — Historical results sync, time-decayed Dixon-Coles Poisson xG projection, value verdict filtering, combo slip builder, and self-auditor
5. **`magazine_publisher/`** — Automated ReportLab Matchday Magazine PDF generation (`reports/`)

## Quickstart
```bash
pip install -r requirements.txt
python run_pipeline.py
