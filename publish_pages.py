import glob
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pypdf import PdfReader


def extract_from_pdf(pdf_path):
    """Parse all Daily 3.00+ Slips and Chronological Matchday Fixtures from @suku PDF."""
    if not pdf_path or not os.path.exists(pdf_path):
        return [], []

    reader = PdfReader(pdf_path)
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    # 1. Extract Daily 3.00+ Slips
    slips = []
    slip_blocks = re.split(r"MATCHDAY SLIP:\s*", full_text)[1:]
    for block in slip_blocks:
        # Stop before Section 3 if on the same page
        block = block.split("3. CHRONOLOGICAL MATCHDAY")[0]
        header_m = re.search(
            r"(\d{4}-\d{2}-\d{2})\s*\|\s*COMBINED ODDS:\s*([\d.]+)\s*\|\s*JOINT CONFIDENCE:\s*([\d.]+%)",
            block,
        )
        if not header_m:
            continue
        slip_date, comb_odds, joint_conf = header_m.groups()

        legs = []
        leg_re = re.finditer(
            r"(\d{2}:\d{2})\s+(.+?)\s*\[(FULL HISTORY|PARTIAL HISTORY|NO HISTORY[^\]]*)\]\s+"
            r"(OVER[_ ]UNDER[_ ]\d+[_ ]?\d*|BTTS|DNB|1X2|DOUBLE[_ ]CHANCE)\s+"
            r"(OVER|UNDER|YES|NO|HOME|AWAY|1X|X2|12)\s+"
            r"([\d.]+)\s*\((Betika|OdiBets|Equal \(Both\))\)\s+"
            r"([\d.]+%)\s*\|?\s*EV\s*([+\-\d.%]+)\s*xG\s*([^\n]+)",
            block,
            re.DOTALL,
        )
        for m in leg_re:
            mkt = " ".join(m.group(4).split()).replace("_", " ")
            outc = " ".join(m.group(5).split())
            legs.append(
                {
                    "time": m.group(1).strip(),
                    "match": " ".join(m.group(2).split()),
                    "history": " ".join(m.group(3).split()),
                    "selection": f"{mkt}: {outc}",
                    "odd": m.group(6).strip(),
                    "bookie": m.group(7).strip(),
                    "prob": m.group(8).strip(),
                    "ev": m.group(9).strip(),
                    "xg": " ".join(m.group(10).split()),
                }
            )
        if legs:
            slips.append(
                {
                    "date": slip_date,
                    "combined_odds": comb_odds,
                    "joint_confidence": joint_conf,
                    "legs": legs,
                }
            )

    # 2. Extract Chronological Matchday Fixtures
    fixtures = []
    sec3 = full_text.split("3. CHRONOLOGICAL MATCHDAY")[-1]
    day_sections = re.split(r"MATCHDAY:\s*(\d{4}-\d{2}-\d{2})\s*\(\d+\s*Analyzed Fixtures", sec3)

    row_re = re.compile(
        r"(\d{2}:\d{2})\s+(.+?)\s*\[(FULL HISTORY|PARTIAL HISTORY|NO HISTORY[^\]]*)\]\s+"
        r"(TIER \d+:\s*[A-Z ]+?)\s+"
        r"(OVER[_ ]UNDER[_ ]\d+[_ ]?\d*|BTTS|DNB|1X2|DOUBLE[_ ]CHANCE)\s+"
        r"(OVER|UNDER|YES|NO|HOME|AWAY|1X|X2|12)\s*@\s*([\d.]+)\s*"
        r"(Betika|OdiBets|Equal \(Both\))\s+"
        r"Betika:\s*([\d.]+)\s*OdiBets:\s*([\d.]+)\s+"
        r"([\d.]+%)\s*\(xG\s*([\d.\s\-]+?)\)\s*"
        r"Edge\s*([+\-\d.%]+)\s*\|\s*EV\s*([+\-\d.%]+)\s+"
        r"(Form:.+?)(?=\b\d{2}:\d{2}\b|Published by @suku|MATCHDAY:|$)",
        re.DOTALL,
    )

    for i in range(1, len(day_sections), 2):
        match_date = day_sections[i].strip()
        sec_text = day_sections[i + 1]
        for m in row_re.finditer(sec_text):
            mkt = " ".join(m.group(5).split()).replace("_", " ")
            outc = " ".join(m.group(6).split())
            fixtures.append(
                {
                    "date": match_date,
                    "time": m.group(1).strip(),
                    "match": " ".join(m.group(2).split()),
                    "history": " ".join(m.group(3).split()),
                    "tier": " ".join(m.group(4).split()),
                    "market": mkt,
                    "selection": f"{mkt}: {outc}",
                    "odd": m.group(7).strip(),
                    "bookie": m.group(8).strip(),
                    "betika_odd": m.group(9).strip(),
                    "odibets_odd": m.group(10).strip(),
                    "prob": m.group(11).strip(),
                    "xg": " ".join(m.group(12).split()),
                    "edge": m.group(13).strip(),
                    "ev": m.group(14).strip(),
                    "proof": " ".join(m.group(15).split()),
                }
            )

    return slips, fixtures


def build_pages():
    os.makedirs("docs/reports", exist_ok=True)
    pdfs = sorted(glob.glob("reports/suku_Matchday_Magazine_*.pdf"))
    for pdf in pdfs:
        shutil.copy2(pdf, os.path.join("docs/reports", os.path.basename(pdf)))

    latest_pdf = pdfs[-1] if pdfs else ""
    latest_pdf_name = os.path.basename(latest_pdf) if latest_pdf else ""
    if latest_pdf:
        shutil.copy2(latest_pdf, "docs/latest_magazine.pdf")

    slips, fixtures = extract_from_pdf(latest_pdf)
    archive_list = [os.path.basename(p) for p in reversed(pdfs)]

    payload = {
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "latest_pdf": latest_pdf_name,
        "archives": archive_list,
        "slips": slips,
        "fixtures": fixtures,
    }

    with open("docs/data.json", "w", encoding="utf-8") as jf:
        json.dump(payload, jf, indent=2)

    data_json_str = json.dumps(payload)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>@suku Matchday Intelligence — Empirical Soccer Predictions</title>
  <style>
    :root {{
      --bg: #111317;
      --panel: #1a1d24;
      --card: #22262f;
      --border: #2e3440;
      --green: #16a34a;
      --green-bright: #22c55e;
      --gold: #eab308;
      --text: #f1f5f9;
      --muted: #94a3b8;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: 'Inter', system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }}
    .navbar {{
      background: #0d0f12; border-bottom: 1px solid var(--border); padding: 0.85rem 1.5rem;
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem;
      position: sticky; top: 0; z-index: 50;
    }}
    .brand {{ font-size: 1.25rem; font-weight: 800; letter-spacing: -0.02em; }}
    .brand span {{ color: var(--green-bright); }}
    .nav-actions {{ display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: center; }}
    .btn {{
      padding: 0.5rem 0.95rem; border-radius: 6px; font-size: 0.85rem; font-weight: 600;
      text-decoration: none; border: none; cursor: pointer; display: inline-flex; align-items: center; gap: 0.4rem;
    }}
    .btn-green {{ background: var(--green); color: #fff; }}
    .btn-green:hover {{ background: #15803d; }}
    .btn-tg {{ background: #0284c7; color: #fff; }}
    .btn-wa {{ background: #15803d; color: #fff; }}
    .btn-dark {{ background: var(--card); color: var(--text); border: 1px solid var(--border); }}
    .btn-dark:hover {{ border-color: var(--green-bright); }}
    .ribbon {{
      background: linear-gradient(90deg, #14532d, #166534); padding: 0.55rem 1.5rem; font-size: 0.85rem;
      display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem;
    }}
    .layout {{
      max-width: 1320px; margin: 1.5rem auto; padding: 0 1rem;
      display: grid; grid-template-columns: 340px 1fr; gap: 1.25rem;
    }}
    @media (max-width: 960px) {{ .layout {{ grid-template-columns: 1fr; }} }}
    .panel {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; margin-bottom: 1.25rem; }}
    .panel-title {{ font-size: 0.95rem; font-weight: 700; margin: 0 0 0.85rem 0; display: flex; align-items: center; justify-content: space-between; color: #fff; }}
    .slip-card {{ background: linear-gradient(180deg, #1e293b 0%, #111827 100%); border: 1px solid #334155; border-radius: 10px; padding: 0.9rem; }}
    .slip-meta {{
      display: flex; justify-content: space-between; background: rgba(22, 163, 74, 0.15);
      border: 1px solid rgba(34, 197, 94, 0.35); padding: 0.5rem 0.7rem; border-radius: 6px; margin-bottom: 0.75rem; font-size: 0.82rem;
    }}
    .slip-leg {{ background: var(--card); border-radius: 6px; padding: 0.6rem 0.7rem; margin-bottom: 0.5rem; font-size: 0.82rem; border-left: 3px solid var(--green-bright); }}
    .slip-leg-top {{ display: flex; justify-content: space-between; font-weight: 700; margin-bottom: 0.25rem; gap: 0.4rem; }}
    .slip-leg-sub {{ display: flex; justify-content: space-between; color: var(--muted); font-size: 0.78rem; }}
    .pills {{ display: flex; flex-wrap: wrap; gap: 0.45rem; margin-bottom: 0.85rem; }}
    .pill {{
      background: var(--card); color: var(--muted); border: 1px solid var(--border);
      padding: 0.42rem 0.8rem; border-radius: 6px; font-size: 0.8rem; font-weight: 600; cursor: pointer;
    }}
    .pill.active, .pill:hover {{ background: var(--green); color: #fff; border-color: var(--green-bright); }}
    .date-bar {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(92px, 1fr)); gap: 0.45rem; margin-bottom: 1rem; }}
    .date-tab {{
      background: var(--card); border: 1px solid var(--border); border-radius: 7px;
      padding: 0.5rem 0.4rem; text-align: center; cursor: pointer; font-size: 0.78rem; color: var(--muted);
    }}
    .date-tab strong {{ display: block; color: #fff; font-size: 0.85rem; }}
    .date-tab.active {{ background: var(--green); border-color: var(--green-bright); color: #fff; }}
    .search-row {{ display: flex; gap: 0.6rem; margin-bottom: 1rem; }}
    .search-input {{
      flex: 1; background: var(--card); border: 1px solid var(--border); color: #fff;
      padding: 0.55rem 0.85rem; border-radius: 6px; font-size: 0.88rem;
    }}
    .day-header {{
      background: linear-gradient(90deg, #15803d, #166534); padding: 0.6rem 0.9rem; border-radius: 7px;
      font-weight: 700; font-size: 0.9rem; margin: 1rem 0 0.6rem 0; display: flex; justify-content: space-between;
    }}
    .match-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 0.75rem 0.9rem; margin-bottom: 0.55rem; }}
    .match-main {{ display: grid; grid-template-columns: 58px 1fr auto; align-items: center; gap: 0.75rem; }}
    @media (max-width: 720px) {{ .match-main {{ grid-template-columns: 1fr; }} }}
    .kickoff {{ font-size: 0.82rem; color: var(--muted); font-weight: 700; }}
    .teams {{ font-weight: 700; font-size: 0.95rem; margin-bottom: 0.25rem; }}
    .badges {{ display: flex; flex-wrap: wrap; gap: 0.35rem; font-size: 0.72rem; }}
    .badge {{ padding: 0.18rem 0.5rem; border-radius: 4px; font-weight: 700; background: #111827; color: var(--muted); border: 1px solid #374151; }}
    .badge-t1 {{ background: rgba(234, 179, 8, 0.18); color: #facc15; border-color: #ca8a04; }}
    .badge-t2 {{ background: rgba(34, 197, 94, 0.18); color: #4ade80; border-color: #16a34a; }}
    .badge-ev {{ background: rgba(56, 189, 248, 0.15); color: #38bdf8; border-color: #0284c7; }}
    .pick-actions {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }}
    .pick-pill {{ background: #111827; border: 1px solid #374151; padding: 0.42rem 0.75rem; border-radius: 6px; font-size: 0.82rem; font-weight: 700; color: #f8fafc; }}
    .odd-box {{ background: rgba(22, 163, 74, 0.2); border: 1px solid var(--green-bright); color: #4ade80; padding: 0.42rem 0.65rem; border-radius: 6px; font-weight: 800; font-size: 0.85rem; }}
    .proof-drawer {{ display: none; margin-top: 0.75rem; padding-top: 0.75rem; border-top: 1px dashed var(--border); font-size: 0.82rem; color: #cbd5e1; line-height: 1.45; }}
    .proof-drawer.open {{ display: block; }}
    .split-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 0.5rem; margin-bottom: 0.5rem; }}
    .split-item {{ background: #111827; padding: 0.45rem 0.6rem; border-radius: 5px; border: 1px solid #2e3440; }}
    .archive-list {{ list-style: none; padding: 0; margin: 0; }}
    .archive-list li {{ padding: 0.4rem 0; border-bottom: 1px solid var(--border); font-size: 0.83rem; }}
    .archive-list a {{ color: var(--green-bright); text-decoration: none; }}
  </style>
</head>
<body>

  <header class="navbar">
    <div class="brand">@suku <span>Matchday Intelligence</span></div>
    <div class="nav-actions">
      <a class="btn btn-green" href="latest_magazine.pdf" target="_blank">Download Full Magazine (PDF)</a>
      <a class="btn btn-tg" href="#archive">PDF Archive</a>
      <a class="btn btn-wa" href="#slips">Daily 3.00+ Slips</a>
    </div>
  </header>

  <div class="ribbon">
    <div><strong>Time-Decayed Form + Dixon-Coles xG + Betika / OdiBets Discrepancies</strong></div>
    <div id="statusText">Loading matchday feed...</div>
  </div>

  <main class="layout">
    <aside>
      <div class="panel" id="slips">
        <div class="panel-title">
          <span>Daily 3.00+ Odds Slip</span>
          <select id="slipDateSelect" class="pill" style="padding:0.25rem 0.5rem;"></select>
        </div>
        <div id="slipContainer" class="slip-card"></div>
      </div>

      <div class="panel">
        <div class="panel-title">Quick Filters</div>
        <div class="pills" style="flex-direction:column;">
          <button class="pill" onclick="setTierFilter('TIER 1')">Tier 1: Max Conviction Picks</button>
          <button class="pill" onclick="setTierFilter('TIER 2')">Tier 2: Value Edge Picks</button>
          <button class="pill" onclick="setTierFilter('FULL HISTORY')">Full Team History Verified</button>
          <button class="pill" onclick="resetFilters()">Show All Analyzed Fixtures</button>
        </div>
      </div>

      <div class="panel" id="archive">
        <div class="panel-title">Matchday Magazine Archive</div>
        <ul id="archiveList" class="archive-list"></ul>
      </div>
    </aside>

    <section>
      <div class="panel">
        <div class="panel-title">
          <span>Soccer Predictions — Empirical Value &amp; Market Intelligence</span>
        </div>

        <div class="pills" id="marketPills">
          <button class="pill active" data-market="ALL">All Markets</button>
          <button class="pill" data-market="OVER UNDER">Over / Under Goals</button>
          <button class="pill" data-market="BTTS">BTTS (GG/NG)</button>
          <button class="pill" data-market="DNB">Draw No Bet</button>
          <button class="pill" data-market="1X2">1X2 Straight Win</button>
          <button class="pill" data-market="DOUBLE CHANCE">Double Chance</button>
        </div>

        <div class="date-bar" id="dateBar"></div>

        <div class="search-row">
          <input type="text" id="searchInput" class="search-input" placeholder="Search team name (e.g., Arsenal, Real Madrid, Inter Milan, Crystal Palace)..." />
          <button class="btn btn-dark" onclick="resetFilters()">Reset</button>
        </div>

        <div id="fixturesContainer"></div>
      </div>
    </section>
  </main>

  <script>
    const DATA = {data_json_str};

    let state = {{ date: 'ALL', market: 'ALL', tier: 'ALL', search: '' }};

    function init() {{
      document.getElementById('statusText').textContent =
        `Last synced: ${{DATA.updated_utc}} • Total Analyzed Fixtures: ${{DATA.fixtures.length}}`;

      const archEl = document.getElementById('archiveList');
      archEl.innerHTML = DATA.archives.map(f =>
        `<li><a href="reports/${{f}}" target="_blank">${{f}}</a></li>`
      ).join('') || '<li>No PDF issues yet.</li>';

      const slipSel = document.getElementById('slipDateSelect');
      if (DATA.slips.length) {{
        slipSel.innerHTML = DATA.slips.map((s, idx) =>
          `<option value="${{idx}}">${{s.date}} (${{s.combined_odds}}x)</option>`
        ).join('');
        slipSel.addEventListener('change', e => renderSlip(Number(e.target.value)));
        renderSlip(0);
      }} else {{
        document.getElementById('slipContainer').innerHTML = '<p style="color:#94a3b8;font-size:0.85rem;">No slips generated yet.</p>';
      }}

      const uniqueDates = [...new Set(DATA.fixtures.map(f => f.date))].sort();
      const dateBar = document.getElementById('dateBar');
      let dateHtml = `<div class="date-tab active" data-date="ALL"><strong>ALL DAYS</strong>${{DATA.fixtures.length}} matches</div>`;
      uniqueDates.forEach(d => {{
        const cnt = DATA.fixtures.filter(f => f.date === d).length;
        dateHtml += `<div class="date-tab" data-date="${{d}}"><strong>${{d.slice(5)}}</strong>${{cnt}} matches</div>`;
      }});
      dateBar.innerHTML = dateHtml;

      dateBar.querySelectorAll('.date-tab').forEach(tab => {{
        tab.addEventListener('click', () => {{
          dateBar.querySelectorAll('.date-tab').forEach(t => t.classList.remove('active'));
          tab.classList.add('active');
          state.date = tab.dataset.date;
          renderFixtures();
        }});
      }});

      document.querySelectorAll('#marketPills .pill').forEach(btn => {{
        btn.addEventListener('click', () => {{
          document.querySelectorAll('#marketPills .pill').forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          state.market = btn.dataset.market;
          renderFixtures();
        }});
      }});

      document.getElementById('searchInput').addEventListener('input', e => {{
        state.search = e.target.value.toLowerCase().trim();
        renderFixtures();
      }});

      renderFixtures();
    }}

    function renderSlip(idx) {{
      const s = DATA.slips[idx];
      if (!s) return;
      const stakeVal = Number(document.getElementById('stakeInput')?.value || 100);
      const payout = (stakeVal * Number(s.combined_odds)).toFixed(2);
      const legsHtml = s.legs.map(l => `
        <div class="slip-leg">
          <div class="slip-leg-top">
            <span>${{l.time}} • ${{l.match}}</span>
            <span style="color:#4ade80;">@${{l.odd}}</span>
          </div>
          <div class="slip-leg-sub">
            <span>${{l.selection}} (${{l.bookie}})</span>
            <span>Prob ${{l.prob}} | xG ${{l.xg}}</span>
          </div>
        </div>
      `).join('');

      document.getElementById('slipContainer').innerHTML = `
        <div class="slip-meta">
          <span>Combined Odds: <strong style="color:#4ade80;">${{s.combined_odds}}</strong></span>
          <span>Confidence: <strong>${{s.joint_confidence}}</strong></span>
        </div>
        ${{legsHtml}}
        <div style="margin-top:0.75rem;padding:0.65rem;background:#0f172a;border:1px solid #334155;border-radius:6px;display:flex;align-items:center;justify-content:space-between;gap:0.5rem;font-size:0.82rem;">
          <label style="color:#94a3b8;">Stake:
            <input id="stakeInput" type="number" min="1" value="${{stakeVal}}" oninput="renderSlip(${{idx}})"
              style="width:72px;margin-left:4px;padding:0.25rem 0.4rem;background:#1e293b;border:1px solid #475569;color:#fff;border-radius:4px;font-weight:700;" />
          </label>
          <div>Est. Return: <strong style="color:#facc15;font-size:0.95rem;">${{payout}}</strong></div>
        </div>
      `;
    }}

    function setTierFilter(val) {{
      state.tier = val;
      renderFixtures();
    }}

    function resetFilters() {{
      state = {{ date: 'ALL', market: 'ALL', tier: 'ALL', search: '' }};
      document.getElementById('searchInput').value = '';
      document.querySelectorAll('#marketPills .pill').forEach(b => b.classList.toggle('active', b.dataset.market === 'ALL'));
      document.querySelectorAll('#dateBar .date-tab').forEach(t => t.classList.toggle('active', t.dataset.date === 'ALL'));
      renderFixtures();
    }}

    function toggleProof(id) {{
      const el = document.getElementById(id);
      if (el) el.classList.toggle('open');
    }}

    function renderFixtures() {{
      const container = document.getElementById('fixturesContainer');
      const filtered = DATA.fixtures.filter(f => {{
        if (state.date !== 'ALL' && f.date !== state.date) return false;
        if (state.market !== 'ALL' && !f.market.toUpperCase().includes(state.market)) return false;
        if (state.tier !== 'ALL' && !f.tier.toUpperCase().includes(state.tier) && !f.history.toUpperCase().includes(state.tier)) return false;
        if (state.search && !f.match.toLowerCase().includes(state.search)) return false;
        return true;
      }});

      if (!filtered.length) {{
        container.innerHTML = '<p style="color:#94a3b8;padding:1rem;">No fixtures match your current filter.</p>';
        return;
      }}

      const grouped = {{}};
      filtered.forEach(f => {{
        if (!grouped[f.date]) grouped[f.date] = [];
        grouped[f.date].push(f);
      }});

      let html = '';
      let uid = 0;
      Object.keys(grouped).sort().forEach(dateKey => {{
        const list = grouped[dateKey];
        html += `<div class="day-header"><span>Matchday: ${{dateKey}}</span><span>${{list.length}} Fixtures</span></div>`;
        list.forEach(f => {{
          uid++;
          const proofId = `proof_${{uid}}`;
          const tierClass = f.tier.includes('TIER 1') ? 'badge-t1' : (f.tier.includes('TIER 2') ? 'badge-t2' : '');
          html += `
            <div class="match-card">
              <div class="match-main">
                <div class="kickoff">${{f.time}}</div>
                <div>
                  <div class="teams">${{f.match}}</div>
                  <div class="badges">
                    <span class="badge ${{tierClass}}">${{f.tier}}</span>
                    <span class="badge">${{f.history}}</span>
                    <span class="badge badge-ev">Prob ${{f.prob}} • xG ${{f.xg}}</span>
                  </div>
                </div>
                <div class="pick-actions">
                  <span class="pick-pill">${{f.selection}}</span>
                  <span class="odd-box">${{f.odd}} (${{f.bookie}})</span>
                  <button class="btn btn-dark" onclick="toggleProof('${{proofId}}')">View Analysis</button>
                </div>
              </div>
              <div class="proof-drawer" id="${{proofId}}">
                <div class="split-grid">
                  <div class="split-item"><strong>Betika Odd:</strong> ${{f.betika_odd}}</div>
                  <div class="split-item"><strong>OdiBets Odd:</strong> ${{f.odibets_odd}}</div>
                  <div class="split-item"><strong>Model Edge / EV:</strong> ${{f.edge}} / ${{f.ev}}</div>
                </div>
                <div>${{f.proof}}</div>
              </div>
            </div>
          `;
        }});
      }});
      container.innerHTML = html;
    }}

    init();
  </script>
</body>
</html>
"""
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Published interactive portal: {len(fixtures)} fixtures, {len(slips)} slips.")


if __name__ == "__main__":
    build_pages()
