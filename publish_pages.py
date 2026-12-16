import glob
import os
import shutil
import sqlite3
from datetime import datetime, timezone

import pandas as pd


def build_pages():
    os.makedirs("docs/reports", exist_ok=True)

    # 1. Copy all PDF reports into docs/reports/ and copy the newest to docs/latest_magazine.pdf
    pdfs = sorted(glob.glob("reports/suku_Matchday_Magazine_*.pdf"))
    for pdf in pdfs:
        shutil.copy2(pdf, os.path.join("docs/reports", os.path.basename(pdf)))

    latest_pdf_name = ""
    if pdfs:
        latest_pdf = pdfs[-1]
        latest_pdf_name = os.path.basename(latest_pdf)
        shutil.copy2(latest_pdf, "docs/latest_magazine.pdf")

    # 2. Read top market comparisons from data/unified_odds.db if available
    rows_html = ""
    match_count = 0
    if os.path.exists("data/unified_odds.db"):
        conn = sqlite3.connect("data/unified_odds.db")
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        target_table = next((t for t in ["unified_odds", "market_comparisons", "odds_comparison"] if t in tables), tables[0] if tables else None)
        if target_table:
            df = pd.read_sql_query(f"SELECT * FROM {target_table}", conn)
            match_count = len(df)
            edge_cols = [c for c in df.columns if "edge" in c.lower() or "ev" in c.lower() or "diff" in c.lower()]
            if edge_cols:
                df = df.sort_values(by=edge_cols[0], ascending=False)
            preview = df.head(25)
            headers = "".join(f"<th>{col}</th>" for col in preview.columns[:8])
            body_rows = []
            for _, row in preview.iterrows():
                cells = "".join(f"<td>{row[col]}</td>" for col in preview.columns[:8])
                body_rows.append(f"<tr>{cells}</tr>")
            rows_html = f"<table><thead><tr>{headers}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>"
        conn.close()

    if not rows_html:
        rows_html = "<p>Run <code>python run_pipeline.py</code> or trigger the GitHub Action to populate live matchday tables.</p>"

    archive_links = "".join(
        f'<li><a href="reports/{os.path.basename(p)}" target="_blank">{os.path.basename(p)}</a></li>'
        for p in reversed(pdfs)
    ) or "<li>No PDF issues generated yet.</li>"

    updated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    latest_btn = (
        f'<a class="btn" href="latest_magazine.pdf" target="_blank">Download Latest Magazine ({latest_pdf_name})</a>'
        if latest_pdf_name
        else ""
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Suku Sports Engine — Matchday Intelligence</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 2rem; }}
    .container {{ max-width: 1100px; margin: auto; }}
    h1 {{ color: #38bdf8; margin-bottom: 0.25rem; }}
    .meta {{ color: #94a3b8; margin-bottom: 1.5rem; font-size: 0.9rem; }}
    .btn {{ display: inline-block; background: #0284c7; color: #fff; padding: 0.7rem 1.2rem; border-radius: 6px; text-decoration: none; font-weight: 600; margin-bottom: 2rem; }}
    .btn:hover {{ background: #0369a1; }}
    .card {{ background: #1e293b; border-radius: 8px; padding: 1.25rem; margin-bottom: 1.5rem; overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; }}
    th, td {{ padding: 0.6rem; border-bottom: 1px solid #334155; text-align: left; }}
    th {{ color: #38bdf8; }}
    a {{ color: #38bdf8; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>Suku Sports Engine — Matchday Intelligence</h1>
    <div class="meta">Last updated: {updated_utc} &bull; Analyzed market rows: {match_count}</div>
    {latest_btn}
    <div class="card">
      <h2>Top Market Comparisons</h2>
      {rows_html}
    </div>
    <div class="card">
      <h2>Matchday Magazine Archive</h2>
      <ul>{archive_links}</ul>
    </div>
  </div>
</body>
</html>
"""
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Published docs/index.html (latest PDF: {latest_pdf_name or 'none'})")


if __name__ == "__main__":
    build_pages()
