"""buycheck sample DIR | buycheck check DIR [-o OUT] [--currency $] [--note TEXT]"""
import argparse
from pathlib import Path

from .checks import run_checks
from .data import Export, connect
from .impact import all_changes, order_gap, price_findings
from .plan import plan_items
from .report import lines_for_share, write_csv, write_report
from .sample import write_sample


def check(folder):
    """Return (findings, costliest first; dollars by which the orders change if everything is fixed)."""
    con = connect(folder)
    export = Export(con)
    findings = price_findings(export, run_checks(con))
    ids = list(export.items)
    gap = order_gap(plan_items(export, ids), plan_items(export, ids, all_changes(findings)))
    return findings, gap


def main():
    parser = argparse.ArgumentParser(prog="buycheck", description="Check an ERP export before trusting its orders.")
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="write a made-up export with planted problems")
    sample.add_argument("folder")
    sample.add_argument("--seed", type=int, default=1)
    run = commands.add_parser("check", help="check an export folder and write the report")
    run.add_argument("folder")
    run.add_argument("-o", "--out", default="out")
    run.add_argument("--currency", default="$")
    run.add_argument("--note", default="", help="a line to show at the top of the report")
    args = parser.parse_args()

    if args.command == "sample":
        write_sample(args.folder, args.seed)
        print(f"Wrote a made-up export to {args.folder}")
        return
    findings, gap = check(args.folder)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(findings, out / "findings.csv")
    write_report(findings, gap, out / "report.html", args.currency, args.note)
    print(f"{len(findings):,} problems, moving {args.currency}{gap:,.0f} of orders. "
          f"The top {lines_for_share(findings):,} make up 80%.")
    for f in findings[:5]:
        print(f"  {args.currency}{f.impact:>10,.0f}  {f.check}: {f.detail}")
    print(f"Report: {out / 'report.html'}")


if __name__ == "__main__":
    main()
