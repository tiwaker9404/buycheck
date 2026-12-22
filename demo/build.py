"""Build the demo page.

    python demo/build.py online_retail_II.xlsx page.html

The story at the top comes from the real wholesaler file. The ranked list comes from the made-up sample,
because no public file has purchase orders, stock and lead times.
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))
import real_wholesaler as real  # noqa: E402

from buycheck.__main__ import check  # noqa: E402
from buycheck.report import by_check, lines_for_share, money, page, questions, ranked_list  # noqa: E402
from buycheck.sample import write_sample  # noqa: E402


def main(xlsx, out):
    sales = real.load(xlsx)
    with tempfile.TemporaryDirectory() as work:
        real.write_export(sales[sales["order_date"] <= date(2011, 1, 31)], work + "/real")
        real_findings, _ = check(work + "/real")
        write_sample(work + "/sample", seed=1)
        findings, gap = check(work + "/sample")
    jar = next(f for f in real_findings if f.check == "Cancelled sale" and f.item_id == "23166")
    was, now = jar.orders[0]["was"], jar.orders[0]["now"]
    print(f"jar: rank {real_findings.index(jar) + 1} of {len(real_findings)}, order {was:,.0f} -> {now:,.0f}, "
          f"£{jar.impact:,.0f}")
    print(f"sample: {len(findings)} findings, ${gap:,.0f}, top {lines_for_share(findings)} = 80%")
    Path(out).write_text(page(
        "One cancelled order can fill a warehouse",
        f"<p>On 18 January 2011 a customer of a UK wholesaler ordered 74,215 storage jars and cancelled 16 minutes "
        f"later. A reorder calculation that counts sales lines would still buy {was:,.0f} jars. "
        f"The right number is {now:,.0f}.</p>",
        f"""
<h2>Check the export before trusting the orders</h2>
<p>buycheck reads a distributor's sales, stock, item and purchase order files. It runs nine checks, fixes each
problem on its own, and recalculates the orders. The list comes back sorted by money, so the person setting up a
new customer knows what to fix first.</p>
<h2>What to fix first at a made-up distributor</h2>
<p>This company is invented: 300 items, 3 branches, with problems planted on purpose. The checks found
{len(findings)} problems. The costliest {lines_for_share(findings)} account for 80% of the effect on orders. Here are the top 12.</p>
{ranked_list(findings, limit=12)}
<h2>What to ask the customer</h2>
<p>Some problems only the customer can settle, so the tool writes the question instead of guessing.</p>
{questions(findings, 5)}
<h2>Every type of problem it found</h2>
{by_check(findings)}
<h2>Does it help on real orders?</h2>
<p>The jars are from a real file: two years of orders from a UK wholesaler, about a million lines. I hid the future,
forecast the next 90 days for 15 different months, and compared with what customers then bought and kept.</p>
<table><thead><tr><th>Forecast error on flagged items</th><th>Change</th></tr></thead><tbody>
<tr><td>After the sales checks</td><td>17.6% lower</td></tr>
<tr><td>After removing the same number of units evenly, without looking</td><td>10.9% lower</td></tr>
</tbody></table>
<p style="margin-top:14px">So most of the gain comes from forecasting less, and the rest from finding the right lines. The checks beat
the raw data in 13 of 15 months and lost slightly in the last two.</p>
<h2>What this does not show</h2>
<p>The reorder calculation is a simple formula, not a forecasting model. The real file has no stock, purchase orders
or lead times, so the six checks on duplicates and on those records have only been tested on invented data. It has not been run on a
live ERP system.</p>
<p class="note">Built by Ashwin. Real data: <a href="https://doi.org/10.24432/C5CG6D">Online Retail II</a>, Daqing Chen,
UCI Machine Learning Repository, CC BY 4.0. The jar order uses a 30-day lead time and assumes no stock on hand,
because the file has neither.</p>
""",
        "A demo of buycheck, a tool that checks a distributor's ERP export and ranks each data problem by how much it "
        "changes the purchase orders. Shows a real cancelled order, a ranked list from a made-up distributor, and a "
        "blind test on real sales."))


if __name__ == "__main__":
    main(*sys.argv[1:])
