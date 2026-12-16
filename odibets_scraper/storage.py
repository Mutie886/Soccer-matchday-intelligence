import sqlite3
from datetime import datetime, timedelta, timezone
import pandas as pd
from typing import List
from .models import OdiMatchFixture


class OdiBetsStorage:
    """Manages SQLite storage for OdiBets fixtures and standardized multi-market odds."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS fixtures (
                    parent_match_id TEXT PRIMARY KEY,
                    game_id TEXT,
                    bookmaker TEXT DEFAULT 'OdiBets',
                    sport TEXT,
                    category TEXT,
                    competition TEXT,
                    home_team TEXT,
                    away_team TEXT,
                    start_time TEXT,
                    total_markets_available INTEGER,
                    last_updated TEXT
                );

                CREATE TABLE IF NOT EXISTS market_odds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parent_match_id TEXT,
                    bookmaker TEXT DEFAULT 'OdiBets',
                    market_id TEXT,
                    market_name TEXT,
                    standard_market TEXT,
                    specifier TEXT,
                    outcome_key TEXT,
                    standard_outcome TEXT,
                    odds REAL,
                    prev_odds REAL,
                    scraped_at TEXT,
                    UNIQUE(parent_match_id, bookmaker, standard_market, specifier, standard_outcome),
                    FOREIGN KEY(parent_match_id) REFERENCES fixtures(parent_match_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_odi_fixtures_start ON fixtures(start_time);
                CREATE INDEX IF NOT EXISTS idx_odi_odds_std_market ON market_odds(standard_market, standard_outcome);
            """)

    def purge_expired(self, grace_hours: int = 4) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=grace_hours)).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM fixtures WHERE start_time < ?", (cutoff,))
            return cur.rowcount

    def save_fixtures(self, fixtures: List[OdiMatchFixture]) -> None:
        purged = self.purge_expired(grace_hours=4)
        if purged:
            print(f"[i] Purged {purged} expired OdiBets fixtures from SQLite.")

        with self._connect() as conn:
            for fx in fixtures:
                conn.execute("""
                    INSERT INTO fixtures (
                        parent_match_id, game_id, bookmaker, sport, category,
                        competition, home_team, away_team, start_time,
                        total_markets_available, last_updated
                    ) VALUES (?, ?, 'OdiBets', ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(parent_match_id) DO UPDATE SET
                        start_time=excluded.start_time,
                        total_markets_available=excluded.total_markets_available,
                        last_updated=excluded.last_updated;
                """, (
                    fx.parent_match_id, fx.game_id, fx.sport, fx.category,
                    fx.competition, fx.home_team, fx.away_team, fx.start_time,
                    fx.total_markets_available, fx.scraped_at
                ))

                for out in fx.outcomes:
                    conn.execute("""
                        INSERT INTO market_odds (
                            parent_match_id, bookmaker, market_id, market_name,
                            standard_market, specifier, outcome_key, standard_outcome,
                            odds, prev_odds, scraped_at
                        ) VALUES (?, 'OdiBets', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(parent_match_id, bookmaker, standard_market, specifier, standard_outcome)
                        DO UPDATE SET
                            odds=excluded.odds,
                            prev_odds=excluded.prev_odds,
                            scraped_at=excluded.scraped_at;
                    """, (
                        fx.parent_match_id, out.market_id, out.market_name,
                        out.standard_market, out.specifier, out.outcome_key,
                        out.standard_outcome, out.odds, out.prev_odds, fx.scraped_at
                    ))

    def load_fixtures_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM fixtures ORDER BY start_time ASC", conn)

    def load_odds_df(self, standard_market: str = None) -> pd.DataFrame:
        query = """
            SELECT f.start_time, f.category, f.competition, f.home_team, f.away_team,
                   o.parent_match_id, o.market_name, o.standard_market, o.specifier,
                   o.outcome_key, o.standard_outcome, o.odds, o.prev_odds, o.scraped_at
            FROM market_odds o
            JOIN fixtures f ON f.parent_match_id = o.parent_match_id
        """
        params = ()
        if standard_market:
            query += " WHERE o.standard_market = ?"
            params = (standard_market,)
        query += " ORDER BY f.start_time ASC, o.standard_market ASC"

        with self._connect() as conn:
            return pd.read_sql_query(query, conn, params=params)
