from dataclasses import dataclass, field
from typing import List, Dict

@dataclass
class OdiScraperConfig:
    # OdiBets Pre-Match Sportsbook Endpoint
    BASE_URL: str = "https://apis.odibets.com/sportsbook/v1"
    
    # Soccer strictly (sport_id="1" is real Soccer; "137" is eSoccer)
    SPORT_SLUG: str = "soccer"
    SPORT_ID: str = "1"
    DAYS_AHEAD: int = 7
    MAX_PAGES_PER_DAY: int = 40
    
    # Concurrency & Polite Rate Limiting
    MAX_WORKERS: int = 5
    REQUEST_TIMEOUT: int = 12
    PAGE_DELAY_SEC: float = 0.25
    
    # Storage
    DB_PATH: str = "data/odibets_odds.db"
    
    HEADERS: Dict[str, str] = field(default_factory=lambda: {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://odibets.com",
        "Referer": "https://odibets.com/sports/soccer",
    })

    JUNK_KEYWORDS: List[str] = field(default_factory=lambda: [
        "srl", "simulated", "zoom", "esports", "e-soccer", "esoccer",
        "odileague", "virtual", "(rossi)", "(cleo)", "(maverick)", "(hulk)"
    ])
