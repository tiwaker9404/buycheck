"""How many planted faults do the checks find, and how much of the wrong buying does fixing them remove?

    python bench/planted_faults.py            # 20 made-up distributors, seeds 100-119
"""
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

from buycheck.checks import run_checks
from buycheck.data import Export, connect
from buycheck.impact import all_changes, order_gap, price_findings
from buycheck.plan import plan_items
from buycheck.sample import make, write


def one(seed):
    clean, broken, key = make(seed)
    with tempfile.TemporaryDirectory() as folder:
        write(broken, folder + "/broken")
        write(clean, folder + "/clean")
        con = connect(folder + "/broken")
        export, truth = Export(con), Export(connect(folder + "/clean"))
    findings = price_findings(export, run_checks(con))
    ids = list(export.items)
    right = plan_items(truth, ids)
    planted = {(k["check"], k["item_id"], k["branch"]) for k in key}
    found = {(f.check, f.item_id, f.branch) for f in findings}

    def gap(changes):
        return order_gap(plan_items(export, ids, changes), right)

    top = findings[:10]
    return {
        "seed": seed, "planted": len(planted), "caught": len(planted & found), "false": sorted(found - planted),
        "missed": sorted(planted - found), "findings": len(findings), "false_dollars": sum(f.impact for f in findings if (f.check, f.item_id, f.branch) not in planted),
        "raw": gap([]), "fixed": gap(all_changes(findings)),
        "top10": gap(all_changes(top)), "first10": gap(all_changes(sorted(findings, key=lambda f: f.item_id)[:10])),
    }


if __name__ == "__main__":
    seeds = [int(s) for s in sys.argv[1:]] or range(100, 120)
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(one, seeds))
    total = {k: sum(r[k] for r in results) for k in ("planted", "caught", "findings", "false_dollars", "raw", "fixed", "top10", "first10")}
    for r in results:
        for kind in ("missed", "false"):
            for row in r[kind]:
                print(f"seed {r['seed']} {kind}: {row}")
    print(f"planted {total['planted']}, caught {total['caught']}, "
          f"false alarms {sum(len(r['false']) for r in results)} "
          f"(moving ${total['false_dollars']:,.0f} of orders)")
    print(f"wrong buying in the raw export:   ${total['raw']:,.0f}")
    print(f"  left after fixing everything:   ${total['fixed']:,.0f}")
    print(f"  left after the 10 costliest:    ${total['top10']:,.0f}  (of ~{total['findings'] / len(results):.0f} findings each)")
    print(f"  left after 10 in item order:    ${total['first10']:,.0f}")
