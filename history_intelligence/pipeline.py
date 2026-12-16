"""End-to-End Step 4 Orchestrator: History Sync -> Dixon-Coles Verdicts -> Daily Slips -> Audit -> PDF Magazine."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pandas as pd

from magazine_publisher.pdf_generator import generate_suku_magazine_pdf
from .auditor import log_and_audit_predictions
from .history_client import HistoryDataClient
from .verdict_engine import build_daily_3plus_combos, build_unified_predictions


def run_step4_brain_and_magazine(
    intel_df: pd.DataFrame,
    days_back: int = 21,
    target_combo_odds: float = 3.00,
    output_dir: str = "reports",
) -> Tuple[pd.DataFrame, List[Dict[str, Any]], Dict[str, Any], str]:
    """Runs the complete Step 4 pipeline and returns (pred_df, daily_combos, audit_report, pdf_path)."""
    client = HistoryDataClient()
    inserted = client.sync_recent_history(days_back=days_back)
    print(f"[History Sync] Added {inserted} new completed matches (Total cached: {len(client.matches)} matches).")

    pred_df = build_unified_predictions(intel_df, client)
    print(f"[Verdict Engine] Generated {len(pred_df)} value-filtered match verdicts.")

    daily_combos = build_daily_3plus_combos(pred_df, target_odds=target_combo_odds)
    print(f"[Combo Builder] Built {len(daily_combos)} Daily 3.00+ slips.")

    audit_report = log_and_audit_predictions(pred_df, client)
    print(
        f"[Self-Auditor] Tracked: {audit_report['total_tracked']} | "
        f"Settled: {audit_report['graded_count']} ({audit_report['won']}W-{audit_report['lost']}L) | "
        f"ROI: {audit_report['roi_pct']:+.1f}%"
    )

    pdf_path = generate_suku_magazine_pdf(
        pred_df=pred_df,
        daily_combos=daily_combos,
        audit_report=audit_report,
        output_dir=output_dir,
    )
    return pred_df, daily_combos, audit_report, pdf_path
