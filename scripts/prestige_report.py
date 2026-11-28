"""Print every employer ranked by prestige score, and whether it clears the bar.

Usage: python scripts/prestige_report.py [--markdown]
See catalyst/prestige.py for the scoring rules and config.json "prestige" for the bar.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from catalyst.config import load_prestige_config  # noqa: E402
from catalyst.prestige import FIELD_TIER_POINTS, passes_prestige, pay_points, prestige_score  # noqa: E402
from catalyst.registry import load_employers  # noqa: E402


def main() -> int:
    markdown = "--markdown" in sys.argv
    cfg = load_prestige_config()
    rows = []
    for e in load_employers():
        p = e.prestige or {}
        pay = p.get("intern_pay_hr")
        rows.append((
            prestige_score(e) if e.prestige else -1, e.name, e.sector.value,
            FIELD_TIER_POINTS.get(p.get("field_tier"), 0), f"${pay:.2f}" if pay else "?",
            pay_points(pay), p.get("pay_source", "unrated"),
            "yes" if e.enabled and passes_prestige(e, cfg) else "no",
        ))
    rows.sort(key=lambda r: (-r[0], r[1].lower()))
    header = ("Score", "Employer", "Sector", "Field", "Intern pay", "Pay", "Pay source", "Scraped")
    if markdown:
        print("| " + " | ".join(header) + " |")
        print("|" + "---|" * len(header))
        for r in rows:
            print("| " + " | ".join(str(x) for x in r) + " |")
    else:
        print(f"Bar: score >= {cfg['min_score']}; excluded sectors: {', '.join(cfg['excluded_sectors']) or 'none'}\n")
        print(f"{'Score':>5}  {'Employer':30} {'Sector':20} {'Field':>5} {'Pay/hr':>8} {'Pay':>3}  {'Scraped':7} Pay source")
        for s, name, sector, fp, pay, pp, src, ok in rows:
            print(f"{s:>5}  {name:30} {sector:20} {fp:>5} {pay:>8} {pp:>3}  {ok:7} {src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
