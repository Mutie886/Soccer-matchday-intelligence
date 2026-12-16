import time
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Tuple, Dict, Any
import pandas as pd

from .config import ScraperConfig
from .client import BetikaAPIClient
from .parser import BetikaParser
from .storage import BetikaStorage
from .models import MatchFixture


class BetikaPipeline:
    """Orchestrates 7-day pre-match scraping, full market extraction, and SQLite storage."""

    def __init__(self, config: ScraperConfig = None):
        self.config = config or ScraperConfig()
        self.client = BetikaAPIClient(self.config)
        self.parser = BetikaParser(self.config)
        self.storage = BetikaStorage(self.config.DB_PATH)

    def _get_date_window(self, days_ahead: int) -> Tuple[str, str]:
        now_utc = datetime.now(timezone.utc)
        start_str = now_utc.strftime("%Y-%m-%d 00:00:00")
        end_str = (now_utc + timedelta(days=days_ahead)).strftime("%Y-%m-%d 23:59:59")
        return start_str, end_str

    def run(self, days_ahead: int = None, fetch_all_markets: bool = True) -> Tuple[pd.DataFrame, pd.DataFrame]:
        days = days_ahead if days_ahead is not None else self.config.DAYS_AHEAD
        start_date, end_date = self._get_date_window(days)

        print(f"[1/3] Fetching upcoming Betika soccer fixtures ({start_date} -> {end_date})...")
        raw_candidates: List[Tuple[MatchFixture, Dict[str, Any]]] = []
        seen_ids = set()
        filtered_virtuals = 0

        for page in range(1, self.config.MAX_PAGES + 1):
            payload = self.client.fetch_upcoming_page(page=page, start_date=start_date, end_date=end_date)
            matches = payload.get("data", [])
            if not matches:
                break

            for raw in matches:
                fx = self.parser.parse_fixture_summary(raw)
                if fx is None:
                    filtered_virtuals += 1
                    continue
                if fx.parent_match_id not in seen_ids:
                    seen_ids.add(fx.parent_match_id)
                    raw_candidates.append((fx, raw))

            print(f"      Page {page}: collected {len(raw_candidates)} real soccer fixtures so far...")
            if len(matches) < self.config.PAGE_LIMIT:
                break
            time.sleep(self.config.PAGE_DELAY_SEC)

        print(f"[✓] Found {len(raw_candidates)} real soccer fixtures (filtered out {filtered_virtuals} virtual/esports).")

        if not raw_candidates:
            return pd.DataFrame(), pd.DataFrame()

        print(f"[2/3] Extracting {'ALL available markets' if fetch_all_markets else 'summary markets'} for {len(raw_candidates)} matches...")
        completed_fixtures: List[MatchFixture] = []

        if fetch_all_markets:
            with ThreadPoolExecutor(max_workers=self.config.MAX_WORKERS) as executor:
                future_map = {
                    executor.submit(self.client.fetch_match_markets, fx.parent_match_id): (fx, raw)
                    for fx, raw in raw_candidates
                }
                for idx, future in enumerate(as_completed(future_map), 1):
                    fx, raw = future_map[future]
                    detail_payload = future.result()
                    enriched_fx = self.parser.parse_full_markets(fx, detail_payload, raw)
                    completed_fixtures.append(enriched_fx)
                    if idx % 25 == 0 or idx == len(raw_candidates):
                        print(f"      Processed {idx}/{len(raw_candidates)} matches...")
        else:
            for fx, raw in raw_candidates:
                completed_fixtures.append(self.parser.parse_full_markets(fx, None, raw))

        print(f"[3/3] Saving fixtures and {sum(len(f.outcomes) for f in completed_fixtures):,} total market outcomes to '{self.config.DB_PATH}'...")
        self.storage.save_fixtures(completed_fixtures)

        fixtures_df = self.storage.load_fixtures_df()
        odds_df = self.storage.load_odds_df()
        print("[✓] Betika Step 1 complete!")
        return fixtures_df, odds_df
