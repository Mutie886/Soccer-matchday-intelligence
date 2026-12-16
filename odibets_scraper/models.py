from dataclasses import dataclass, field
from typing import List

@dataclass
class OdiMarketOutcome:
    market_id: str
    market_name: str          # e.g., "1X2", "Double chance", "GG/NG", "Total"
    standard_market: str      # Standardized key matching Betika: "1X2", "BTTS", "OU_2.5", etc.
    specifier: str            # Line/handicap if applicable, e.g., "2.5", ""
    outcome_key: str          # Raw key/label, e.g., "1", "X", "2", "yes", "no"
    standard_outcome: str     # Standardized key: "HOME", "DRAW", "AWAY", "OVER", "UNDER", "YES", "NO"
    odds: float
    prev_odds: float

@dataclass
class OdiMatchFixture:
    parent_match_id: str
    game_id: str
    sport: str
    category: str             # Country, e.g., "England"
    competition: str          # League, e.g., "Premier League"
    home_team: str
    away_team: str
    start_time: str           # e.g., "2026-12-12 18:00:00"
    total_markets_available: int
    scraped_at: str
    outcomes: List[OdiMarketOutcome] = field(default_factory=list)
