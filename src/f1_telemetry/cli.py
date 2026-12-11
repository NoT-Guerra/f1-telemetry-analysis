"""Command line entry point: ``f1-report --year 2025 --event Monza --drivers VER NOR``."""

from __future__ import annotations

import argparse

from .report import build_report, summary_text


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Race-engineer style F1 session report")
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--event", required=True, help="event name, location or round number")
    p.add_argument(
        "--drivers",
        nargs=2,
        metavar=("A", "B"),
        default=(None, None),
        help="three-letter driver codes, e.g. VER NOR (default: the front row)",
    )
    p.add_argument("--quali-session", default="Q", help="session for the lap comparison")
    p.add_argument("--out", default="output", help="output directory")
    p.add_argument("--cache", default=None, help="FastF1 cache directory")
    args = p.parse_args(argv)

    event = int(args.event) if args.event.isdigit() else args.event
    result = build_report(
        args.year,
        event,
        *args.drivers,
        out_dir=args.out,
        quali_session=args.quali_session,
        cache_dir=args.cache,
    )
    print(summary_text(result["params"]))
    print("\nWritten:")
    for path in result["files"].values():
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
