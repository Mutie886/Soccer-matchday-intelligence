"""Generates the branded, tabular @suku Matchday Intelligence PDF Magazine."""

from __future__ import annotations

import hashlib as _hashlib


def _py38_safe_md5(data=b"", **kwargs):
    return _hashlib.new("md5", data)


_hashlib.md5 = _py38_safe_md5

import datetime as dt
import os
from typing import Any, Dict, List

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _draw_suku_watermark(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    w, h = A4
    canvas.setStrokeColor(colors.Color(0.88, 0.90, 0.93, alpha=0.42))
    canvas.setLineWidth(1.2)
    canvas.circle(w / 2.0, h / 2.0, 70 * mm, stroke=1, fill=0)

    canvas.setFillColor(colors.Color(0.86, 0.89, 0.92, alpha=0.36))
    canvas.setFont("Helvetica-Bold", 46)
    canvas.translate(w / 2.0, h / 2.0)
    canvas.rotate(30)
    canvas.drawCentredString(0, 0, "@suku")
    canvas.restoreState()

    canvas.saveState()
    canvas.setFont("Helvetica-Bold", 8)
    canvas.setFillColor(colors.HexColor("#0F2942"))
    canvas.drawString(12 * mm, h - 10 * mm, "@suku MATCHDAY INTELLIGENCE")
    canvas.drawRightString(w - 12 * mm, h - 10 * mm, f"Page {doc.page}")
    canvas.setFont("Helvetica", 7.2)
    canvas.setFillColor(colors.HexColor("#5A6872"))
    canvas.drawString(12 * mm, 8.5 * mm, "Published by @suku Empirical Odds Discrepancy & Dixon-Coles History Engine")
    canvas.drawRightString(w - 12 * mm, 8.5 * mm, "Gamble Responsibly (18+)")
    canvas.restoreState()


def _hist_badge(status: str) -> str:
    st = str(status or "NO_HISTORY").upper()
    if st == "FULL_HISTORY":
        return '<font color="#0E6245"><b>[FULL HISTORY]</b></font>'
    if st == "PARTIAL_HISTORY":
        return '<font color="#9A6700"><b>[PARTIAL HISTORY]</b></font>'
    return '<font color="#B42318"><b>[NO HISTORY — ODDS ONLY]</b></font>'


def generate_suku_magazine_pdf(
    pred_df: pd.DataFrame,
    daily_combos: List[Dict[str, Any]],
    audit_report: Dict[str, Any],
    output_dir: str = "reports",
) -> str:
    os.makedirs(output_dir, exist_ok=True)
    today_str = dt.date.today().isoformat()
    pdf_path = os.path.join(output_dir, f"suku_Matchday_Magazine_{today_str}.pdf")

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=15 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_st = ParagraphStyle("SukuTitle", parent=styles["Heading1"], fontSize=18, textColor=colors.white, spaceAfter=2)
    sub_st = ParagraphStyle("SukuSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#DCE6F1"), spaceAfter=0)
    sec_st = ParagraphStyle("SukuSec", parent=styles["Heading2"], fontSize=11.5, textColor=colors.HexColor("#0F2942"), spaceBefore=8, spaceAfter=5)
    day_hdr_st = ParagraphStyle("DayHdr", parent=styles["Heading3"], fontSize=10.5, textColor=colors.white, spaceBefore=0, spaceAfter=0)
    slip_hdr_st = ParagraphStyle("SlipHdr", parent=styles["Normal"], fontSize=8.5, textColor=colors.white)
    cell_st = ParagraphStyle("CellSt", parent=styles["Normal"], fontSize=7.4, leading=9.4, textColor=colors.HexColor("#102030"))
    cell_ctr = ParagraphStyle("CellCtr", parent=cell_st, alignment=1)
    hdr_ctr = ParagraphStyle("HdrCtr", parent=cell_st, fontName="Helvetica-Bold", textColor=colors.white, alignment=1)
    hdr_left = ParagraphStyle("HdrLeft", parent=cell_st, fontName="Helvetica-Bold", textColor=colors.white, alignment=0)

    story: List[Any] = []

    min_d = str(pred_df["match_date"].min()) if not pred_df.empty else today_str
    max_d = str(pred_df["match_date"].max()) if not pred_df.empty else today_str
    banner = Table(
        [[
            Paragraph("@suku MATCHDAY INTELLIGENCE MAGAZINE", title_st),
        ], [
            Paragraph(f"Time-Decayed Form + Dixon-Coles xG + Multi-Bookie Discrepancies | Window: {min_d} to {max_d}", sub_st),
        ]],
        colWidths=[186 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0F2942")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (0, 0), 9),
        ("BOTTOMPADDING", (0, 1), (0, 1), 9),
    ]))
    story.append(banner)
    story.append(Spacer(1, 8))

    # 1. Self-Auditing Track Record Table
    story.append(Paragraph("1. @suku VERIFIED TRACK RECORD & SYSTEM AUDIT", sec_st))
    audit_tbl = Table(
        [
            [
                Paragraph("TOTAL TRACKED", hdr_ctr),
                Paragraph("SETTLED", hdr_ctr),
                Paragraph("WON / LOST", hdr_ctr),
                Paragraph("WIN RATE", hdr_ctr),
                Paragraph("NET PROFIT / ROI", hdr_ctr),
            ],
            [
                Paragraph(f"<b>{audit_report.get('total_tracked', 0)}</b> picks ({audit_report.get('pending_count', 0)} pending)", cell_ctr),
                Paragraph(f"<b>{audit_report.get('graded_count', 0)}</b> graded", cell_ctr),
                Paragraph(f"<b>{audit_report.get('won', 0)}W - {audit_report.get('lost', 0)}L</b>", cell_ctr),
                Paragraph(f"<b>{audit_report.get('win_rate_pct', 0.0)}%</b>", cell_ctr),
                Paragraph(f"<b>{audit_report.get('net_units', 0.0):+.2f}u</b> ({audit_report.get('roi_pct', 0.0):+.1f}%)", cell_ctr),
            ],
        ],
        colWidths=[42 * mm, 30 * mm, 34 * mm, 32 * mm, 48 * mm],
    )
    audit_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F8FAFC")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(audit_tbl)
    story.append(Spacer(1, 8))

    # 2. Daily 3.00+ Slips
    story.append(Paragraph("2. @suku SPECIAL DAILY 3.00+ ODDS SLIPS (PER MATCHDAY)", sec_st))
    for slip in daily_combos:
        slip_bar = Table(
            [[Paragraph(
                f"<b>MATCHDAY SLIP: {slip['match_date']}</b> &nbsp;|&nbsp; COMBINED ODDS: <b>{slip['combined_odds']:.2f}</b> &nbsp;|&nbsp; JOINT CONFIDENCE: <b>{slip['joint_confidence_pct']}%</b>",
                slip_hdr_st,
            )]],
            colWidths=[186 * mm],
        )
        slip_bar.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0E6245")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))

        rows = [[
            Paragraph("Kickoff", hdr_ctr),
            Paragraph("Fixture & History Status", hdr_left),
            Paragraph("Market Selection", hdr_left),
            Paragraph("Best Odd (Bookie)", hdr_ctr),
            Paragraph("Prob / EV / xG", hdr_ctr),
        ]]
        for leg in slip["legs"]:
            ev_v = float(leg.get("ev_pct", 0.0))
            ev_col = "#0E6245" if ev_v >= 0 else "#64748B"
            rows.append([
                Paragraph(f"<b>{str(leg['start_time'])[11:16]}</b>", cell_ctr),
                Paragraph(f"<b>{leg['match']}</b><br/>{_hist_badge(leg.get('history_status', 'NO_HISTORY'))}", cell_st),
                Paragraph(f"{leg['standard_market']}<br/><b>{leg['standard_outcome']}</b>", cell_st),
                Paragraph(f"<b>{float(leg['best_odd']):.2f}</b><br/>({leg['best_bookmaker']})", cell_ctr),
                Paragraph(
                    f"<b>{leg['brain_prob_pct']}%</b> | <font color='{ev_col}'>EV {ev_v:+.1f}%</font><br/>"
                    f"xG {leg['xg_projection']}",
                    cell_ctr,
                ),
            ])

        t = Table(rows, colWidths=[16 * mm, 64 * mm, 40 * mm, 32 * mm, 34 * mm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(KeepTogether([slip_bar, t, Spacer(1, 7)]))

    # 3. Full Chronological Matchday Intelligence Tables
    story.append(PageBreak())
    story.append(Paragraph("3. CHRONOLOGICAL MATCHDAY INTELLIGENCE TABLES (ASCENDING)", sec_st))

    if not pred_df.empty:
        for m_date, d_grp in pred_df.groupby("match_date", sort=True):
            day_banner = Table(
                [[Paragraph(f"MATCHDAY: {m_date} &nbsp;({len(d_grp)} Analyzed Fixtures — Sorted by Kickoff)", day_hdr_st)]],
                colWidths=[186 * mm],
            )
            day_banner.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0F2942")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))

            tbl_rows = [[
                Paragraph("Time", hdr_ctr),
                Paragraph("Match & History Tag", hdr_left),
                Paragraph("Selection & Best Odd", hdr_left),
                Paragraph("Bookie Split", hdr_ctr),
                Paragraph("Prob / Edge / EV", hdr_ctr),
                Paragraph("Deep History & Market Proof", hdr_left),
            ]]

            for _, r in d_grp.iterrows():
                edge_val = float(r.get("edge_pct", 0.0))
                ev_val = float(r.get("ev_pct", 0.0))
                edge_color = "#0E6245" if edge_val >= 0 else "#64748B"
                tbl_rows.append([
                    Paragraph(f"<b>{str(r['start_time'])[11:16]}</b>", cell_ctr),
                    Paragraph(f"<b>{r['match']}</b><br/>{_hist_badge(r['history_status'])}<br/><font size='6.6' color='#475569'>{r['tier']}</font>", cell_st),
                    Paragraph(f"{r['standard_market']}<br/><b>{r['standard_outcome']} @ {float(r['best_odd']):.2f}</b><br/><font size='6.6' color='#334155'>{r['best_bookmaker']}</font>", cell_st),
                    Paragraph(f"Betika: {float(r['betika_odd']):.2f}<br/>OdiBets: {float(r['odibets_odd']):.2f}", cell_ctr),
                    Paragraph(
                        f"<b>{r['brain_prob_pct']}%</b> (xG {r['xg_projection']})<br/>"
                        f"<font color='{edge_color}'>Edge {edge_val:+.1f}% | EV {ev_val:+.1f}%</font>",
                        cell_ctr,
                    ),
                    Paragraph(f"<b>Form:</b> {r['brain_evidence']}<br/><b>Market:</b> {r['market_comment']}", cell_st),
                ])

            day_tbl = Table(
                tbl_rows,
                colWidths=[13 * mm, 41 * mm, 32 * mm, 21 * mm, 27 * mm, 52 * mm],
                repeatRows=1,
            )
            day_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(day_banner)
            story.append(day_tbl)
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_draw_suku_watermark, onLaterPages=_draw_suku_watermark)
    return pdf_path
