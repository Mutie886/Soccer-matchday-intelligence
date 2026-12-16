import sqlite3
from typing import Tuple
import pandas as pd

from .config import ComparatorConfig
from .matcher import FixtureMatcher
from .analyzer import MarketIntelligenceAnalyzer
from .storage import UnifiedOddsStorage


class OddsComparatorPipeline:
    """
    Step 3 Orchestrator (The Heart):
    Loads Betika & OdiBets SQLite databases, pairs identical matches,
    runs automated trap/value/vig reasoning, and saves unified intelligence.
    """

    def __init__(self, config: ComparatorConfig = None):
        self.config = config or ComparatorConfig()
        self.matcher = FixtureMatcher(self.config)
        self.analyzer = MarketIntelligenceAnalyzer(self.config)
        self.storage = UnifiedOddsStorage(self.config.UNIFIED_DB_PATH)

    def _load_source_db(self, db_path: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
        with sqlite3.connect(db_path) as conn:
            fixtures = pd.read_sql_query("SELECT * FROM fixtures", conn)
            odds = pd.read_sql_query("SELECT * FROM market_odds", conn)
        return fixtures, odds

    def run(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        print("[1/3] Loading Betika and OdiBets databases...")
        b_fixtures, b_odds = self._load_source_db(self.config.BETIKA_DB_PATH)
        o_fixtures, o_odds = self._load_source_db(self.config.ODIBETS_DB_PATH)
        print(f"      Betika: {len(b_fixtures)} fixtures | OdiBets: {len(o_fixtures)} fixtures")

        print("[2/3] Pairing identical matches across both sportsbooks...")
        paired_df = self.matcher.match_fixtures(b_fixtures, o_fixtures)
        print(f"[✓] Successfully paired {len(paired_df)} identical soccer fixtures across both sites.")

        if paired_df.empty:
            return pd.DataFrame(), pd.DataFrame()

        print("[3/3] Running Automated Market Intelligence (Vig, Traps, Steam Moves & Value Edges)...")
        intel_df = self.analyzer.analyze_shared_markets(paired_df, b_odds, o_odds)
        self.storage.save_all(paired_df, intel_df)

        print(f"[✓] Generated {len(intel_df):,} analyzed market comparisons saved to '{self.config.UNIFIED_DB_PATH}'.")
        return paired_df, intel_df
