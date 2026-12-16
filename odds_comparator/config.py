from dataclasses import dataclass

@dataclass
class ComparatorConfig:
    BETIKA_DB_PATH: str = "data/betika_odds.db"
    ODIBETS_DB_PATH: str = "data/odibets_odds.db"
    UNIFIED_DB_PATH: str = "data/unified_odds.db"

    # Entity Matching Settings
    MAX_KICKOFF_DIFF_MINUTES: int = 45
    TEAM_SIMILARITY_CUTOFF: float = 0.72

    # Automated Market Reasoning Thresholds
    SIGNIFICANT_ODDS_GAP_PCT: float = 8.0      # >= 8% price gap between Betika & OdiBets flags sharp disagreement
    STEAM_MOVE_THRESHOLD_PCT: float = 4.0      # >= 4% drop from OdiBets prev_odds signals sharp money inflow
    HEAVY_FAVORITE_MAX_ODD: float = 1.45       # Public favorite threshold for "Public Trap" checks
    HIGH_VIG_THRESHOLD_PCT: float = 8.5        # Bookmaker margin > 8.5% signals defensive/uncertain pricing
