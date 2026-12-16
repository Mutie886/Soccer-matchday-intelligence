from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class MarketOutcome:
    market_id: str
    market_name: str          # e.g., "1X2", "Double Chance", "Total", "Both Teams To Score"
    standard_market: str      # Standardized key for Step 3 comparison (e.g., "1X2", "OU_2.5", "BTTS")
    specifier: str            # Line/handicap if applicable, e.g., "2.5", "1.5", "-0.5", ""
    outcome_key: str          # Raw outcome label, e.g., "1", "X", "2", "Over 2.5", "Yes"
    standard_outcome: str     # Standardized key, e.g., "HOME", "DRAW", "AWAY", "OVER", "UNDER", "YES", "NO"
    odds: float

@dataclass
class MatchFixture:
    parent_match_id: str
    match_id: str
    sport: str
    category: str             # Country, e.g., "England"
    competition: str          # League, e.g., "Premier League"
    home_team: str
    away_team: str
    start_time: str           # ISO/UTC or local timestamp string from Betika
    total_markets_available: int
    scraped_at: str
    outcomes: List[MarketOutcome] = field(default_factory=list)
