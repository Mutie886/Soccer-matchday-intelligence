import argparse
import os
import sys
import pandas as pd

from betika_scraper import BetikaPipeline
from odibets_scraper import OdiBetsPipeline
from odds_comparator import OddsComparatorPipeline
from history_intelligence import run_step4_brain_and_magazine


def main() -> None:
    parser = argparse.ArgumentParser(description="Suku Sports Engine — Multi-Bookmaker & Bayesian Form Pipeline")
    parser.add_argument("--days-ahead", type=int, default=7, help="Days ahead to scrape fixtures (default: 7)")
    parser.add_argument("--days-back", type=int, default=21, help="Historical lookback window in days (default: 21)")
    parser.add_argument("--target-odds", type=float, default=3.00, help="Target minimum odds for daily combo slips (default: 3.00)")
    parser.add_argument("--output-dir", type=str, default="reports", help="Output directory for generated PDF reports")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip Steps 1 & 2 and reuse existing SQLite databases")
    args = parser.parse_args()

    os.makedirs("data", exist_ok=True)
    os.makedirs(args.output_dir, exist_ok=True)

    if not args.skip_scrape:
        print("\n=== STEP 1: Betika Pre-Match Scraper ===")
        BetikaPipeline().run(days_ahead=args.days_ahead, fetch_all_markets=True)

        print("\n=== STEP 2: OdiBets Pre-Match Scraper ===")
        OdiBetsPipeline().run(days_ahead=args.days_ahead, fetch_all_markets=True)

    print("\n=== STEP 3: Cross-Bookmaker Odds Comparator ===")
    result = OddsComparatorPipeline().run()
    intel_df = result[-1] if isinstance(result, tuple) else result

    if intel_df is None or (isinstance(intel_df, pd.DataFrame) and intel_df.empty):
        print("[Pipeline] No matched market intelligence rows returned from Step 3. Exiting.")
        sys.exit(1)

    print("\n=== STEP 4: Bayesian Form Brain & Magazine Publisher ===")
    pred_df, daily_combos, audit_report, pdf_path = run_step4_brain_and_magazine(
        intel_df=intel_df,
        days_back=args.days_back,
        target_combo_odds=args.target_odds,
        output_dir=args.output_dir,
    )

    print("\n=== PIPELINE COMPLETE ===")
    print(f"Verdicts generated : {len(pred_df)}")
    print(f"Daily 3.00+ slips  : {len(daily_combos)}")
    print(f"Matchday Magazine  : {pdf_path}")


if __name__ == "__main__":
    main()
