"""Employer prestige score — decides which employers are worth scraping at all.

Prestige = field-standing points + intern-pay points, benchmarked against the
user's L'Oréal internship offer ($28/hr, top of the beauty industry), which
scores 6 + 1 = 7. Employers scoring below ``min_score`` (config.json
``prestige`` section) are skipped by the pipeline, as are excluded sectors
(beauty — L'Oréal already tops that field).

Field standing (``field_tier`` in employers.yaml):
    3 — defines its field (Tesla, Apple, SpaceX, NVIDIA)        -> 6 points
    2 — top-tier in its niche / elite well-funded startup        -> 4 points
    1 — established and respected, but not a leader              -> 2 points

Intern pay (``intern_pay_hr``: typical undergrad engineering-intern rate,
taken from the employer's own posted ranges where available):
    < $28 -> 0 | $28-34.99 -> 1 | $35-41.99 -> 2 | $42-49.99 -> 3 | $50+ -> 4
An unknown rate scores 0 — conservative, so pay can only ever help.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .models import Employer

FIELD_TIER_POINTS = {3: 6, 2: 4, 1: 2}

# (minimum hourly rate, points), highest first.
PAY_BANDS = ((50.0, 4), (42.0, 3), (35.0, 2), (28.0, 1))


def pay_points(hourly: Optional[float]) -> int:
    if hourly is None:
        return 0
    for floor, points in PAY_BANDS:
        if hourly >= floor:
            return points
    return 0


def prestige_score(employer: Employer) -> Optional[int]:
    """Total prestige points, or None if the employer has no prestige data."""
    p = employer.prestige
    if not p:
        return None
    return FIELD_TIER_POINTS.get(p.get("field_tier"), 0) + pay_points(p.get("intern_pay_hr"))


def passes_prestige(employer: Employer, config: Dict[str, Any]) -> bool:
    """Whether *employer* clears the prestige bar in *config* (``prestige`` section).

    Employers with no prestige data pass, so an un-rated new entry is still
    scraped until someone rates it rather than silently vanishing.
    """
    if employer.sector.value in config.get("excluded_sectors", []):
        return False
    score = prestige_score(employer)
    return score is None or score >= config.get("min_score", 0)
