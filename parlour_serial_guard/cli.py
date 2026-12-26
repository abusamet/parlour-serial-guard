# SPDX-License-Identifier: MIT
"""Command line entry point: parlour-serial-guard bookings.csv"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .core import Policy, audit, load_csv, render_csv, render_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="parlour-serial-guard",
        description="Audit a salon/parlour serial book (CSV) offline: "
                    "double-booking, advance policy, reminders, waitlist fit.")
    p.add_argument("csv_file", help="bookings CSV (see examples/bookings.csv)")
    p.add_argument("--as-of", default="",
                   help='audit moment "YYYY-MM-DD HH:MM" (default: now)')
    p.add_argument("--format", choices=["text", "json", "csv"], default="text")
    p.add_argument("--strict", action="store_true",
                   help="exit 1 when any finding exists (for automation)")
    p.add_argument("--open-time", default="10:00")
    p.add_argument("--close-time", default="21:00")
    p.add_argument("--advance-minutes", type=int, default=90,
                   help="serials at least this long require an advance")
    p.add_argument("--advance-price", type=float, default=2000.0,
                   help="serials at least this price (Tk) require an advance")
    p.add_argument("--advance-fraction", type=float, default=0.20)
    p.add_argument("--closed-weekdays", default="",
                   help="comma list, Monday=0 .. Sunday=6, e.g. 4 for Friday")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    policy = Policy(
        open_time=args.open_time, close_time=args.close_time,
        advance_required_minutes=args.advance_minutes,
        advance_required_price=args.advance_price,
        advance_fraction=args.advance_fraction,
        closed_weekdays=tuple(int(x) for x in args.closed_weekdays.split(",") if x.strip()),
    )
    as_of = (datetime.strptime(args.as_of, "%Y-%m-%d %H:%M")
             if args.as_of else datetime.now().replace(second=0, microsecond=0))
    try:
        bookings = load_csv(Path(args.csv_file).read_text(encoding="utf-8-sig"), policy)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    report = audit(bookings, policy, as_of)
    if args.format == "json":
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    elif args.format == "csv":
        print(render_csv(report), end="")
    else:
        print(render_text(report), end="")
    return 1 if (args.strict and report.findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
