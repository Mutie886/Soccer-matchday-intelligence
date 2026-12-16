from typing import Dict, List, Tuple
import pandas as pd
from .config import ComparatorConfig
from .matcher import canonicalize_market_outcome, FixtureMatcher


class MarketIntelligenceAnalyzer:
    """
    The 'Heart' of the system:
    - Canonicalizes all 7 core markets across Betika & OdiBets before merging.
    - Strips bookmaker overround (vig) to extract true consensus market-implied probabilities.
    - Detects steam moves, cross-book divergence, public favorite traps, and arbitrage.
    """

    def __init__(self, config: ComparatorConfig):
        self.config = config

    def _compute_vig_free_probs(self, odds_list: List[float]) -> Tuple[float, List[float]]:
        """Removes bookmaker margin to expose the true implied probabilities."""
        valid = [o for o in odds_list if o and o > 1.0]
        if len(valid) < 2:
            raw_probs = [round((1.0 / o) * 100, 2) if o and o > 1.0 else 0.0 for o in odds_list]
            return 0.0, raw_probs

        inv_sum = sum(1.0 / o for o in valid)
        overround_pct = round((inv_sum - 1.0) * 100, 2)
        fair_probs = [
            round(((1.0 / o) / inv_sum) * 100, 2) if o and o > 1.0 else 0.0
            for o in odds_list
        ]
        return overround_pct, fair_probs

    def analyze_shared_markets(
        self,
        paired_df: pd.DataFrame,
        betika_odds_df: pd.DataFrame,
        odi_odds_df: pd.DataFrame,
    ) -> pd.DataFrame:
        if paired_df.empty:
            return pd.DataFrame()

        b_map = betika_odds_df.copy()
        b_map["parent_match_id"] = b_map["parent_match_id"].astype(str)

        o_map = odi_odds_df.copy()
        o_map["parent_match_id"] = o_map["parent_match_id"].astype(str)

        comparison_rows: List[Dict] = []

        for _, fx in paired_df.iterrows():
            b_id = str(fx["betika_match_id"])
            o_id = str(fx["odibets_match_id"])
            home_team = str(fx["home_team"])
            away_team = str(fx["away_team"])

            b_sub = b_map[b_map["parent_match_id"] == b_id].copy()
            o_sub = o_map[o_map["parent_match_id"] == o_id].copy()
            if b_sub.empty or o_sub.empty:
                continue

            # Canonicalize both books identically so 1X2, DOUBLE_CHANCE, BTTS, OU_1.5/2.5/3.5, and DNB align cleanly
            b_canon = [
                canonicalize_market_outcome(r["standard_market"], r["standard_outcome"], r.get("outcome_key", ""), home_team, away_team)
                for _, r in b_sub.iterrows()
            ]
            b_sub["canon_market"] = [c[0] for c in b_canon]
            b_sub["canon_outcome"] = [c[1] for c in b_canon]
            b_sub = b_sub[b_sub["canon_market"].isin(FixtureMatcher.CORE_MARKETS)].drop_duplicates(
                subset=["canon_market", "canon_outcome"]
            )

            o_canon = [
                canonicalize_market_outcome(r["standard_market"], r["standard_outcome"], r.get("outcome_key", ""), home_team, away_team)
                for _, r in o_sub.iterrows()
            ]
            o_sub["canon_market"] = [c[0] for c in o_canon]
            o_sub["canon_outcome"] = [c[1] for c in o_canon]
            o_sub = o_sub[o_sub["canon_market"].isin(FixtureMatcher.CORE_MARKETS)].drop_duplicates(
                subset=["canon_market", "canon_outcome"]
            )

            merged = pd.merge(
                b_sub,
                o_sub,
                on=["canon_market", "canon_outcome"],
                suffixes=("_betika", "_odibets"),
                how="inner",
            )
            if merged.empty:
                continue

            for std_mkt, grp in merged.groupby("canon_market"):
                b_odds_vals = grp["odds_betika"].astype(float).tolist()
                o_odds_vals = grp["odds_odibets"].astype(float).tolist()
                best_odds_vals = [max(b, o) for b, o in zip(b_odds_vals, o_odds_vals)]

                b_vig, b_fair_probs = self._compute_vig_free_probs(b_odds_vals)
                o_vig, o_fair_probs = self._compute_vig_free_probs(o_odds_vals)
                best_vig, _ = self._compute_vig_free_probs(best_odds_vals)

                # Consensus fair probability = average of Betika & OdiBets vig-free probabilities
                consensus_fair_probs = [
                    round((bf + of) / 2.0, 2) if (bf > 0 and of > 0) else round(max(bf, of), 2)
                    for bf, of in zip(b_fair_probs, o_fair_probs)
                ]

                is_arbitrage = (len(best_odds_vals) >= 2 and best_vig < 0.0)

                for idx, (_, row) in enumerate(grp.iterrows()):
                    b_odd = float(row["odds_betika"])
                    o_odd = float(row["odds_odibets"])
                    o_prev = float(row.get("prev_odds") or o_odd)

                    best_odd = max(b_odd, o_odd)
                    best_book = "Betika" if b_odd > o_odd else ("OdiBets" if o_odd > b_odd else "Equal (Both)")
                    gap_pct = round(((best_odd - min(b_odd, o_odd)) / min(b_odd, o_odd)) * 100, 2)
                    odi_move_pct = round(((o_odd - o_prev) / o_prev) * 100, 2) if o_prev > 0 else 0.0

                    fair_prob = consensus_fair_probs[idx]
                    book_edge_pct = round(((fair_prob / 100.0) * best_odd - 1.0) * 100, 2)

                    flags: List[str] = []
                    reasons: List[str] = []

                    if is_arbitrage:
                        flags.append("ARBITRAGE_EDGE")
                        reasons.append(
                            f"Mathematical price inefficiency detected (combined market margin {best_vig}%): "
                            f"Betika and OdiBets disagree strongly on this market."
                        )

                    if odi_move_pct <= -self.config.STEAM_MOVE_THRESHOLD_PCT:
                        flags.append("SHARP_STEAM_DROP")
                        reasons.append(
                            f"Sharp money alert: OdiBets cut odds by {abs(odi_move_pct)}% (from {o_prev} to {o_odd}), "
                            f"indicating heavy informed backing or team news."
                        )
                    elif odi_move_pct >= self.config.STEAM_MOVE_THRESHOLD_PCT:
                        flags.append("DRIFTING_ODDS")
                        reasons.append(
                            f"Negative drift: OdiBets pushed odds up +{odi_move_pct}% (from {o_prev} to {o_odd}), "
                            f"signaling fading confidence or negative team news."
                        )

                    if gap_pct >= self.config.SIGNIFICANT_ODDS_GAP_PCT:
                        flags.append("BOOKMAKER_DISAGREEMENT")
                        reasons.append(
                            f"Major price split ({gap_pct}% gap): {best_book} offers {best_odd} vs {min(b_odd, o_odd)} on the rival site. "
                            f"Verify in Step 4 whether {best_book} is slow to adjust or baiting public money."
                        )
                    elif gap_pct <= 2.5:
                        flags.append("STRONG_CONSENSUS")
                        reasons.append(
                            f"Tight bookmaker agreement ({b_odd} vs {o_odd}, fair prob {fair_prob}%): "
                            f"both trading desks price this outcome consistently."
                        )

                    if best_odd <= self.config.HEAVY_FAVORITE_MAX_ODD and gap_pct >= 5.0:
                        flags.append("POTENTIAL_FAVORITE_TRAP")
                        reasons.append(
                            f"Caution on heavy favorite ({best_odd}): one bookmaker is shading the price noticeably higher—possible public trap; "
                            f"require H2H & injury verification before backing."
                        )

                    if max(b_vig, o_vig) >= self.config.HIGH_VIG_THRESHOLD_PCT:
                        flags.append("HIGH_BOOK_MARGIN")
                        reasons.append(
                            f"High bookmaker margin (Betika vig {b_vig}% | OdiBets vig {o_vig}%): "
                            f"traders added extra risk padding due to high match uncertainty."
                        )

                    if not reasons:
                        reasons.append(
                            f"Standard market pricing (fair probability {fair_prob}%); {best_book} offers the superior payout at {best_odd}."
                        )

                    comparison_rows.append({
                        "unified_match_id": fx["unified_match_id"],
                        "start_time": fx["start_time"],
                        "category": fx["category"],
                        "competition": fx["competition"],
                        "match": f"{home_team} vs {away_team}",
                        "home_team": home_team,
                        "away_team": away_team,
                        "standard_market": std_mkt,
                        "standard_outcome": row["canon_outcome"],
                        "betika_odd": b_odd,
                        "odibets_odd": o_odd,
                        "odibets_prev_odd": o_prev,
                        "best_odd": best_odd,
                        "best_bookmaker": best_book,
                        "odds_gap_pct": gap_pct,
                        "fair_prob_pct": fair_prob,
                        "book_edge_pct": book_edge_pct,
                        "betika_vig_pct": b_vig,
                        "odibets_vig_pct": o_vig,
                        "signal_flags": " | ".join(flags) if flags else "NORMAL",
                        "fact_comment": " ".join(reasons),
                    })

        return pd.DataFrame(comparison_rows)
