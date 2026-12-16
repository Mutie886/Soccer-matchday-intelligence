import sqlite3
import pandas as pd


class UnifiedOddsStorage:
    """Stores paired cross-bookmaker fixtures, market comparisons, and automated reasoning comments."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS paired_fixtures (
                    unified_match_id TEXT PRIMARY KEY,
                    start_time TEXT,
                    category TEXT,
                    competition TEXT,
                    home_team TEXT,
                    away_team TEXT,
                    betika_home_raw TEXT,
                    betika_away_raw TEXT,
                    betika_match_id TEXT,
                    odibets_match_id TEXT,
                    match_confidence REAL
                );

                CREATE TABLE IF NOT EXISTS market_intelligence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    unified_match_id TEXT,
                    start_time TEXT,
                    category TEXT,
                    competition TEXT,
                    match TEXT,
                    home_team TEXT,
                    away_team TEXT,
                    standard_market TEXT,
                    standard_outcome TEXT,
                    betika_odd REAL,
                    odibets_odd REAL,
                    odibets_prev_odd REAL,
                    best_odd REAL,
                    best_bookmaker TEXT,
                    odds_gap_pct REAL,
                    fair_prob_pct REAL,
                    book_edge_pct REAL,
                    betika_vig_pct REAL,
                    odibets_vig_pct REAL,
                    signal_flags TEXT,
                    fact_comment TEXT,
                    UNIQUE(unified_match_id, standard_market, standard_outcome)
                );

                CREATE INDEX IF NOT EXISTS idx_mi_start ON market_intelligence(start_time);
                CREATE INDEX IF NOT EXISTS idx_mi_flags ON market_intelligence(signal_flags);
            """)

    def save_all(self, paired_df: pd.DataFrame, intel_df: pd.DataFrame) -> None:
        with self._connect() as conn:
            if not paired_df.empty:
                paired_df.to_sql("paired_fixtures", conn, if_exists="replace", index=False)
            if not intel_df.empty:
                intel_df.to_sql("market_intelligence", conn, if_exists="replace", index=False)

    def load_intelligence_df(self, date_prefix: str = None, market: str = None) -> pd.DataFrame:
        query = "SELECT * FROM market_intelligence WHERE 1=1"
        params = []
        if date_prefix:
            query += " AND start_time LIKE ?"
            params.append(f"{date_prefix}%")
        if market:
            query += " AND standard_market = ?"
            params.append(market)
        query += " ORDER BY start_time ASC, match ASC, standard_market ASC"

        with self._connect() as conn:
            return pd.read_sql_query(query, conn, params=params)
