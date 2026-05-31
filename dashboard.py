"""Generate a static HTML dashboard. No server, no build step —
just open the resulting file in a browser."""

import json
from datetime import datetime
from pathlib import Path

OUT_PATH = Path(__file__).parent / "dashboard.html"

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>East Bay Ranker</title>
<style>
  * { box-sizing: border-box; }
  body { font: 14px/1.5 -apple-system, BlinkMacSystemFont, sans-serif;
         margin: 0; padding: 24px; background: #fafaf7; color: #222; }
  h1 { margin: 0 0 4px; font-size: 22px; }
  .meta { color: #666; margin-bottom: 24px; font-size: 12px; }
  .card { background: white; border: 1px solid #e5e5e0; border-radius: 8px;
          padding: 16px 20px; margin-bottom: 12px; display: grid;
          grid-template-columns: 60px 1fr auto; gap: 16px; align-items: center; }
  .score { font-size: 22px; font-weight: 600; text-align: center; }
  .score.high { color: #2d7a2d; }
  .score.mid  { color: #b88600; }
  .score.low  { color: #999; }
  .addr { font-weight: 600; font-size: 15px; }
  .addr a { color: inherit; text-decoration: none; }
  .addr a:hover { text-decoration: underline; }
  .sub { color: #666; font-size: 13px; margin-top: 2px; }
  .prices { text-align: right; }
  .list-price { font-weight: 600; }
  .pred-price { color: #666; font-size: 12px; }
  .breakdown { grid-column: 2 / -1; margin-top: 8px; padding-top: 8px;
               border-top: 1px dashed #eee; font-size: 12px; color: #666; }
  .bd-item { display: inline-block; margin-right: 12px; }
  .empty { padding: 40px; text-align: center; color: #888; }
</style>
</head>
<body>
<h1>East Bay Property Ranker</h1>
<div class="meta">Updated {updated} &middot; {count} listings</div>
{body}
</body>
</html>
"""


def _score_class(s):
    if s >= 0.7: return "high"
    if s >= 0.4: return "mid"
    return "low"


def _fmt_price(p):
    return f"${p:,}" if p else "—"


def _render_card(l):
    breakdown = json.loads(l.get("breakdown_json") or "{}")
    bd_parts = []
    for name, data in breakdown.items():
        s = data.get("score")
        s_str = f"{s:.2f}" if s is not None else "n/a"
        bd_parts.append(f'<span class="bd-item">{name}: <b>{s_str}</b> (w={data["weight"]})</span>')

    score = l.get("score") or 0
    url = l.get("url") or "#"
    addr = l.get("address") or "Unknown address"
    nbhd = (l.get("neighborhood") or "").title()
    city = l.get("city") or ""
    beds = l.get("beds") or "?"
    baths = l.get("baths") or "?"
    sqft = l.get("sqft") or "?"

    return f"""
    <div class="card">
      <div class="score {_score_class(score)}">{score:.2f}</div>
      <div>
        <div class="addr"><a href="{url}" target="_blank">{addr}</a></div>
        <div class="sub">{nbhd} &middot; {city} &middot; {beds}bd/{baths}ba &middot; {sqft} sqft</div>
        <div class="breakdown">{''.join(bd_parts)}</div>
      </div>
      <div class="prices">
        <div class="list-price">{_fmt_price(l.get('list_price'))}</div>
        <div class="pred-price">est. sale {_fmt_price(l.get('predicted_sale_price'))}</div>
      </div>
    </div>
    """


def render(listings):
    if not listings:
        body = '<div class="empty">No listings yet. Add Redfin CSV URLs to config.py and run ./run.py</div>'
    else:
        body = "\n".join(_render_card(l) for l in listings)

    html = (TEMPLATE
            .replace("{updated}", datetime.now().strftime("%Y-%m-%d %H:%M"))
            .replace("{count}", str(len(listings)))
            .replace("{body}", body))
    OUT_PATH.write_text(html)
    return OUT_PATH
