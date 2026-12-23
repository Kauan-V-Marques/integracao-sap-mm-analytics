"""Command line interface.

python -m sap_mm generate      # synthetic SAP extracts -> data/raw/*.csv
python -m sap_mm etl           # CSV -> DuckDB star schema + quality checks
python -m sap_mm report        # KPIs -> reports/mm_report.md + figures
python -m sap_mm all           # everything above
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .etl import run_etl, table_counts
from .generate import generate, write_csv
from .quality import blocking_failures, run_checks
from .report import build_report

RAW_DIR = Path("data/raw")
DB_PATH = Path("data/warehouse/mm.duckdb")
REPORT_DIR = Path("reports")


def cmd_generate(args: argparse.Namespace) -> int:
    tables = generate(seed=args.seed, n_materials=args.materials)
    write_csv(tables, args.raw)
    for name, df in tables.items():
        print(f"{name:<6} {len(df):>6} rows")
    return 0


def _etl(args: argparse.Namespace):
    con = run_etl(args.raw, args.db)
    for table, n in table_counts(con).items():
        print(f"{table:<26} {n:>6} rows")
    quality = run_checks(con)
    print(quality[["check", "severity", "status", "rows"]].to_string(index=False))
    return con, quality


def cmd_etl(args: argparse.Namespace) -> int:
    con, quality = _etl(args)
    con.close()
    return 1 if len(blocking_failures(quality)) else 0


def cmd_report(args: argparse.Namespace) -> int:
    con, quality = _etl(args)
    if len(blocking_failures(quality)):
        print("Blocking data-quality failures: report not generated.")
        return 1
    path = build_report(con, quality, args.out)
    con.close()
    print(f"Report written to {path}")
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    cmd_generate(args)
    return cmd_report(args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sap-mm", description="SAP MM-style analytics pipeline")
    p.add_argument("--raw", type=Path, default=RAW_DIR, help="folder with the CSV extracts")
    p.add_argument("--db", type=Path, default=DB_PATH, help="DuckDB file")
    p.add_argument("--out", type=Path, default=REPORT_DIR, help="report folder")
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--materials", type=int, default=120)
    sub = p.add_subparsers(dest="command", required=True)
    for name, func in (
        ("generate", cmd_generate),
        ("etl", cmd_etl),
        ("report", cmd_report),
        ("all", cmd_all),
    ):
        sub.add_parser(name).set_defaults(func=func)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
