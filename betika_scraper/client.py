import time
from typing import Dict, Any, Optional
from curl_cffi import requests as cffi_requests
from .config import ScraperConfig


class BetikaAPIClient:
    """HTTP client using Chrome TLS impersonation (curl_cffi) with automatic retries."""

    def __init__(self, config: ScraperConfig):
        self.config = config
        self.session = cffi_requests.Session(impersonate="chrome")
        self.session.headers.update(config.HEADERS)

    def _get_with_retry(self, url: str, params: Dict[str, Any], retries: int = 3) -> Optional[Dict[str, Any]]:
        for attempt in range(1, retries + 1):
            try:
                resp = self.session.get(
                    url,
                    params=params,
                    timeout=self.config.REQUEST_TIMEOUT,
                )
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(0.6 * attempt)
                    continue
                print(f"[!] Warning: {url} returned HTTP {resp.status_code}")
                return None
            except Exception as exc:
                if attempt < retries:
                    time.sleep(0.6 * attempt)
                    continue
                print(f"[!] Network error on {url}: {exc}")
                return None
        return None

    def fetch_upcoming_page(self, page: int, start_date: str, end_date: str) -> Dict[str, Any]:
        """Fetches a paginated list of upcoming pre-match soccer fixtures."""
        params = {
            "page": page,
            "limit": self.config.PAGE_LIMIT,
            "tab": "upcoming",
            "sub_type_id": "1,186,340",
            "sport_id": self.config.SPORT_ID,
            "tag_id": "",
            "sort_id": "2",          # Chronological order
            "period_id": "9",        # Date-filtered upcoming window
            "esports": "false",
            "start_date": start_date,
            "end_date": end_date,
        }
        return self._get_with_retry(self.config.MATCHES_URL, params=params) or {}

    def fetch_match_markets(self, parent_match_id: str) -> Optional[Dict[str, Any]]:
        """Fetches all available betting markets (+85 markets) for a single match."""
        params = {"parent_match_id": parent_match_id}
        return self._get_with_retry(self.config.MATCH_DETAILS_URL, params=params)
