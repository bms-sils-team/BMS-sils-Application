"""Recommended-threshold logic: spec values, Np scaling, boundary rule, assumptions recorded."""

import pytest

from bms_core.recommend import (
    DEFAULT_SHARING_FACTOR,
    OV_PROTECTION_REFERENCE_V,
    UV_PROTECTION_REFERENCE_V,
    recommend,
    recommend_all,
)


def test_voltage_recommendations_are_operating_limits_not_protection_references():
    cov, cuv = recommend("COV"), recommend("CUV")
    assert cov.trip == 4.20 and cov.recovery == pytest.approx(4.10)
    assert cuv.trip == 2.50 and cuv.recovery == pytest.approx(2.70)
    # the 4.25 / 2.00 V references are outcome bounds, never the trip level
    assert cov.trip < OV_PROTECTION_REFERENCE_V and cuv.trip > UV_PROTECTION_REFERENCE_V
    assert cov.unit == cuv.unit == "V"


@pytest.mark.parametrize("t_c, occ, ocd", [
    (0.0, 4 * 1.455, -4 * 2.425),      # 0 C: charge region 0-25, discharge region -20-10
    (10.0, 4 * 1.455, -4 * 14.550),    # boundary 10 C -> upper discharge region (10-25)
    (24.9, 4 * 1.455, -4 * 14.550),
    (25.0, 4 * 3.395, -4 * 7.275),     # boundary 25 C -> upper regions (25-45 / 25-55)
    (25.1, 4 * 3.395, -4 * 7.275),
    (45.0, 4 * 3.395, -4 * 7.275),
    (55.0, None, -4 * 7.275),          # charge undefined above 45 C
])
def test_current_recommendations_follow_spec_regions_and_boundary_rule(t_c, occ, ocd):
    if occ is None:
        with pytest.raises(ValueError):
            recommend("OCC", temperature_c=t_c)
    else:
        assert recommend("OCC", temperature_c=t_c, np_cells=4).trip == pytest.approx(round(occ * DEFAULT_SHARING_FACTOR, 2))
    assert recommend("OCD", temperature_c=t_c, np_cells=4).trip == pytest.approx(round(ocd * DEFAULT_SHARING_FACTOR, 2))


def test_np_scaling_and_signs():
    r2 = recommend("OCD", temperature_c=25.0, np_cells=2)
    r8 = recommend("OCD", temperature_c=25.0, np_cells=8)
    # linear in Np up to the 0.01 A rounding applied per recommendation (4 x 0.005 A worst case)
    assert r8.trip == pytest.approx(4 * r2.trip, abs=0.05)
    assert r2.trip < r2.recovery <= 0.0           # OCD: trip < recovery <= 0 (DUT contract)
    o = recommend("OCC", temperature_c=25.0, np_cells=4)
    assert o.trip > o.recovery >= 0.0             # OCC: trip > recovery >= 0


def test_every_recommendation_records_source_and_assumptions():
    for ch, r in recommend_all().items():
        assert r.status == "assumed", ch
        assert r.source["doc"] and r.source["page"], ch
        assert r.derivation, ch
        assert any(a.startswith("A-DLY") for a in r.assumptions), ch   # delays are explicitly team assumptions
        f = r.to_requirement_fields()
        assert f["condition_threshold"]["value"] == r.trip
        assert f["recovery_threshold"]["value"] == r.recovery
