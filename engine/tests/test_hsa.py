"""Your own HSA contribution: held to the room the IRS limit leaves after the company's money. Hand-worked."""
import pytest

from engine.benefits_cost import hsa_election


def test_a_choice_inside_the_room(config):
    """Self-only limit 4,400; the company adds 750, so 3,650 is yours to fill. 2,600 a year is 100 a check."""
    r = hsa_election(2600, "biweekly", "employee_only", employer_hsa_annual=750, config=config)
    assert r == {"per_year": 2600.00, "per_check": 100.00, "room_per_year": 3650.00, "limit_per_year": 4400,
                 "employer_per_year": 750.00, "held_to_the_room": False}


def test_a_choice_above_the_room_is_held_to_it(config):
    r = hsa_election(5000, "biweekly", "employee_only", employer_hsa_annual=750, config=config)
    assert (r["per_year"], r["per_check"], r["held_to_the_room"]) == (3650.00, 140.38, True)      # 3,650 / 26


def test_family_coverage_and_the_catch_up(config):
    """Any coverage with a dependent uses the family limit, 8,750. At 55 the limit is 1,000 higher."""
    assert hsa_election(0, "biweekly", "family", config=config)["room_per_year"] == 8750.00
    assert hsa_election(0, "biweekly", "employee_children", employer_hsa_annual=1500, config=config)["room_per_year"] == 7250.00
    assert hsa_election(0, "biweekly", "employee_only", age=55, config=config)["limit_per_year"] == 5400
    # company money above the limit leaves no room
    assert hsa_election(1000, "monthly", "employee_only", employer_hsa_annual=5000, config=config)["per_year"] == 0


def test_bad_input_is_refused(config):
    with pytest.raises(ValueError):
        hsa_election(-1, "biweekly", "employee_only", config=config)
    with pytest.raises(ValueError):
        hsa_election(1000, "fortnightly", "employee_only", config=config)
