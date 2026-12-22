"""Write the ranked list as a web page people can read and a CSV they can work through."""
import csv
from html import escape

FIELDS = ["rank", "check", "item_id", "branch", "too_much", "too_little", "detail", "fix", "question"]

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#10161f);--ink:light-dark(#18202b,#e8edf3);
--soft:light-dark(#5a6675,#a3afbd);--line:light-dark(#d5dce4,#2c3745);--band:light-dark(#1d4f91,#173e73);
--over:light-dark(#e8650a,#ff8a3a);--under:light-dark(#1d4f91,#6ea8ee)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Barlow,"Segoe UI",sans-serif;overflow-x:clip}
header{background:var(--band);color:#fff;border-bottom:10px solid #e8650a}
header>div,main{max-width:1080px;margin:0 auto;padding:0 20px}
header>div{padding-block:48px 40px}
h1{font-size:clamp(32px,5vw,50px);line-height:1.06;font-weight:600;margin:0 0 16px;max-width:20em;text-wrap:balance}
h2{font-size:27px;line-height:1.2;font-weight:600;margin:56px 0 10px;text-wrap:balance}
p{margin:0 0 14px;max-width:66ch}header p{font-size:19px;margin:0}main{padding-bottom:72px}
a{color:var(--under)}header a{color:#fff}
.note{color:var(--soft);font-size:15px}
.key{display:flex;flex-wrap:wrap;gap:6px 24px;margin:18px 0 6px;font-size:15px}
.key span::before{content:"";display:inline-block;width:14px;height:14px;margin-right:8px;vertical-align:-1px;background:var(--c)}
.over{--c:var(--over)}.under{--c:var(--under)}
ol.rank{list-style:none;margin:0;padding:0}
.rank li{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:4px 28px;padding:14px 0;border-top:1px solid var(--line)}
.rank b{font-weight:600}.rank small{display:block;font-size:15px;color:var(--soft);line-height:1.45}
.bar{display:flex;align-items:center;gap:10px;font-variant-numeric:tabular-nums;font-weight:600}
.bar i{height:22px;background:var(--c);flex:none;width:calc(var(--w) * (100% - 92px))}
.orders{font-size:15px;color:var(--soft)}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:9px 0 9px 14px;border-top:1px solid var(--line);vertical-align:top}
th{font-weight:600;border-top:0}th:first-child,td:first-child{text-align:left;padding-left:0}
.asks{padding-left:1.2em;margin:0;max-width:72ch}.asks li{margin-bottom:8px}
@media(max-width:640px){.rank li{grid-template-columns:minmax(0,1fr)}th,td{font-size:14px;padding-left:8px}}
"""


def write_csv(findings, path):
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        writer.writeheader()
        for rank, f in enumerate(findings, 1):
            writer.writerow({
                "rank": rank, "check": f.check, "item_id": f.item_id, "branch": f.branch,
                "too_much": round(f.excess, 2), "too_little": round(f.shortfall, 2), "detail": f.detail,
                "fix": describe_fix(f), "question": f.question,
            })


def describe_fix(finding):
    table, _, column, value = finding.changes[0]
    if column == "excluded":
        return "Leave this line out of demand"
    if column == "item_id":
        return f"Count the old item's sales towards {value}"
    names = {"qty_ordered": "quantity on order", "on_hand": "stock on hand", "lead_time_days": "lead time in days"}
    return f"Set {names[column]} to {value:g}"


def lines_for_share(findings, share=0.8):
    """How many of the costliest findings make up this share of the money."""
    total, running = sum(f.impact for f in findings), 0
    for count, finding in enumerate(findings, 1):
        running += finding.impact
        if running >= share * total:
            return count
    return len(findings)


def money(value, currency):
    return f"{currency}{value:,.0f}"


def ranked_list(findings, currency="$", limit=20):
    findings = [f for f in findings if f.impact > 0][:limit]
    widest = findings[0].impact if findings else 1
    items = []
    for f in findings:
        kind = "over" if f.excess >= f.shortfall else "under"
        shown = f.orders[:3]
        orders = "; ".join(f"{escape(o['item_id'])}, {escape(o['branch'])}: order {o['was']:,.0f}, after the fix {o['now']:,.0f}"
                           for o in shown)
        items.append(
            f'<li><div><b>{escape(f.check)}</b><small>{escape(f.detail)}</small></div>'
            f'<div><div class="bar {kind}"><i style="--w:{max(0.01, f.impact / widest):.3f}"></i>'
            f'{money(f.impact, currency)}</div><div class="orders">{orders}</div></div></li>')
    return (
        '<div class="key"><span class="over">Buys too much</span><span class="under">Buys too little</span></div>'
        f'<ol class="rank">{"".join(items)}</ol>')


def by_check(findings, currency="$"):
    groups = {}
    for f in findings:
        row = groups.setdefault(f.check, [0, 0, 0])
        row[0] += 1
        row[1] += f.excess
        row[2] += f.shortfall
    body = "".join(
        f"<tr><td>{escape(name)}</td><td>{n:,}</td><td>{money(over, currency)}</td><td>{money(under, currency)}</td></tr>"
        for name, (n, over, under) in sorted(groups.items(), key=lambda g: -(g[1][1] + g[1][2])))
    return ("<table><thead><tr><th>Problem</th><th>Found</th><th>Buys too much</th><th>Buys too little</th></tr></thead>"
            f"<tbody>{body}</tbody></table>")


def questions(findings, limit=10):
    asks = [f.question for f in findings if f.question and f.impact > 0][:limit]
    return f'<ol class="asks">{"".join(f"<li>{escape(q)}</li>" for q in asks)}</ol>' if asks else "<p>None.</p>"


def page(title, intro, body, summary=""):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>
<meta name="claude:search" content="{escape(summary or title)}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&display=swap">
<style>{CSS}</style></head><body>
<header><div><h1>{escape(title)}</h1>{intro}</div></header>
<main>{body}</main></body></html>
"""


def write_report(findings, gap, path, currency="$", note=""):
    few = lines_for_share(findings)
    intro = (f"<p>{len(findings):,} data problems found. Fixing them all moves {money(gap, currency)} of purchase orders. "
             f"The costliest {few:,} account for 80% of the effect.</p>")
    body = (
        (f'<p class="note" style="margin-top:24px">{escape(note)}</p>' if note else "")
        + "<h2>Fix these first</h2><p>Each bar is how far the purchase orders move when that one problem is fixed.</p>"
        + ranked_list(findings, currency)
        + "<h2>Ask the customer</h2><p>Only they can say whether these are mistakes.</p>" + questions(findings)
        + "<h2>All problems by type</h2>" + by_check(findings, currency)
        + '<p class="note" style="margin-top:14px">The full list is in findings.csv.</p>')
    with open(path, "w") as handle:
        handle.write(page("What to fix before trusting the orders", intro, body))
