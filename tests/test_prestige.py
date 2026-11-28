"""Tests for catalyst/prestige.py — the employer prestige gate."""
import pytest

from catalyst.models import ATS, Employer, Sector
from catalyst.prestige import passes_prestige, pay_points, prestige_score
from catalyst.registry import load_employers, save_employers


def _employer(prestige=None, sector=Sector.ENERGY_STORAGE):
    return Employer(
        name="Acme", sector=sector, ats=ATS.GREENHOUSE, careers_url="https://acme.com",
        ats_config={"board_token": "acme"}, hq_region=None, prestige=prestige,
    )


@pytest.mark.parametrize("rate,points", [
    (None, 0), (20.0, 0), (27.99, 0), (28.0, 1), (34.99, 1), (35.0, 2),
    (42.0, 3), (49.99, 3), (50.0, 4), (90.0, 4),
])
def test_pay_bands(rate, points):
    assert pay_points(rate) == points


def test_loreal_benchmark_scores_seven():
    assert prestige_score(_employer({"field_tier": 3, "intern_pay_hr": 28.0})) == 7


def test_score_is_none_without_data():
    assert prestige_score(_employer()) is None


def test_below_min_score_is_filtered():
    cfg = {"min_score": 6, "excluded_sectors": []}
    assert not passes_prestige(_employer({"field_tier": 2, "intern_pay_hr": 30.0}), cfg)  # 4 + 1
    assert passes_prestige(_employer({"field_tier": 2, "intern_pay_hr": 36.0}), cfg)  # 4 + 2


def test_unrated_employer_passes():
    assert passes_prestige(_employer(), {"min_score": 6, "excluded_sectors": []})


def test_excluded_sector_is_filtered_even_if_prestigious():
    cfg = {"min_score": 6, "excluded_sectors": ["COSMETICS_FRAGRANCE"]}
    rich = _employer({"field_tier": 3, "intern_pay_hr": 60.0}, sector=Sector.COSMETICS_FRAGRANCE)
    assert not passes_prestige(rich, cfg)


def test_prestige_round_trips_through_registry(tmp_path):
    path = tmp_path / "employers.yaml"
    data = {"field_tier": 2, "intern_pay_hr": 39.5, "pay_source": "posted range"}
    save_employers([_employer(data), Employer(
        name="Plain", sector=Sector.OTHER, ats=ATS.LEVER, careers_url="x", ats_config={}, hq_region=None)], path)
    loaded = {e.name: e for e in load_employers(path)}
    assert loaded["Acme"].prestige == data
    assert loaded["Plain"].prestige is None
    assert "prestige" not in path.read_text().split("name: Plain")[1]
