"""Multi-Market Brain + Heart Verdict Engine (Dixon-Coles Bivariate Poisson + Strict +EV Filtering)."""

from __future__ import annotations

import math
import sqlite3
from typing import Any, Dict, List, Tuple

import pandas as pd

from .config import BETIKA_DB_PATH, ODIBETS_DB_PATH
from .history_client import HistoryDataClient


def _poisson_pmf(lam: float, k: int) -> float:
    lam = max(0.05, min(lam, 6.0))
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def _dixon_coles_tau(hg: int, ag: int, home_xg: float, away_xg: float, rho: float = -0.11) -> float:
    """Dixon-Coles (1997) low-score dependency correction for 0-0, 1-0, 0-1, and 1-1."""
    if hg == 0 and ag == 0:
        return max(0.01, 1.0 - (home_xg * away_xg * rho))
    if hg == 0 and ag == 1:
        return max(0.01, 1.0 + (home_xg * rho))
    if hg == 1 and ag == 0:
        return max(0.01, 1.0 + (away_xg * rho))
    if hg == 1 and ag == 1:
        return max(0.01, 1.0 - rho)
    return 1.0


def compute_bivariate_probs(home_xg: float, away_xg: float) -> Dict[Tuple[str, str], float]:
    """Computes Dixon-Coles adjusted bivariate Poisson outcome probabilities."""
    p_home = p_draw = p_away = 0.0
    p_btts_yes = 0.0
    p_o15 = p_u15 = 0.0
    p_o25 = p_u25 = 0.0
    p_o35 = p_u35 = 0.0
    norm_mass = 0.0

    grid = []
    for hg in range(9):
        ph = _poisson_pmf(home_xg, hg)
        for ag in range(9):
            pa = _poisson_pmf(away_xg, ag)
            tau = _dixon_coles_tau(hg, ag, home_xg, away_xg)
            p = ph * pa * tau
            grid.append((hg, ag, p))
            norm_mass += p

    inv_mass = 1.0 / max(1e-9, norm_mass)
    for hg, ag, raw_p in grid:
        p = raw_p * inv_mass
        if hg > ag:
            p_home += p
        elif hg == ag:
            p_draw += p
        else:
            p_away += p

        if hg >= 1 and ag >= 1:
            p_btts_yes += p
        if (hg + ag) >= 2:
            p_o15 += p
        else:
            p_u15 += p
        if (hg + ag) >= 3:
            p_o25 += p
        else:
            p_u25 += p
        if (hg + ag) >= 4:
            p_o35 += p
        else:
            p_u35 += p

    return {
        ("1X2", "HOME"): p_home,
        ("1X2", "DRAW"): p_draw,
        ("1X2", "AWAY"): p_away,
        ("DOUBLE_CHANCE", "1X"): p_home + p_draw,
        ("DOUBLE_CHANCE", "X2"): p_away + p_draw,
        ("DOUBLE_CHANCE", "12"): p_home + p_away,
        ("BTTS", "YES"): p_btts_yes,
        ("BTTS", "NO"): 1.0 - p_btts_yes,
        ("OVER_UNDER_1_5", "OVER"): p_o15,
        ("OVER_UNDER_1_5", "UNDER"): p_u15,
        ("OVER_UNDER_2_5", "OVER"): p_o25,
        ("OVER_UNDER_2_5", "UNDER"): p_u25,
        ("OVER_UNDER_3_5", "OVER"): p_o35,
        ("OVER_UNDER_3_5", "UNDER"): p_u35,
        ("DNB", "HOME"): p_home / max(1e-6, (p_home + p_away)),
        ("DNB", "AWAY"): p_away / max(1e-6, (p_home + p_away)),
    }


def _normalize_row_market(mkt: str, spec: str, out: str, home: str, away: str) -> Tuple[str, str]:
    m = f"{str(mkt or '')} {str(spec or '')}".upper().strip()
    o = str(out or "").upper().strip()
    h_up, a_up = home.upper().strip(), away.upper().strip()

    banned_tokens = ("HALF", "1ST", "2ND", "HT", "1H", "2H", "TEAM", "HOME", "AWAY", "CORNER", "CARD", "BOOKING", "EXACT", "MULTI", "CLEAN")
    if any(tok in m for tok in banned_tokens):
        return "IGNORE", o
    if (h_up and len(h_up) >= 4 and h_up in m) or (a_up and len(a_up) >= 4 and a_up in m):
        return "IGNORE", o

    if m.startswith("1X2") or any(k in m for k in ("MATCH_WINNER", "FULL_TIME_RESULT", "3_WAY", "3 WAY")):
        cm = "1X2"
        co = (
            "HOME"
            if (o in {"1", "HOME", "W1"} or o == h_up)
            else ("DRAW" if o in {"X", "DRAW", "D"} else ("AWAY" if (o in {"2", "AWAY", "W2"} or o == a_up) else o))
        )
    elif "DOUBLE" in m or m.startswith("DC"):
        cm = "DOUBLE_CHANCE"
        oc = o.replace("/", "").replace(" ", "")
        co = (
            "1X"
            if oc in {"1X", "HOMEDRAW", f"{h_up}DRAW"}
            else ("X2" if oc in {"X2", "2X", "DRAWAWAY", f"DRAW{a_up}"} else ("12" if oc in {"12", "HOMEAWAY", f"{h_up}{a_up}"} else oc))
        )
    elif "BTTS" in m or "BOTH_TEAMS" in m or "BOTH TEAMS" in m or m.startswith("GG"):
        cm = "BTTS"
        co = "YES" if o in {"YES", "GG", "Y"} else ("NO" if o in {"NO", "NG", "N"} else o)
    elif "1.5" in m and any(k in m for k in ("OU", "OVER", "UNDER", "TOTAL", "GOAL")):
        cm = "OVER_UNDER_1_5"
        co = "OVER" if "OVER" in o or o.startswith("O") else "UNDER"
    elif "2.5" in m and any(k in m for k in ("OU", "OVER", "UNDER", "TOTAL", "GOAL")):
        cm = "OVER_UNDER_2_5"
        co = "OVER" if "OVER" in o or o.startswith("O") else "UNDER"
    elif "3.5" in m and any(k in m for k in ("OU", "OVER", "UNDER", "TOTAL", "GOAL")):
        cm = "OVER_UNDER_3_5"
        co = "OVER" if "OVER" in o or o.startswith("O") else "UNDER"
    elif "DRAW NO BET" in m or "DRAW_NO_BET" in m or m.startswith("DNB"):
        cm = "DNB"
        co = "HOME" if (o in {"1", "HOME"} or o == h_up) else "AWAY"
    else:
        cm, co = str(mkt or "").upper().strip(), o
    return cm, co


def _load_all_bookie_markets() -> pd.DataFrame:
    rows = []
    query = """
        SELECT
            f.home_team,
            f.away_team,
            f.start_time,
            m.standard_market,
            m.market_name,
            m.specifier,
            m.standard_outcome,
            m.odds
        FROM market_odds m
        INNER JOIN fixtures f ON CAST(m.parent_match_id AS TEXT) = CAST(f.parent_match_id AS TEXT)
        WHERE LOWER(COALESCE(m.market_name, '')) NOT LIKE '%half%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%1st%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%2nd%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%ht%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%1h%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%2h%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%team%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%home%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%away%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%corner%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%booking%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%card%'
          AND LOWER(COALESCE(m.market_name, '')) NOT LIKE '%exact%'
    """
    for bookie, db_path in [("Betika", BETIKA_DB_PATH), ("OdiBets", ODIBETS_DB_PATH)]:
        try:
            with sqlite3.connect(db_path) as conn:
                df = pd.read_sql_query(query, conn)
        except Exception:
            continue

        if df.empty:
            continue

        df["bookmaker"] = bookie
        df["odd_val"] = pd.to_numeric(df["odds"], errors="coerce")
        rows.append(df)

    if not rows:
        return pd.DataFrame()

    raw_df = pd.concat(rows, ignore_index=True)
    norm = [
        _normalize_row_market(
            r["standard_market"] or r["market_name"],
            r["specifier"],
            r["standard_outcome"],
            r["home_team"],
            r["away_team"],
        )
        for _, r in raw_df.iterrows()
    ]
    raw_df["cm"] = [n[0] for n in norm]
    raw_df["co"] = [n[1] for n in norm]
    return raw_df


def _market_implied_xg(intel_sub: pd.DataFrame, match_raw_df: pd.DataFrame) -> Tuple[float, float]:
    """Calibrates total expected goals from OU_2.5 prices and splits Home/Away share via 1X2."""
    total_xg = 2.68
    ou25_rows = pd.DataFrame()
    if not match_raw_df.empty:
        ou25_rows = match_raw_df[match_raw_df["cm"] == "OVER_UNDER_2_5"]
    if ou25_rows.empty:
        ou25_rows = intel_sub[intel_sub["standard_market"].isin(["OU_2.5", "OVER_UNDER_2_5"])]
        if not ou25_rows.empty:
            ou25_rows = ou25_rows.rename(columns={"standard_outcome": "co", "best_odd": "odd_val"})

    if not ou25_rows.empty:
        ov = ou25_rows[ou25_rows["co"] == "OVER"]["odd_val"].dropna()
        un = ou25_rows[ou25_rows["co"] == "UNDER"]["odd_val"].dropna()
        if not ov.empty and not un.empty:
            p_o = 1.0 / float(ov.mean())
            p_u = 1.0 / float(un.mean())
            fair_over = p_o / max(1e-6, (p_o + p_u))
            # Maps fair Over 2.5 probability (0.35 - 0.72) to realistic total xG (1.95 - 3.55)
            total_xg = max(1.90, min(3.65, 1.35 + (2.75 * fair_over)))

    r_1x2 = intel_sub[intel_sub["standard_market"] == "1X2"]
    if not r_1x2.empty:
        h_rows = r_1x2[r_1x2["standard_outcome"] == "HOME"]
        a_rows = r_1x2[r_1x2["standard_outcome"] == "AWAY"]
        if not h_rows.empty and not a_rows.empty:
            ho = float(h_rows.iloc[0]["best_odd"])
            ao = float(a_rows.iloc[0]["best_odd"])
            p_h_raw, p_a_raw = 1.0 / max(1.10, ho), 1.0 / max(1.10, ao)
            share_h = p_h_raw / max(0.01, (p_h_raw + p_a_raw))
            w_h = 0.22 + (0.56 * share_h)
            return round(total_xg * w_h, 2), round(total_xg * (1.0 - w_h), 2)

    return round(total_xg * 0.54, 2), round(total_xg * 0.46, 2)


def _is_realistic_market_odd(mkt: str, out: str, odd: float) -> bool:
    if mkt == "OVER_UNDER_1_5" and out == "OVER":
        return 1.22 <= odd <= 1.56
    if mkt == "OVER_UNDER_3_5" and out == "UNDER":
        return 1.24 <= odd <= 1.55
    return 1.28 <= odd <= 2.30


def _market_strength_bonus(mkt: str, out: str, prob: float, edge_pct: float, has_history: bool) -> Tuple[bool, float]:
    hist_boost = 2.5 if has_history else 0.0
    if mkt == "DOUBLE_CHANCE":
        if out in {"1X", "X2"}:
            return (prob >= 0.62), 4.0 + hist_boost
        return (prob >= 0.68), 2.0 + hist_boost
    if mkt == "OVER_UNDER_1_5" and out == "OVER":
        return (prob >= 0.68), 3.5 + hist_boost
    if mkt == "DNB" and out in {"HOME", "AWAY"}:
        return (prob >= 0.59), 3.2 + hist_boost
    if mkt == "OVER_UNDER_2_5":
        return (prob >= 0.56), 2.8 + hist_boost
    if mkt == "1X2" and out in {"HOME", "AWAY"}:
        return (prob >= 0.56), 2.5 + hist_boost
    if mkt == "BTTS":
        return (prob >= 0.56), 2.2 + hist_boost
    if mkt == "OVER_UNDER_3_5":
        # Strict gate so UNDER 3.5 only triggers on genuine defensive mismatches with positive edge
        return (prob >= 0.80 and edge_pct >= 1.2), -2.5 + (hist_boost * 0.3)
    return False, 0.0


def build_unified_predictions(
    intel_df: pd.DataFrame,
    client: HistoryDataClient,
) -> pd.DataFrame:
    if intel_df is None or intel_df.empty:
        return pd.DataFrame()

    raw_markets_df = _load_all_bookie_markets()
    allowed_markets = {
        "1X2",
        "DOUBLE_CHANCE",
        "OVER_UNDER_1_5",
        "OVER_UNDER_2_5",
        "OVER_UNDER_3_5",
        "BTTS",
        "DNB",
    }
    verdicts = []

    for match_name, grp in intel_df.groupby("match", sort=False):
        first = grp.iloc[0]
        home_team = str(first["home_team"])
        away_team = str(first["away_team"])

        match_raw_sub = pd.DataFrame()
        if not raw_markets_df.empty:
            match_raw_sub = raw_markets_df[
                (raw_markets_df["home_team"] == home_team) & (raw_markets_df["away_team"] == away_team)
            ]

        mkt_h_xg, mkt_a_xg = _market_implied_xg(grp, match_raw_sub)
        hist_info = client.analyze_fixture(home_team, away_team, mkt_h_xg, mkt_a_xg)

        home_xg = hist_info["home_xg"]
        away_xg = hist_info["away_xg"]
        history_status = hist_info["history_status"]
        brain_evidence = hist_info["brain_evidence"]
        has_history = history_status in {"FULL_HISTORY", "PARTIAL_HISTORY"}

        probs = compute_bivariate_probs(home_xg, away_xg)

        cands: Dict[Tuple[str, str], dict] = {}
        for _, r in grp.iterrows():
            raw_mkt = str(r["standard_market"])
            norm_mkt = raw_mkt.replace("OU_", "OVER_UNDER_").replace(".", "_") if raw_mkt.startswith("OU_") else raw_mkt
            key = (norm_mkt, str(r["standard_outcome"]))
            b_o, o_o, best_o = float(r["betika_odd"]), float(r["odibets_odd"]), float(r["best_odd"])
            cands[key] = {
                "standard_market": key[0],
                "standard_outcome": key[1],
                "betika_odd": round(b_o, 2),
                "odibets_odd": round(o_o, 2),
                "best_odd": round(best_o, 2),
                "best_bookmaker": str(r["best_bookmaker"]),
                "fair_prob_pct": float(r.get("fair_prob_pct", 100.0 / max(1.01, best_o))),
                "signal_flags": str(r.get("signal_flags", "NORMAL")),
                "fact_comment": str(r.get("fact_comment", "")),
            }

        if not match_raw_sub.empty:
            sub = match_raw_sub[match_raw_sub["cm"].isin(allowed_markets)].dropna(subset=["odd_val"])
            for (cm, co), mgrp in sub.groupby(["cm", "co"]):
                if (cm, co) in cands:
                    continue
                b_rows = mgrp[mgrp["bookmaker"] == "Betika"]
                o_rows = mgrp[mgrp["bookmaker"] == "OdiBets"]
                b_odd = float(b_rows["odd_val"].max()) if not b_rows.empty else 0.0
                o_odd = float(o_rows["odd_val"].max()) if not o_rows.empty else 0.0

                if b_odd <= 1.05 and o_odd <= 1.05:
                    continue

                if b_odd > 1.05 and o_odd > 1.05:
                    best_odd = max(b_odd, o_odd)
                    best_bk = "Betika" if b_odd > o_odd else ("OdiBets" if o_odd > b_odd else "Equal (Both)")
                    comment = f"Cross-bookie consensus ({b_odd:.2f} vs {o_odd:.2f}); {best_bk} leads at {best_odd:.2f}."
                    flag = "MULTI_MARKET_SCAN"
                elif b_odd > 1.05:
                    best_odd = b_odd
                    best_bk = "Betika"
                    comment = f"Betika single-bookie line at {b_odd:.2f} (not listed on OdiBets summary)."
                    flag = "SINGLE_BOOK_BETIKA"
                else:
                    best_odd = o_odd
                    best_bk = "OdiBets"
                    comment = f"OdiBets single-bookie line at {o_odd:.2f} (not listed on Betika summary)."
                    flag = "SINGLE_BOOK_ODIBETS"

                cands[(cm, co)] = {
                    "standard_market": cm,
                    "standard_outcome": co,
                    "betika_odd": round(b_odd, 2),
                    "odibets_odd": round(o_odd, 2),
                    "best_odd": round(best_odd, 2),
                    "best_bookmaker": best_bk,
                    "fair_prob_pct": round(100.0 / best_odd, 2),
                    "signal_flags": flag,
                    "fact_comment": comment,
                }

        scored = []
        for c in cands.values():
            mkt, out = c["standard_market"], c["standard_outcome"]
            model_prob = probs.get((mkt, out))
            if model_prob is None:
                continue

            best_odd = c["best_odd"]
            if not _is_realistic_market_odd(mkt, out, best_odd):
                continue

            fair_prob = c["fair_prob_pct"] / 100.0
            w_model = 0.60 if history_status == "FULL_HISTORY" else (0.50 if history_status == "PARTIAL_HISTORY" else 0.40)
            blended_prob = (w_model * model_prob) + ((1.0 - w_model) * fair_prob)
            edge_pct = (blended_prob - fair_prob) * 100.0

            passes, strength_bonus = _market_strength_bonus(mkt, out, blended_prob, edge_pct, has_history)
            if not passes:
                continue

            ev_pct = ((blended_prob * best_odd) - 1.0) * 100.0
            score = (blended_prob * 100.0) + (edge_pct * 1.15) + strength_bonus
            scored.append((score, blended_prob, edge_pct, ev_pct, c))

        if not scored:
            continue

        scored.sort(key=lambda x: x[0], reverse=True)
        _, best_prob, edge_pct, ev_pct, win_c = scored[0]

        if edge_pct >= 3.5 and best_prob >= 0.62 and has_history:
            tier = "TIER 1: MAX CONVICTION"
        elif edge_pct >= 1.2 and best_prob >= 0.56:
            tier = "TIER 2: VALUE EDGE"
        else:
            tier = "TIER 3: SOLID LEAN"

        verdicts.append({
            "start_time": first["start_time"],
            "match_date": str(first["start_time"])[:10],
            "category": first.get("category", ""),
            "competition": first.get("competition", ""),
            "match": match_name,
            "home_team": home_team,
            "away_team": away_team,
            "history_status": history_status,
            "standard_market": win_c["standard_market"],
            "standard_outcome": win_c["standard_outcome"],
            "betika_odd": win_c["betika_odd"],
            "odibets_odd": win_c["odibets_odd"],
            "best_odd": win_c["best_odd"],
            "best_bookmaker": win_c["best_bookmaker"],
            "brain_prob_pct": round(best_prob * 100.0, 1),
            "edge_pct": round(edge_pct, 2),
            "ev_pct": round(ev_pct, 2),
            "tier": tier,
            "home_xg": round(home_xg, 2),
            "away_xg": round(away_xg, 2),
            "xg_projection": f"{home_xg:.2f} - {away_xg:.2f}",
            "brain_evidence": brain_evidence,
            "market_comment": win_c["fact_comment"],
            "heart_comment": win_c["fact_comment"],
            "signal_flags": f"{win_c['signal_flags']} | {history_status}",
        })

    out_df = pd.DataFrame(verdicts)
    if not out_df.empty:
        out_df = out_df.sort_values(by=["start_time", "brain_prob_pct"], ascending=[True, False]).reset_index(drop=True)
    return out_df


def build_daily_3plus_combos(
    pred_df: pd.DataFrame,
    target_odds: float = 3.00,
    max_legs: int = 4,
) -> List[Dict[str, Any]]:
    """Builds Daily 3.00+ slips prioritizing history-verified, positive-EV legs with strict market diversity."""
    if pred_df is None or pred_df.empty:
        return []

    df = pred_df.copy()
    df["match_date"] = df["start_time"].astype(str).str[:10]
    df["hist_rank"] = df.get("history_status", "NO_HISTORY").map(
        {"FULL_HISTORY": 2, "PARTIAL_HISTORY": 1, "NO_HISTORY": 0}
    ).fillna(0)
    df["pos_ev"] = (df.get("ev_pct", 0.0) >= 0.0).astype(int)

    daily_slips: List[Dict[str, Any]] = []
    for match_date, day_grp in df.groupby("match_date", sort=True):
        verified_pool = day_grp[(day_grp["hist_rank"] >= 1) & (day_grp["pos_ev"] == 1)]
        pool_source = verified_pool if len(verified_pool) >= 2 else day_grp
        pool = pool_source.sort_values(
            by=["pos_ev", "hist_rank", "ev_pct", "brain_prob_pct"],
            ascending=[False, False, False, False],
        ).copy()

        selected_legs = []
        used_markets: Dict[str, int] = {}
        comb_odd = 1.0
        joint_prob = 1.0

        for _, row in pool.iterrows():
            if len(selected_legs) >= max_legs or comb_odd >= target_odds:
                break
            mkt = str(row["standard_market"])
            if used_markets.get(mkt, 0) >= 1:
                continue
            odd = float(row["best_odd"])
            prob = float(row["brain_prob_pct"]) / 100.0
            selected_legs.append(row.to_dict())
            used_markets[mkt] = used_markets.get(mkt, 0) + 1
            comb_odd *= odd
            joint_prob *= prob

        if comb_odd < target_odds and len(selected_legs) < max_legs:
            chosen_matches = {leg["match"] for leg in selected_legs}
            broad_pool = day_grp.sort_values(
                by=["pos_ev", "hist_rank", "ev_pct", "brain_prob_pct"],
                ascending=[False, False, False, False],
            )
            for _, row in broad_pool.iterrows():
                if len(selected_legs) >= max_legs or comb_odd >= target_odds:
                    break
                mkt = str(row["standard_market"])
                # Enforce market diversity in fallback loop too so slips never stack 3x UNDER 3.5
                if row["match"] in chosen_matches or used_markets.get(mkt, 0) >= 1:
                    continue
                odd = float(row["best_odd"])
                prob = float(row["brain_prob_pct"]) / 100.0
                selected_legs.append(row.to_dict())
                chosen_matches.add(row["match"])
                used_markets[mkt] = used_markets.get(mkt, 0) + 1
                comb_odd *= odd
                joint_prob *= prob

        if len(selected_legs) >= 2 and comb_odd >= 2.75:
            selected_legs.sort(key=lambda x: str(x["start_time"]))
            daily_slips.append({
                "match_date": match_date,
                "date": match_date,
                "combined_odds": round(comb_odd, 2),
                "joint_confidence_pct": round(joint_prob * 100.0, 1),
                "legs": selected_legs,
            })

    return daily_slips
