import re
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from .config import OdiScraperConfig
from .models import OdiMatchFixture, OdiMarketOutcome


class OdiBetsParser:
    """Filters real soccer matches and normalizes OdiBets markets into standard keys."""

    def __init__(self, config: OdiScraperConfig):
        self.config = config

    def is_real_soccer(self, raw_match: Dict[str, Any]) -> bool:
        sport_id = str(raw_match.get("sport_id", ""))
        s_binomen = str(raw_match.get("s_binomen", "")).lower()
        if sport_id and sport_id != self.config.SPORT_ID:
            return False
        if s_binomen and s_binomen != "soccer":
            return False

        home = str(raw_match.get("home_team", "")).lower()
        away = str(raw_match.get("away_team", "")).lower()
        comp = str(raw_match.get("competition_name", "")).lower()
        cat = str(raw_match.get("country_name", "")).lower()

        combined = f"{home} {away} {comp} {cat}"
        for junk in self.config.JUNK_KEYWORDS:
            if junk in combined:
                return False

        if re.search(r"\([a-zA-Z0-9_]+\)$", home.strip()) or re.search(r"\([a-zA-Z0-9_]+\)$", away.strip()):
            return False

        return bool(home and away)

    def _clean_specifier(self, specifier: str) -> str:
        spec = str(specifier or "").strip()
        spec = re.sub(r"^[a-zA-Z_]+=", "", spec)
        return spec.strip()

    def _standardize_market(self, market_name: str, sub_type_id: str, specifier: str, outcome_key: str, outcome_name: str) -> Tuple[str, str]:
        """Maps OdiBets market & outcome names into the exact same keys used by Betika."""
        m_low = market_name.strip().lower()
        k_low = outcome_key.strip().lower()
        n_low = outcome_name.strip().lower()
        spec = self._clean_specifier(specifier)

        # 1. Full Time 1X2
        if sub_type_id == "1" or m_low in ("1x2", "match winner", "full time result"):
            if k_low == "1" or n_low == "1":
                return "1X2", "HOME"
            if k_low == "x" or "draw" in n_low:
                return "1X2", "DRAW"
            if k_low == "2" or n_low == "2":
                return "1X2", "AWAY"
            return "1X2", outcome_key.upper()

        # 2. Double Chance
        if sub_type_id == "10" or "double chance" in m_low:
            clean = k_low.replace("or", "/").replace(" ", "")
            if clean in ("1x", "1/x"):
                return "DOUBLE_CHANCE", "1X"
            if clean in ("12", "1/2"):
                return "DOUBLE_CHANCE", "12"
            if clean in ("x2", "x/2"):
                return "DOUBLE_CHANCE", "X2"
            return "DOUBLE_CHANCE", outcome_key.upper()

        # 3. Both Teams To Score (GG/NG)
        if sub_type_id == "29" or "gg/ng" in m_low or "both teams to score" in m_low:
            if k_low in ("yes", "gg") or "yes" in n_low:
                return "BTTS", "YES"
            if k_low in ("no", "ng") or "no" in n_low:
                return "BTTS", "NO"
            return "BTTS", outcome_key.upper()

        # 4. Over/Under Totals
        if sub_type_id == "18" or m_low in ("total", "over/under", "goals over/under"):
            line = spec
            if not line:
                match_num = re.search(r"(\d+\.5|\d+)", f"{k_low} {n_low}")
                line = match_num.group(1) if match_num else ""
            std_mkt = f"OU_{line}" if line else "OU_TOTAL"
            if "over" in k_low or "over" in n_low:
                return std_mkt, "OVER"
            if "under" in k_low or "under" in n_low:
                return std_mkt, "UNDER"
            return std_mkt, outcome_key.upper()

        # 5. Draw No Bet
        if sub_type_id == "11" or "draw no bet" in m_low:
            if k_low in ("1", "home"):
                return "DNB", "HOME"
            if k_low in ("2", "away"):
                return "DNB", "AWAY"
            return "DNB", outcome_key.upper()

        clean_mkt = re.sub(r"[^a-zA-Z0-9]+", "_", market_name.strip()).strip("_").upper()
        if spec:
            clean_mkt = f"{clean_mkt}_{spec}"
        return clean_mkt, (outcome_key or outcome_name).strip().upper()

    def parse_fixture_summary(self, raw_match: Dict[str, Any]) -> Optional[OdiMatchFixture]:
        if not self.is_real_soccer(raw_match):
            return None

        parent_id = str(raw_match.get("parent_match_id") or "").strip()
        if not parent_id:
            return None

        return OdiMatchFixture(
            parent_match_id=parent_id,
            game_id=str(raw_match.get("game_id") or "").strip(),
            sport="Soccer",
            category=str(raw_match.get("country_name") or raw_match.get("category_name") or "").strip(),
            competition=str(raw_match.get("competition_name") or "").strip(),
            home_team=str(raw_match.get("home_team") or "").strip(),
            away_team=str(raw_match.get("away_team") or "").strip(),
            start_time=str(raw_match.get("start_time") or "").strip(),
            total_markets_available=int(raw_match.get("more", 0) or 0),
            scraped_at=datetime.now(timezone.utc).isoformat(),
        )

    def parse_full_markets(self, fixture: OdiMatchFixture, detail_payload: Optional[Dict[str, Any]], fallback_raw: Dict[str, Any]) -> OdiMatchFixture:
        outcomes: List[OdiMarketOutcome] = []
        seen_keys = set()

        markets_sources = []
        if detail_payload and isinstance(detail_payload.get("data"), dict):
            d_node = detail_payload["data"]
            if isinstance(d_node.get("markets"), list):
                markets_sources.extend(d_node["markets"])
            if isinstance(d_node.get("match"), dict):
                markets_sources.extend(d_node["match"].get("markets", []))
            if isinstance(d_node.get("categories"), list):
                for cat in d_node["categories"]:
                    if isinstance(cat, dict) and isinstance(cat.get("markets"), list):
                        markets_sources.extend(cat["markets"])

        if isinstance(fallback_raw.get("markets"), list):
            markets_sources.extend(fallback_raw["markets"])

        for mkt in markets_sources:
            sub_type_id = str(mkt.get("sub_type_id") or "")
            market_name = str(mkt.get("odd_type") or mkt.get("name") or "Unknown").strip()
            mkt_spec = str(mkt.get("specifiers") or mkt.get("special_bet_value") or "").strip()

            for item in mkt.get("outcomes", []):
                try:
                    val = float(item.get("odd_value") or 0)
                except (ValueError, TypeError):
                    val = 0.0
                if val <= 1.01:
                    continue

                try:
                    prev_val = float(item.get("prev_odd_value") or val)
                except (ValueError, TypeError):
                    prev_val = val

                raw_key = str(item.get("outcome_key") or "").strip()
                raw_name = str(item.get("outcome_name") or raw_key).strip()
                spec = self._clean_specifier(str(item.get("specifiers") or mkt_spec))

                std_mkt, std_out = self._standardize_market(market_name, sub_type_id, spec, raw_key, raw_name)
                dedup_sig = (std_mkt, spec, std_out)
                if dedup_sig in seen_keys:
                    continue
                seen_keys.add(dedup_sig)

                outcomes.append(
                    OdiMarketOutcome(
                        market_id=sub_type_id,
                        market_name=market_name,
                        standard_market=std_mkt,
                        specifier=spec,
                        outcome_key=raw_key or raw_name,
                        standard_outcome=std_out,
                        odds=val,
                        prev_odds=prev_val,
                    )
                )

        fixture.outcomes = outcomes
        return fixture
