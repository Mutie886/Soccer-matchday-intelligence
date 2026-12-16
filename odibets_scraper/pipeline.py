import time
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Tuple, Dict, Any
import pandas as pd

from .config import OdiScraperConfig
from .client import OdiBetsAPIClient
from .parser import OdiBetsParser
from .storage import OdiBetsStorage
from .models import OdiMatchFixture


class OdiBetsPipeline:
    """Orchestrates 7-day OdiBets pre-match scraping, multi-market extraction, and SQLite storage."""

    def __init__(self, config: OdiScraperConfig = None):
        self.config = config or OdiScraperConfig()
        self.client = OdiBetsAPIClient(self.config)
        self.parser = OdiBetsParser(self.config)
        self.storage = OdiBetsStorage(self.config.DB_PATH)

    def run(self, days_ahead: int = None, fetch_all_markets: bool = True) -> Tuple[pd.DataFrame, pd.DataFrame]:
        days = days_ahead if days_ahead is not None else self.config.DAYS_AHEAD
        now_utc = datetime.now(timezone.utc)
        cutoff_dt = now_utc + timedelta(days=days)

        print(f"[1/3] Fetching upcoming OdiBets soccer fixtures ({days}-day window)...")
        raw_candidates: Dict[str, Tuple[OdiMatchFixture, Dict[str, Any]]] = {}
        filtered_virtuals = 0

        day_queries = ["", "today", "tomorrow"] + [
            (now_utc + timedelta(days=d)).strftime("%Y-%m-%d") for d in range(2, days + 1)
        ]

        # Sweep core market sub_type_ids:
        # "" = 1X2, "10" = Double Chance, "29" = BTTS (GG/NG), "18" = Over/Under Totals, "11" = DNB, "45" = 1X2 & GG
        market_sweeps = ["", "10", "29", "18", "11", "45"] if fetch_all_markets else [""]

        for sub_id in market_sweeps:
            for day_param in day_queries:
                for page in range(1, self.config.MAX_PAGES_PER_DAY + 1):
                    payload = self.client.fetch_upcoming_page(day=day_param, page=page, sub_type_id=sub_id)
                    matches = payload.get("data", {}).get("matches", [])
                    if not matches:
                        break

                    new_in_page = 0
                    for raw in matches:
                        fx = self.parser.parse_fixture_summary(raw)
                        if fx is None:
                            if sub_id == "":
                                filtered_virtuals += 1
                            continue

                        try:
                            st = datetime.strptime(fx.start_time[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                            if st > cutoff_dt:
                                continue
                        except ValueError:
                            pass

                        pid = fx.parent_match_id
                        if pid not in raw_candidates:
                            raw_candidates[pid] = (fx, {"markets": list(raw.get("markets", []))})
                            new_in_page += 1
                        else:
                            raw_candidates[pid][1]["markets"].extend(raw.get("markets", []))

                    if (sub_id == "" and new_in_page == 0) or len(matches) < 20:
                        break
                    time.sleep(self.config.PAGE_DELAY_SEC)

        candidate_list = list(raw_candidates.values())
        print(f"[✓] Found {len(candidate_list)} real OdiBets soccer fixtures (filtered out {filtered_virtuals} virtual/esports).")

        if not candidate_list:
            return pd.DataFrame(), pd.DataFrame()

        print(f"[2/3] Extracting full markets for {len(candidate_list)} OdiBets matches...")
        completed_fixtures: List[OdiMatchFixture] = []

        if fetch_all_markets:
            with ThreadPoolExecutor(max_workers=self.config.MAX_WORKERS) as executor:
                future_map = {
                    executor.submit(self.client.fetch_match_markets, fx.parent_match_id, fx.game_id): (fx, raw)
                    for fx, raw in candidate_list
                }
                for idx, future in enumerate(as_completed(future_map), 1):
                    fx, raw = future_map[future]
                    detail_payload = future.result()
                    enriched_fx = self.parser.parse_full_markets(fx, detail_payload, raw)
                    completed_fixtures.append(enriched_fx)
                    if idx % 25 == 0 or idx == len(candidate_list):
                        print(f"      Processed {idx}/{len(candidate_list)} matches...")
        else:
            for fx, raw in candidate_list:
                completed_fixtures.append(self.parser.parse_full_markets(fx, None, raw))

        print(f"[3/3] Saving fixtures and {sum(len(f.outcomes) for f in completed_fixtures):,} market outcomes to '{self.config.DB_PATH}'...")
        self.storage.save_fixtures(completed_fixtures)

        fixtures_df = self.storage.load_fixtures_df()
        odds_df = self.storage.load_odds_df()
        print("[✓] OdiBets Step 2 complete!")
        return fixtures_df, odds_df
