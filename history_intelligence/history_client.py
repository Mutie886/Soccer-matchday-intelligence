"""Fetches & SQLite-caches completed match history with Exponential Time-Decay, Home/Away splits, & H2H."""

from __future__ import annotations

import datetime as dt
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import requests

from .config import DB_PATH, ESPN_LEAGUES

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}

# Extra global & secondary leagues to eliminate NO_HISTORY blind spots
EXTRA_ESPN_LEAGUES = [
    "ksa.1", "rsa.1", "egy.1", "mar.1", "alg.1", "tun.1",
    "sco.1", "sco.2", "eng.3", "eng.4", "eng.fa", "eng.league_cup",
    "esp.2", "esp.copa_del_rey", "ita.2", "ita.coppa_italia",
    "ger.2", "ger.dfb_pokal", "fra.2", "fra.coupe_de_france",
    "ned.1", "ned.2", "por.1", "bel.1", "bel.2", "tur.1", "tur.2",
    "gre.1", "cyp.1", "bul.1", "rou.1", "srb.1", "pol.1", "cze.1", "aut.1", "sui.1",
    "arg.1", "bra.1", "mex.1", "usa.1", "jpn.1", "kor.1", "aus.1", "vie.1",
    "afc.champions", "uefa.europa.qual",
]

TEAM_ALIASES = {
    "man city": "manchester city",
    "manchester city": "manchester city",
    "man utd": "manchester united",
    "man united": "manchester united",
    "psg": "paris saint germain",
    "paris": "paris fc",
    "inter milan": "internazionale",
    "inter": "internazionale",
    "ac milan": "ac milan",
    "atletico madrid": "atletico madrid",
    "athletic bilbao": "athletic club",
    "betis": "real betis",
    "real betis": "real betis",
    "wolves": "wolverhampton wanderers",
    "spurs": "tottenham hotspur",
    "tottenham": "tottenham hotspur",
    "newcastle": "newcastle united",
    "west ham": "west ham united",
    "leeds": "leeds united",
    "leicester": "leicester city",
    "norwich": "norwich city",
    "stoke": "stoke city",
    "swansea": "swansea city",
    "hull": "hull city",
    "hull city": "hull city",
    "cardiff": "cardiff city",
    "coventry": "coventry city",
    "derby": "derby county",
    "preston": "preston north end",
    "blackburn": "blackburn rovers",
    "west brom": "west bromwich albion",
    "sheffield utd": "sheffield united",
    "sheffield wed": "sheffield wednesday",
    "brighton": "brighton hove albion",
    "nottm forest": "nottingham forest",
    "alaves": "deportivo alaves",
    "celta vigo": "celta vigo",
    "rayo vallecano": "rayo vallecano",
}


def normalize_team_name(name: str) -> str:
    raw = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
    if raw in TEAM_ALIASES:
        return TEAM_ALIASES[raw]
    # Only strip generic legal/federation markers; NEVER strip 'city', 'united', 'real', 'rovers', etc.
    s = re.sub(
        r"(fc|cf|sc|afc|ac|as|us|ss|fk|sk|bk|nk|cd|ca|rc|ud|sd|vfl|vfb|sv|tsv|1|club|calcio|kv|krc|kaa|rsc)",
        " ",
        raw,
    )
    cleaned = re.sub(r"\s+", " ", s).strip()
    if cleaned in TEAM_ALIASES:
        return TEAM_ALIASES[cleaned]
    return cleaned or raw


class HistoryDataClient:
    """Unified History, Time-Decayed Home/Away Form, H2H & Team News Client."""

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        self._init_tables()
        self.matches: List[Dict[str, Any]] = []
        self.team_index: Dict[str, List[Dict[str, Any]]] = {}
        self.news_index: Dict[str, List[str]] = {}
        self._load_memory_index()

    def _init_tables(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS deep_match_history (
                    match_key TEXT PRIMARY KEY,
                    match_date TEXT,
                    league TEXT,
                    home_team TEXT,
                    away_team TEXT,
                    home_norm TEXT,
                    away_norm TEXT,
                    home_goals INTEGER,
                    away_goals INTEGER
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS deep_team_news (
                    news_key TEXT PRIMARY KEY,
                    team_norm TEXT,
                    team_name TEXT,
                    headline TEXT,
                    scraped_at TEXT
                )
            """)

    def sync_recent_history(self, days_back: int = 21) -> int:
        today = dt.date.today()
        with sqlite3.connect(self.db_path) as conn:
            existing = conn.execute("SELECT COUNT(*) FROM deep_match_history").fetchone()[0]

        all_leagues = list(dict.fromkeys(list(ESPN_LEAGUES) + EXTRA_ESPN_LEAGUES))
        window = 7 if existing >= 1000 else days_back
        date_strs = [(today - dt.timedelta(days=d)).strftime("%Y%m%d") for d in range(1, window + 1)]

        inserted = 0
        with sqlite3.connect(self.db_path) as conn:
            for lg in all_leagues:
                for d_str in date_strs:
                    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={d_str}"
                    try:
                        resp = requests.get(url, headers=HEADERS, timeout=5)
                        if resp.status_code != 200:
                            continue
                        data = resp.json()
                    except Exception:
                        continue

                    for ev in data.get("events", []):
                        comps = ev.get("competitions", [])
                        if not comps:
                            continue
                        comp = comps[0]
                        if comp.get("status", {}).get("type", {}).get("state", "") != "post":
                            continue
                        competitors = comp.get("competitors", [])
                        if len(competitors) < 2:
                            continue

                        h_obj = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
                        a_obj = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
                        h_name = h_obj.get("team", {}).get("displayName", "")
                        a_name = a_obj.get("team", {}).get("displayName", "")
                        try:
                            hg = int(float(h_obj.get("score", 0)))
                            ag = int(float(a_obj.get("score", 0)))
                        except Exception:
                            continue

                        m_date = str(ev.get("date", d_str))[:10]
                        hn, an = normalize_team_name(h_name), normalize_team_name(a_name)
                        m_key = f"{m_date}_{hn}_{an}"
                        cur = conn.execute(
                            """INSERT OR IGNORE INTO deep_match_history
                               (match_key, match_date, league, home_team, away_team, home_norm, away_norm, home_goals, away_goals)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (m_key, m_date, lg, h_name, a_name, hn, an, hg, ag),
                        )
                        if cur.rowcount > 0:
                            inserted += 1

                    for art in data.get("news", {}).get("articles", [])[:6]:
                        hl = str(art.get("headline", "")).strip()
                        if not hl:
                            continue
                        for cat in art.get("categories", []):
                            t_desc = cat.get("description", "")
                            if cat.get("type") == "team" and t_desc:
                                tn = normalize_team_name(t_desc)
                                n_key = f"{tn}_{hl[:50]}"
                                conn.execute(
                                    "INSERT OR IGNORE INTO deep_team_news VALUES (?, ?, ?, ?, ?)",
                                    (n_key, tn, t_desc, hl, today.isoformat()),
                                )

        self._load_memory_index()
        return inserted

    def _load_memory_index(self) -> None:
        self.matches.clear()
        self.team_index.clear()
        self.news_index.clear()

        with sqlite3.connect(self.db_path) as conn:
            for r in conn.execute(
                "SELECT match_date, league, home_team, away_team, home_goals, away_goals FROM deep_match_history ORDER BY match_date DESC"
            ).fetchall():
                hn = normalize_team_name(r[2])
                an = normalize_team_name(r[3])
                item = {
                    "match_date": r[0], "league": r[1],
                    "home_team": r[2], "away_team": r[3],
                    "home_norm": hn, "away_norm": an,
                    "home_goals": int(r[4]), "away_goals": int(r[5]),
                }
                self.matches.append(item)
                self.team_index.setdefault(hn, []).append(item)
                self.team_index.setdefault(an, []).append(item)

            for tn, hl in conn.execute("SELECT team_norm, headline FROM deep_team_news").fetchall():
                self.news_index.setdefault(tn, []).append(hl)

    def _find_team_matches(self, team_name: str) -> Tuple[str, List[Dict[str, Any]]]:
        tn = normalize_team_name(team_name)
        if not tn:
            return "", []
        if tn in self.team_index:
            return tn, self.team_index[tn]
        tokens = set(tn.split())
        # Prevent single-word collision on generic city/club names
        ambiguous_singletons = {"manchester", "madrid", "milan", "london", "bristol", "sheffield", "rome", "seville", "paris", "glasgow", "dundee"}
        for k, v in self.team_index.items():
            kt = set(k.split())
            if tokens == kt:
                return k, v
            if len(tokens) >= 2 and len(kt) >= 2 and (tn in k or k in tn):
                return k, v
            if len(tokens) == 1 and tn not in ambiguous_singletons and len(tn) >= 6 and (tn in kt):
                return k, v
        return tn, []

    def _time_decayed_rates(self, sample: List[Dict[str, Any]], team_key: str, half_life_days: float = 14.0) -> Tuple[float, float, float]:
        """Computes exponentially time-decayed GF/GA rates (recent form weighted higher)."""
        today = dt.date.today()
        decay_lambda = math.log(2.0) / max(1.0, half_life_days)
        w_sum = gf_sum = ga_sum = 0.0
        for g in sample:
            try:
                days_ago = max(0, (today - dt.date.fromisoformat(str(g["match_date"])[:10])).days)
            except Exception:
                days_ago = 7
            w = math.exp(-decay_lambda * days_ago)
            is_home = (g["home_norm"] == team_key)
            gf = g["home_goals"] if is_home else g["away_goals"]
            ga = g["away_goals"] if is_home else g["home_goals"]
            w_sum += w
            gf_sum += w * gf
            ga_sum += w * ga
        if w_sum <= 0:
            return 1.35, 1.25, 0.0
        return gf_sum / w_sum, ga_sum / w_sum, w_sum

    def analyze_fixture(
        self,
        home_team: str,
        away_team: str,
        market_h_xg: float = 1.45,
        market_a_xg: float = 1.20,
    ) -> Dict[str, Any]:
        """Computes Bayesian-shrunk, time-decayed team xG from Home/Away splits, H2H, and news."""
        if not self.team_index:
            self._load_memory_index()

        h_key, h_games = self._find_team_matches(home_team)
        a_key, a_games = self._find_team_matches(away_team)
        h_count, a_count = len(h_games), len(a_games)

        if h_count == 0 and a_count == 0:
            return {
                "history_status": "NO_HISTORY",
                "home_xg": round(market_h_xg, 2),
                "away_xg": round(market_a_xg, 2),
                "brain_evidence": f"No local match logs for {home_team} or {away_team}; priced via market-implied xG ({market_h_xg:.2f} - {market_a_xg:.2f}).",
            }

        h_gf = h_ga = 1.40
        if h_count > 0:
            h_home = [g for g in h_games if g["home_norm"] == h_key][:6]
            sample = h_home if len(h_home) >= 2 else h_games[:6]
            raw_gf, raw_ga, eff_n = self._time_decayed_rates(sample, h_key)
            w = eff_n / (eff_n + 2.5)
            h_gf = w * raw_gf + (1.0 - w) * 1.40
            h_ga = w * raw_ga + (1.0 - w) * 1.20

        a_gf = a_ga = 1.20
        if a_count > 0:
            a_away = [g for g in a_games if g["away_norm"] == a_key][:6]
            sample = a_away if len(a_away) >= 2 else a_games[:6]
            raw_gf, raw_ga, eff_n = self._time_decayed_rates(sample, a_key)
            w = eff_n / (eff_n + 2.5)
            a_gf = w * raw_gf + (1.0 - w) * 1.20
            a_ga = w * raw_ga + (1.0 - w) * 1.35

        h2h = [
            g for g in h_games
            if h_key and a_key and h_key != a_key and {g["home_norm"], g["away_norm"]} == {h_key, a_key}
        ]
        h2h_note = (
            f" | H2H: {h2h[0]['home_team']} {h2h[0]['home_goals']}-{h2h[0]['away_goals']} {h2h[0]['away_team']}"
            if h2h
            else ""
        )

        if h_count > 0 and a_count > 0:
            hist_h_xg = (0.55 * h_gf) + (0.45 * a_ga)
            hist_a_xg = (0.55 * a_gf) + (0.45 * h_ga)
            final_h_xg = round(max(0.55, min(2.85, 0.55 * hist_h_xg + 0.45 * market_h_xg)), 2)
            final_a_xg = round(max(0.45, min(2.65, 0.55 * hist_a_xg + 0.45 * market_a_xg)), 2)
            return {
                "history_status": "FULL_HISTORY",
                "home_xg": final_h_xg,
                "away_xg": final_a_xg,
                "brain_evidence": (
                    f"{home_team} ({h_count}g): {h_gf:.1f} GF / {h_ga:.1f} GA | "
                    f"{away_team} ({a_count}g): {a_gf:.1f} GF / {a_ga:.1f} GA{h2h_note}"
                ),
            }

        if h_count > 0:
            final_h_xg = round(max(0.55, min(2.85, 0.55 * h_gf + 0.45 * market_h_xg)), 2)
            final_a_xg = round(max(0.45, min(2.65, 0.45 * h_ga + 0.55 * market_a_xg)), 2)
            return {
                "history_status": "PARTIAL_HISTORY",
                "home_xg": final_h_xg,
                "away_xg": final_a_xg,
                "brain_evidence": f"{home_team} ({h_count}g): {h_gf:.1f} GF / {h_ga:.1f} GA | {away_team}: No DB logs",
            }

        final_a_xg = round(max(0.45, min(2.65, 0.55 * a_gf + 0.45 * market_a_xg)), 2)
        final_h_xg = round(max(0.55, min(2.85, 0.45 * a_ga + 0.55 * market_h_xg)), 2)
        return {
            "history_status": "PARTIAL_HISTORY",
            "home_xg": final_h_xg,
            "away_xg": final_a_xg,
            "brain_evidence": f"{home_team}: No DB logs | {away_team} ({a_count}g): {a_gf:.1f} GF / {a_ga:.1f} GA",
        }

    def get_completed_score(self, home_team: str, away_team: str, match_date: str) -> Optional[Tuple[int, int]]:
        if not self.matches:
            self._load_memory_index()
        hn, an = normalize_team_name(home_team), normalize_team_name(away_team)
        try:
            target_dt = dt.date.fromisoformat(match_date[:10])
        except Exception:
            return None
        for m in self.matches:
            if m["home_norm"] == hn and m["away_norm"] == an:
                try:
                    m_dt = dt.date.fromisoformat(m["match_date"][:10])
                    if abs((m_dt - target_dt).days) <= 1:
                        return m["home_goals"], m["away_goals"]
                except Exception:
                    continue
        return None
