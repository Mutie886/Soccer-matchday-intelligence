import sqlite3
from typing import Tuple, List, Dict
import pandas as pd

from .config import ComparatorConfig
from .matcher import FixtureMatcher, canonicalize_market_outcome
from .analyzer import MarketIntelligenceAnalyzer
from .storage import UnifiedOddsStorage


class OddsComparatorPipeline:
    """
    Step 3 Orchestrator (The Heart):
    Loads Betika & OdiBets SQLite databases, pairs identical matches,
    runs automated trap/value/vig reasoning, and saves unified intelligence.
    Includes an automatic OdiBets-only fallback when Betika returns 0 fixtures
    (e.g., cloud HTTP 403 blocks on GitHub Actions).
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

    def _run_odibets_only_fallback(
        self, o_fixtures: pd.DataFrame, o_odds: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        active_fx = self.matcher._filter_active_fixtures(o_fixtures)
        if active_fx.empty or o_odds.empty:
            return pd.DataFrame(), pd.DataFrame()

        o_id_col = "parent_match_id" if "parent_match_id" in active_fx.columns else active_fx.columns[0]
        o_map = o_odds.copy()
        o_map["parent_match_id"] = o_map["parent_match_id"].astype(str)

        paired_rows: List[Dict] = []
        intel_rows: List[Dict] = []

        for _, orow in active_fx.iterrows():
            o_mid = str(orow[o_id_col])
            home_team = str(orow["home_team"])
            away_team = str(orow["away_team"])
            uid = f"odi_{o_mid}"

            o_sub = o_map[o_map["parent_match_id"] == o_mid].copy()
            if o_sub.empty:
                continue

            o_canon = [
                canonicalize_market_outcome(
                    r["standard_market"],
                    r["standard_outcome"],
                    r.get("outcome_key", ""),
                    home_team,
                    away_team,
                )
                for _, r in o_sub.iterrows()
            ]
            o_sub["canon_market"] = [c[0] for c in o_canon]
            o_sub["canon_outcome"] = [c[1] for c in o_canon]
            o_sub = o_sub[o_sub["canon_market"].isin(FixtureMatcher.CORE_MARKETS)].drop_duplicates(
                subset=["canon_market", "canon_outcome"]
            )
            if o_sub.empty:
                continue

            paired_rows.append({
                "unified_match_id": uid,
                "pair_id": uid,
                "parent_match_id": o_mid,
                "betika_match_id": "",
                "odibets_match_id": o_mid,
                "start_time": str(orow["start_time"]),
                "category": str(orow.get("category", "")),
                "competition": str(orow.get("competition", "")),
                "home_team": home_team,
                "away_team": away_team,
                "betika_home_raw": home_team,
                "betika_away_raw": away_team,
                "match_confidence": 1.0,
                "match": f"{home_team} vs {away_team}",
            })

            for std_mkt, grp in o_sub.groupby("canon_market"):
                o_odds_vals = grp["odds"].astype(float).tolist()
                o_vig, o_fair_probs = self.analyzer._compute_vig_free_probs(o_odds_vals)

                for idx, (_, row) in enumerate(grp.iterrows()):
                    o_odd = float(row["odds"])
                    o_prev = float(row.get("prev_odds") or o_odd)
                    odi_move_pct = round(((o_odd - o_prev) / o_prev) * 100, 2) if o_prev > 0 else 0.0
                    fair_prob = o_fair_probs[idx]
                    book_edge_pct = round(((fair_prob / 100.0) * o_odd - 1.0) * 100, 2)

                    flags = ["ODIBETS_ONLY"]
                    reasons = [f"Cloud fallback active (Betika unavailable): priced from OdiBets at {o_odd} (fair prob {fair_prob}%)."]

                    if odi_move_pct <= -self.config.STEAM_MOVE_THRESHOLD_PCT:
                        flags.append("SHARP_STEAM_DROP")
                        reasons.append(f"Sharp money alert: OdiBets cut odds by {abs(odi_move_pct)}% (from {o_prev} to {o_odd}).")
                    elif odi_move_pct >= self.config.STEAM_MOVE_THRESHOLD_PCT:
                        flags.append("DRIFTING_ODDS")
                        reasons.append(f"Negative drift: OdiBets pushed odds up +{odi_move_pct}% (from {o_prev} to {o_odd}).")

                    if o_vig >= self.config.HIGH_HIG_THRESHOLD_PCT if hasattr(self.config, "HIGH_HIG_THRESHOLD_PCT") else o_vig >= self.config.HIGH_VIG_THRESHOLD_PCT:
                        flags.append("HIGH_BOOK_MARGIN")
                        reasons.append(f"High bookmaker margin (OdiBets vig {o_vig}%).")

                    intel_rows.append({
                        "unified_match_id": uid,
                        "start_time": str(orow["start_time"]),
                        "category": str(orow.get("category", "")),
                        "competition": str(orow.get("competition", "")),
                        "match": f"{home_team} vs {away_team}",
                        "home_team": home_team,
                        "away_team": away_team,
                        "standard_market": std_mkt,
                        "standard_outcome": row["canon_outcome"],
                        "betika_odd": 0.0,
                        "odibets_odd": o_odd,
                        "odibets_prev_odd": o_prev,
                        "best_odd": o_odd,
                        "best_bookmaker": "OdiBets",
                        "odds_gap_pct": 0.0,
                        "fair_prob_pct": fair_prob,
                        "book_edge_pct": book_edge_pct,
                        "betika_vig_pct": 0.0,
                        "odibets_vig_pct": o_vig,
                        "signal_flags": " | ".join(flags),
                        "fact_comment": " ".join(reasons),
                    })

        return pd.DataFrame(paired_rows), pd.DataFrame(intel_rows)

    def run(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        print("[1/3] Loading Betika and OdiBets databases...")
        b_fixtures, b_odds = self._load_source_db(self.config.BETIKA_DB_PATH)
        o_fixtures, o_odds = self._load_source_db(self.config.ODIBETS_DB_PATH)
        print(f"      Betika: {len(b_fixtures)} fixtures | OdiBets: {len(o_fixtures)} fixtures")

        if b_fixtures.empty and not o_fixtures.empty:
            print("[2/3] Betika returned 0 fixtures — activating OdiBets-only cloud fallback...")
            paired_df, intel_df = self._run_odibets_only_fallback(o_fixtures, o_odds)
            if paired_df.empty or intel_df.empty:
                print("[!] OdiBets-only fallback produced 0 usable rows.")
                return pd.DataFrame(), pd.DataFrame()
            self.storage.save_all(paired_df, intel_df)
            print(f"[✓] Fallback generated {len(intel_df):,} OdiBets market rows across {len(paired_df)} fixtures.")
            return paired_df, intel_df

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
