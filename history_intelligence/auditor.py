"""SQLite-backed Prediction Tracker & Self-Auditing Engine."""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any, Dict

import pandas as pd

from .config import DB_PATH
from .history_client import HistoryDataClient


def _evaluate_outcome(market: str, outcome: str, hg: int, ag: int) -> str:
    mkt = str(market or "").upper().strip()
    out = str(outcome or "").upper().strip()
    tot = hg + ag

    if mkt == "1X2":
        if out == "HOME":
            return "WON" if hg > ag else "LOST"
        if out == "DRAW":
            return "WON" if hg == ag else "LOST"
        if out == "AWAY":
            return "WON" if ag > hg else "LOST"
    elif mkt == "DOUBLE_CHANCE":
        if out == "1X":
            return "WON" if hg >= ag else "LOST"
        if out == "X2":
            return "WON" if ag >= hg else "LOST"
        if out == "12":
            return "WON" if hg != ag else "LOST"
    elif mkt == "BTTS":
        both = (hg >= 1 and ag >= 1)
        if out == "YES":
            return "WON" if both else "LOST"
        if out == "NO":
            return "WON" if not both else "LOST"
    elif mkt in {"OVER_UNDER_1_5", "OU_1.5"}:
        return "WON" if (tot >= 2 if out == "OVER" else tot < 2) else "LOST"
    elif mkt in {"OVER_UNDER_2_5", "OU_2.5"}:
        return "WON" if (tot >= 3 if out == "OVER" else tot < 3) else "LOST"
    elif mkt in {"OVER_UNDER_3_5", "OU_3.5"}:
        return "WON" if (tot >= 4 if out == "OVER" else tot < 4) else "LOST"
    elif mkt == "DNB":
        if hg == ag:
            return "VOID"
        if out == "HOME":
            return "WON" if hg > ag else "LOST"
        if out == "AWAY":
            return "WON" if ag > hg else "LOST"
    return "PENDING"


def log_and_audit_predictions(
    pred_df: pd.DataFrame,
    client: HistoryDataClient,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """Logs new predictions to SQLite, grades completed fixtures, and returns audit KPIs."""
    now_iso = dt.datetime.utcnow().isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS prediction_audit_log (
                pick_key TEXT PRIMARY KEY,
                match_date TEXT,
                start_time TEXT,
                match_name TEXT,
                home_team TEXT,
                away_team TEXT,
                standard_market TEXT,
                standard_outcome TEXT,
                best_odd REAL,
                best_bookmaker TEXT,
                brain_prob_pct REAL,
                edge_pct REAL,
                tier TEXT,
                status TEXT DEFAULT 'PENDING',
                final_score TEXT,
                profit_units REAL DEFAULT 0.0,
                logged_at TEXT
            )
        """)

        if pred_df is not None and not pred_df.empty:
            for _, r in pred_df.iterrows():
                m_date = str(r["start_time"])[:10]
                p_key = f"{m_date}_{r['match']}_{r['standard_market']}_{r['standard_outcome']}"
                conn.execute(
                    """INSERT OR IGNORE INTO prediction_audit_log
                       (pick_key, match_date, start_time, match_name, home_team, away_team,
                        standard_market, standard_outcome, best_odd, best_bookmaker,
                        brain_prob_pct, edge_pct, tier, status, logged_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)""",
                    (
                        p_key,
                        m_date,
                        str(r["start_time"]),
                        str(r["match"]),
                        str(r["home_team"]),
                        str(r["away_team"]),
                        str(r["standard_market"]),
                        str(r["standard_outcome"]),
                        float(r["best_odd"]),
                        str(r["best_bookmaker"]),
                        float(r["brain_prob_pct"]),
                        float(r.get("edge_pct", 0.0)),
                        str(r.get("tier", "")),
                        now_iso,
                    ),
                )

        pending_rows = conn.execute(
            """SELECT pick_key, home_team, away_team, match_date, standard_market, standard_outcome, best_odd
               FROM prediction_audit_log WHERE status = 'PENDING'"""
        ).fetchall()

        for p_key, h_team, a_team, m_date, mkt, out, odd in pending_rows:
            score = client.get_completed_score(h_team, a_team, m_date)
            if score is None:
                continue
            hg, ag = score
            outcome_status = _evaluate_outcome(mkt, out, hg, ag)
            if outcome_status == "PENDING":
                continue
            pnl = (float(odd) - 1.0) if outcome_status == "WON" else (-1.0 if outcome_status == "LOST" else 0.0)
            conn.execute(
                """UPDATE prediction_audit_log
                   SET status = ?, final_score = ?, profit_units = ?
                   WHERE pick_key = ?""",
                (outcome_status, f"{hg}-{ag}", round(pnl, 3), p_key),
            )

        total_tracked = conn.execute("SELECT COUNT(*) FROM prediction_audit_log").fetchone()[0]
        won = conn.execute("SELECT COUNT(*) FROM prediction_audit_log WHERE status = 'WON'").fetchone()[0]
        lost = conn.execute("SELECT COUNT(*) FROM prediction_audit_log WHERE status = 'LOST'").fetchone()[0]
        pending_count = conn.execute("SELECT COUNT(*) FROM prediction_audit_log WHERE status = 'PENDING'").fetchone()[0]
        net_units = conn.execute(
            "SELECT COALESCE(SUM(profit_units), 0.0) FROM prediction_audit_log WHERE status IN ('WON', 'LOST')"
        ).fetchone()[0]

    graded_count = won + lost
    win_rate = (won / graded_count * 100.0) if graded_count > 0 else 0.0
    roi = (net_units / graded_count * 100.0) if graded_count > 0 else 0.0

    return {
        "total_tracked": int(total_tracked),
        "graded_count": int(graded_count),
        "pending_count": int(pending_count),
        "won": int(won),
        "lost": int(lost),
        "win_rate_pct": round(win_rate, 1),
        "net_units": round(float(net_units), 2),
        "roi_pct": round(roi, 1),
    }
