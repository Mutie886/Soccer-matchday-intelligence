from dataclasses import dataclass, field
from typing import List, Dict

@dataclass
class ScraperConfig:
    # Betika Pre-Match Endpoints
    MATCHES_URL: str = "https://api.betika.com/v1/uo/matches"
    MATCH_DETAILS_URL: str = "https://api.betika.com/v1/uo/match"
    
    # Soccer strictly
    SPORT_ID: str = "14"
    DAYS_AHEAD: int = 7
    PAGE_LIMIT: int = 50
    MAX_PAGES: int = 30
    
    # Concurrency & Polite Rate Limiting
    MAX_WORKERS: int = 5
    REQUEST_TIMEOUT: int = 12
    PAGE_DELAY_SEC: float = 0.25
    
    # Storage
    DB_PATH: str = "data/betika_odds.db"
    
    # Browser-like headers
    HEADERS: Dict[str, str] = field(default_factory=lambda: {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.betika.com/en-ke/",
        "Origin": "https://www.betika.com",
    })

    # Keywords that indicate virtual, simulated (SRL), or esports matches
    JUNK_KEYWORDS: List[str] = field(default_factory=lambda: [
        "srl", "simulated", "zoom", "esports", "e-soccer", "esoccer",
        "(rossi)", "(cleo)", "(maverick)", "(hulk)", "(kobra)", "(panther)",
        "(vortex)", "(titan)", "(zeus)", "(apollo)", "(ares)", "virtual"
    ])
