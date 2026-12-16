"""Pairs active upcoming fixtures and canonicalizes all 7 core markets across Betika & OdiBets."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Tuple

import pandas as pd

from .config import ComparatorConfig


def _clean_team(name: str) -> str:
    s = str(name or "").lower().strip()
    s = re.sub(
        r"\b(fc|cf|afc|sc|ac|as|ssc|rc|cd|ud|sd|fk|sk|bk|if|ik|nk|gnk|hnk|pfc|cska|sv|vfb|vfl|tsg|fsv|rb|bsc|kv|krc|kaa|rsc|ogc|osc|aj|us|ss|uc|sfc|club)\b",
        " ",
        s,
    )
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _sim(a: str, b: str) -> float:
    ca, cb = _clean_team(a), _clean_team(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    if ca in cb or cb in ca:
        return 0.90
    return SequenceMatcher(None, ca, cb).ratio()


def canonicalize_market_outcome(
    std_mkt: str,
    std_out: str,
    raw_out: str,
    home_team: str,
    away_team: str,
) -> Tuple[str, str]:
    m = str(std_mkt or "").upper().strip()
    o = str(std_out or raw_out or "").upper().strip()

    if m in {"1X2", "MATCH_WINNER", "FULL_TIME_RESULT", "3_WAY"}:
        cm = "1X2"
    elif "DOUBLE" in m or m in {"DC", "DOUBLE_CHANCE"}:
        cm = "DOUBLE_CHANCE"
    elif "BTTS" in m or "BOTH_TEAMS" in m or m == "GG":
        cm = "BTTS"
    elif m == "DNB" or "DRAW_NO_BET" in m:
        cm = "DNB"
    elif "1.5" in m and ("OU" in m or "OVER" in m or "TOTAL" in m) and not any(t in m for t in ("1ST", "2ND", "HOME", "AWAY", "TEAM")):
        cm = "OU_1.5"
    elif "2.5" in m and ("OU" in m or "OVER" in m or "TOTAL" in m) and not any(t in m for t in ("1ST", "2ND", "HOME", "AWAY", "TEAM")):
        cm = "OU_2.5"
    elif "3.5" in m and ("OU" in m or "OVER" in m or "TOTAL" in m) and not any(t in m for t in ("1ST", "2ND", "HOME", "AWAY", "TEAM")):
        cm = "OU_3.5"
    else:
        cm = m

    if cm == "1X2":
        if o in {"1", "HOME", "W1"} or _sim(o, home_team) >= 0.80:
            co = "HOME"
        elif o in {"X", "DRAW", "D"}:
            co = "DRAW"
        elif o in {"2", "AWAY", "W2"} or _sim(o, away_team) >= 0.80:
            co = "AWAY"
        else:
            co = o
    elif cm == "DOUBLE_CHANCE":
        oc = o.replace("/", "").replace(" ", "").replace("OR", "")
        if oc in {"1X", "HOMEDRAW"}:
            co = "1X"
        elif oc in {"X2", "2X", "DRAWAWAY"}:
            co = "X2"
        elif oc in {"12", "HOMEAWAY"}:
            co = "12"
        else:
            co = oc
    elif cm == "BTTS":
        if o in {"YES", "GG", "Y"}:
            co = "YES"
        elif o in {"NO", "NG", "N"}:
            co = "NO"
        else:
            co = o
    elif cm == "DNB":
        if o in {"1", "HOME", "W1"} or _sim(o, home_team) >= 0.80:
            co = "HOME"
        elif o in {"2", "AWAY", "W2"} or _sim(o, away_team) >= 0.80:
            co = "AWAY"
        else:
            co = o
    elif cm.startswith("OU_"):
        if "OVER" in o or o.startswith("O"):
            co = "OVER"
        elif "UNDER" in o or o.startswith("U"):
            co = "UNDER"
        else:
            co = o
    else:
        co = o

    return cm, co


class FixtureMatcher:
    """Pairs active upcoming fixtures and aligns all 7 core markets across Betika & OdiBets."""

    CORE_MARKETS = {"1X2", "DOUBLE_CHANCE", "BTTS", "OU_1.5", "OU_2.5", "OU_3.5", "DNB"}

    def __init__(self, config: ComparatorConfig | None = None) -> None:
        self.config = config or ComparatorConfig()

    def _filter_active_fixtures(self, df: pd.DataFrame, grace_minutes: int = 15) -> pd.DataFrame:
        if df.empty or "start_time" not in df.columns:
            return df
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=grace_minutes)).strftime("%Y-%m-%d %H:%M:%S")
        return df[df["start_time"].astype(str) >= cutoff].copy()

    def match_fixtures(
        self,
        betika_fx: pd.DataFrame,
        odibets_fx: pd.DataFrame,
    ) -> pd.DataFrame:
        betika_fx = self._filter_active_fixtures(betika_fx)
        odibets_fx = self._filter_active_fixtures(odibets_fx)

        b_id_col = "parent_match_id" if "parent_match_id" in betika_fx.columns else betika_fx.columns[0]
        o_id_col = "parent_match_id" if "parent_match_id" in odibets_fx.columns else odibets_fx.columns[0]

        b_by_pid = {}
        if "parent_match_id" in betika_fx.columns:
            b_by_pid = {
                str(r["parent_match_id"]).strip(): r
                for _, r in betika_fx.iterrows()
                if pd.notna(r.get("parent_match_id")) and str(r.get("parent_match_id")).strip() != ""
            }

        paired_rows = []
        used_b_ids = set()

        for _, orow in odibets_fx.iterrows():
            pid = str(orow.get("parent_match_id", "")).strip()
            matched_b = b_by_pid.get(pid) if pid else None
            conf = 1.0 if matched_b is not None else 0.0

            if matched_b is None:
                o_date = str(orow["start_time"])[:10]
                cand = betika_fx[betika_fx["start_time"].astype(str).str.startswith(o_date)]
                best_score, best_row = 0.0, None
                for _, brow in cand.iterrows():
                    if str(brow[b_id_col]) in used_b_ids:
                        continue
                    sc = (_sim(orow["home_team"], brow["home_team"]) + _sim(orow["away_team"], brow["away_team"])) / 2.0
                    if sc > best_score:
                        best_score, best_row = sc, brow
                if best_score >= self.config.TEAM_SIMILARITY_CUTOFF:
                    matched_b = best_row
                    conf = round(best_score, 3)

            if matched_b is not None:
                b_mid = str(matched_b[b_id_col])
                if b_mid in used_b_ids:
                    continue
                used_b_ids.add(b_mid)
                o_mid = str(orow[o_id_col])
                uid = f"{b_mid}_{o_mid}"
                paired_rows.append({
                    "unified_match_id": uid,
                    "pair_id": uid,
                    "parent_match_id": pid or b_mid,
                    "betika_match_id": b_mid,
                    "odibets_match_id": o_mid,
                    "start_time": str(matched_b["start_time"]),
                    "category": str(matched_b.get("category", "")),
                    "competition": str(matched_b.get("competition", "")),
                    "home_team": str(matched_b["home_team"]),
                    "away_team": str(matched_b["away_team"]),
                    "betika_home_raw": str(matched_b["home_team"]),
                    "betika_away_raw": str(matched_b["away_team"]),
                    "match_confidence": conf,
                    "match": f"{matched_b['home_team']} vs {matched_b['away_team']}",
                })

        return pd.DataFrame(paired_rows)

    pair_fixtures = match_fixtures
