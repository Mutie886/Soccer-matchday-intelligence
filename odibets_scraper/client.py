import time
from typing import Dict, Any, Optional, List
from curl_cffi import requests as cffi_requests
from .config import OdiScraperConfig


class OdiBetsAPIClient:
    """HTTP client using Chrome TLS impersonation (curl_cffi) for OdiBets API."""

    def __init__(self, config: OdiScraperConfig):
        self.config = config
        self.session = cffi_requests.Session(impersonate="chrome")
        self.session.headers.update(config.HEADERS)
        self._detail_resource_cache: Optional[str] = None

    def _get_with_retry(self, params: Dict[str, Any], retries: int = 3) -> Optional[Dict[str, Any]]:
        for attempt in range(1, retries + 1):
            try:
                resp = self.session.get(
                    self.config.BASE_URL,
                    params=params,
                    timeout=self.config.REQUEST_TIMEOUT,
                )
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(0.6 * attempt)
                    continue
                return None
            except Exception:
                if attempt < retries:
                    time.sleep(0.6 * attempt)
                    continue
                return None
        return None

    def fetch_upcoming_page(self, day: str = "", page: int = 1, sub_type_id: str = "") -> Dict[str, Any]:
        """Fetches a page of pre-match soccer fixtures for a given day filter and market sub_type_id."""
        params = {
            "sport_id": self.config.SPORT_SLUG,
            "day": day,
            "country_id": "",
            "sort_by": "",
            "sub_type_id": sub_type_id,
            "competition_id": "",
            "hour": "",
            "filter": "",
            "day_tmp": "",
            "cs": "",
            "hs": "",
            "page": page,
            "sportsbook": "sportsbook",
            "resource": "sport",
        }
        return self._get_with_retry(params) or {}

    def _has_populated_markets(self, payload: Optional[Dict[str, Any]]) -> bool:
        if not payload or not isinstance(payload.get("data"), dict):
            return False
        d_node = payload["data"]
        if isinstance(d_node.get("markets"), list) and len(d_node["markets"]) > 0:
            return True
        if isinstance(d_node.get("match"), dict) and len(d_node["match"].get("markets", [])) > 0:
            return True
        if isinstance(d_node.get("categories"), list):
            for cat in d_node["categories"]:
                if isinstance(cat, dict) and len(cat.get("markets", [])) > 0:
                    return True
        return False

    def fetch_match_markets(self, parent_match_id: str, game_id: str = "") -> Optional[Dict[str, Any]]:
        """Fetches full markets (+150 markets) for a single OdiBets match."""
        candidates: List[str] = (
            [self._detail_resource_cache]
            if self._detail_resource_cache
            else ["sportevent", "event", "event_details", "match_details", "match", "markets"]
        )

        for res_name in candidates:
            params = {
                "sport_id": self.config.SPORT_SLUG,
                "parent_match_id": parent_match_id,
                "match_id": parent_match_id,
                "event_id": game_id or parent_match_id,
                "sportsbook": "sportsbook",
                "resource": res_name,
            }
            payload = self._get_with_retry(params, retries=2)
            if self._has_populated_markets(payload):
                self._detail_resource_cache = res_name
                return payload
        return None
