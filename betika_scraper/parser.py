import re
from dataclasses import fields
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from .config import ScraperConfig
from .models import MatchFixture, MarketOutcome


class BetikaParser:
    """Filters virtual/simulated games and maps Betika markets using exact sub_type_id."""

    def __init__(self, config: ScraperConfig):
        self.config = config
        self._fixture_field_names = {f.name for f in fields(MatchFixture)}

    def is_real_soccer(self, raw_match: Dict[str, Any]) -> bool:
        if str(raw_match.get("sport_id", "")) != self.config.SPORT_ID:
            return False

        home = str(raw_match.get("home_team", "")).lower()
        away = str(raw_match.get("away_team", "")).lower()
        comp = str(raw_match.get("competition_name", "")).lower()
        cat = str(raw_match.get("category", "")).lower()

        combined_text = f"{home} {away} {comp} {cat}"
        for junk in self.config.JUNK_KEYWORDS:
            if junk in combined_text:
                return False

        if re.search(r"\([a-zA-Z0-9_]+\)$", home.strip()) or re.search(r"\([a-zA-Z0-9_]+\)$", away.strip()):
            return False

        return bool(home and away)

    def _clean_specifier(self, specifier: str) -> str:
        """Converts Betika specifiers like 'total=2.5' or 'hcp=-1.5' into clean numbers ('2.5', '-1.5')."""
        spec = str(specifier or "").strip()
        spec = re.sub(r"^[a-zA-Z_]+=", "", spec)
        return spec.strip()

    def _standardize_market(self, market_id: str, market_name: str, outcome_key: str, specifier: str = "") -> Tuple[str, str]:
        """Uses Betradar sub_type_id so half-time/combo markets NEVER pollute full-time markets."""
        m_id = str(market_id or "").strip()
        m_low = market_name.strip().lower()
        k_low = outcome_key.strip().lower()
        spec = self._clean_specifier(specifier)

        # 1. Full-Time 1X2 (sub_type_id = 1)
        if m_id == "1" or (not m_id and m_low == "1x2"):
            mapping = {"1": "HOME", "x": "DRAW", "2": "AWAY"}
            return "1X2", mapping.get(k_low, outcome_key.upper())

        # 2. Full-Time Double Chance (sub_type_id = 10)
        if m_id == "10" or (not m_id and m_low == "double chance"):
            clean_k = k_low.replace("/", "").replace(" ", "")
            mapping = {"1x": "1X", "12": "12", "x2": "X2"}
            return "DOUBLE_CHANCE", mapping.get(clean_k, outcome_key.upper())

        # 3. Full-Time Both Teams To Score (GG/NG) (sub_type_id = 29)
        if m_id == "29" or (not m_id and m_low in ("both teams to score (gg/ng)", "both teams to score", "gg/ng")):
            if "yes" in k_low or k_low == "gg":
                return "BTTS", "YES"
            if "no" in k_low or k_low == "ng":
                return "BTTS", "NO"
            return "BTTS", outcome_key.upper()

        # 4. Full-Time Over/Under Totals (sub_type_id = 18)
        if m_id == "18" or (not m_id and m_low == "total"):
            line = spec
            if not line:
                match_num = re.search(r"(\d+\.5|\d+)", k_low)
                line = match_num.group(1) if match_num else ""
            std_mkt = f"OU_{line}" if line else "OU_TOTAL"
            if "over" in k_low:
                return std_mkt, "OVER"
            if "under" in k_low:
                return std_mkt, "UNDER"
            return std_mkt, outcome_key.upper()

        # 5. Full-Time Draw No Bet (sub_type_id = 11)
        if m_id == "11" or (not m_id and "who will win? (if draw, money back)" in m_low):
            if k_low in ("1", "home"):
                return "DNB", "HOME"
            if k_low in ("2", "away"):
                return "DNB", "AWAY"
            return "DNB", outcome_key.upper()

        clean_mkt = re.sub(r"[^a-zA-Z0-9]+", "_", market_name.strip()).strip("_").upper()
        if spec:
            clean_mkt = f"{clean_mkt}_{spec}"
        return clean_mkt, outcome_key.strip().upper()

    def parse_fixture_summary(self, raw_match: Dict[str, Any]) -> Optional[MatchFixture]:
        if not self.is_real_soccer(raw_match):
            return None

        parent_id = str(raw_match.get("parent_match_id") or raw_match.get("match_id") or "").strip()
        match_id = str(raw_match.get("match_id") or parent_id).strip()
        if not parent_id:
            return None

        candidate_kwargs = {
            "parent_match_id": parent_id,
            "match_id": match_id,
            "game_id": str(raw_match.get("game_id") or "").strip(),
            "sport": "Soccer",
            "category": str(raw_match.get("category") or "").strip(),
            "competition": str(raw_match.get("competition_name") or "").strip(),
            "home_team": str(raw_match.get("home_team") or "").strip(),
            "away_team": str(raw_match.get("away_team") or "").strip(),
            "start_time": str(raw_match.get("start_time") or "").strip(),
            "total_markets_available": int(raw_match.get("side_bets", 0) or 0),
            "scraped_at": datetime.now(timezone.utc).isoformat(),
        }
        filtered_kwargs = {k: v for k, v in candidate_kwargs.items() if k in self._fixture_field_names}
        return MatchFixture(**filtered_kwargs)

    def parse_full_markets(self, fixture: MatchFixture, detail_payload: Optional[Dict[str, Any]], fallback_raw: Dict[str, Any]) -> MatchFixture:
        outcomes: List[MarketOutcome] = []
        seen_keys = set()
        markets_list = []

        if detail_payload and isinstance(detail_payload.get("data"), list):
            markets_list = detail_payload["data"]
        elif detail_payload and isinstance(detail_payload.get("data"), dict):
            markets_list = detail_payload["data"].get("markets", [])
        if not markets_list:
            markets_list = fallback_raw.get("odds", [])

        for mkt in markets_list:
            market_id = str(mkt.get("sub_type_id") or mkt.get("market_id") or "").strip()
            market_name = str(mkt.get("name") or mkt.get("market_name") or "Unknown").strip()
            mkt_spec = self._clean_specifier(str(mkt.get("specifier") or mkt.get("special_bet_value") or ""))

            raw_outcomes = mkt.get("odds") or mkt.get("outcomes") or []
            for item in raw_outcomes:
                try:
                    odd_val = float(item.get("odd_value") or item.get("odd") or 0)
                except (ValueError, TypeError):
                    odd_val = 0.0

                if odd_val <= 1.01:
                    continue

                raw_key = str(item.get("odd_key") or item.get("outcome_key") or item.get("display") or "").strip()
                spec = self._clean_specifier(str(item.get("specifier") or item.get("special_bet_value") or mkt_spec))
                std_mkt, std_out = self._standardize_market(market_id, market_name, raw_key, spec)

                sig = (std_mkt, spec, std_out)
                if sig in seen_keys:
                    continue
                seen_keys.add(sig)

                outcomes.append(
                    MarketOutcome(
                        market_id=market_id,
                        market_name=market_name,
                        standard_market=std_mkt,
                        specifier=spec,
                        outcome_key=raw_key,
                        standard_outcome=std_out,
                        odds=odd_val,
                    )
                )

        fixture.outcomes = outcomes
        return fixture
