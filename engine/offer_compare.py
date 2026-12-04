"""Job offers side by side, as the person describes them (offer letters or what they type in).

Plain function, no model calls. For each offer:
  - totals before tax: cash pay, stock (RSUs) a year, a sign-on bonus, employer 401(k) money;
    the first year with the sign-on and later years without it
  - take-home, from the paycheck and bonus calculators, for an offer in Colorado; anywhere else
    there are no tax tables here, so take-home is left out and the note says so (never guessed)
  - cautions: stock is not cash, sign-on bonuses often must be paid back, cost of living differs
And the difference between the first two offers, figure by figure.
"""
from .bonus import bonus
from .compare import changes
from .config import periods_per_year, resolve
from .money import cents, require_non_negative
from .paycheck import paycheck

COLORADO = "CO"
CAUTIONS = {
    "rsu_not_cash": "Stock (RSUs) is not cash: it usually vests over several years, its value moves with the "
                    "share price, and it is taxed as pay when it vests.",
    "sign_on_repayment": "Sign-on bonuses often have to be paid back if you leave within a set time; check the "
                         "offer for a repayment clause.",
    "employer_401k_vesting": "Employer 401(k) money may vest over years; leaving early can forfeit part of it.",
    "cost_of_living": "Cost of living, rent above all, differs a lot between cities and is not counted here.",
}


def _one(offer, filing_status, config):
    name = offer.get("name") or "Offer"
    salary = offer["annual_salary"]
    frequency = offer.get("pay_frequency") or "biweekly"
    state = (offer.get("state") or COLORADO).upper()
    city = offer.get("city")
    rsu = offer.get("rsu_per_year") or 0
    sign_on = offer.get("sign_on_bonus") or 0
    employer_401k = offer.get("employer_401k_per_year") or 0
    require_non_negative(annual_salary=salary, rsu_per_year=rsu, sign_on_bonus=sign_on,
                         employer_401k_per_year=employer_401k)

    later = cents(salary + rsu + employer_401k)
    out = {"name": name, "state": state, "city": city, "cash_pay_per_year": cents(salary),
           "rsu_per_year": cents(rsu), "sign_on_bonus": cents(sign_on),
           "employer_401k_per_year": cents(employer_401k),
           "first_year_total": cents(later + sign_on), "later_year_total": later,
           "take_home": None, "take_home_note": None, "cautions": [], "warnings": []}

    if state == COLORADO:
        check = paycheck(salary, frequency, filing_status, city=city, config=config)
        out["take_home"] = {
            "pay_frequency": frequency,
            "checks_per_year": periods_per_year(frequency, config),
            "net_pay_per_check": check["net_pay"],
            "sign_on_after_withholding": bonus(salary, bonus_amount=sign_on, config=config)["net"] if sign_on else None,
            "note": "No 401(k) contribution or health premium taken out; set those on the plan screen.",
        }
    else:
        out["take_home_note"] = (f"Take-home isn't calculated for {state}: only Colorado's tax tables are here. "
                                 "Compare the totals before tax, and check that state's income tax.")

    limit = config.get("retirement.total_additions_limit_415c")
    if employer_401k > limit:
        out["warnings"].append(f"${employer_401k:,.0f} a year of employer 401(k) money is over the IRS limit for "
                               f"all 401(k) money, ${limit:,.0f}; ask how the rest is paid.")
    if rsu:
        out["cautions"].append({"id": "rsu_not_cash", "message": CAUTIONS["rsu_not_cash"]})
    if sign_on:
        out["cautions"].append({"id": "sign_on_repayment", "message": CAUTIONS["sign_on_repayment"]})
    if employer_401k:
        out["cautions"].append({"id": "employer_401k_vesting", "message": CAUTIONS["employer_401k_vesting"]})
    return out


def offer_compare(offers, filing_status, *, config=None):
    """offers: [{"name", "annual_salary": usd, "state": "CO" (default), "city", "pay_frequency"
    (default biweekly), "rsu_per_year": usd, "sign_on_bonus": usd, "employer_401k_per_year": usd}].
    filing_status: from the quiz, for take-home."""
    config = resolve(config)
    if not offers:
        raise ValueError("give at least one offer")
    results = [_one(offer, filing_status, config) for offer in offers]
    out = {"offers": results, "difference": None,
           "cautions": [{"id": "cost_of_living", "message": CAUTIONS["cost_of_living"]}],
           "sources": [config.source("retirement.total_additions_limit_415c")]}
    if len(results) > 1:
        first, second = results[0], results[1]
        keys = ("cash_pay_per_year", "rsu_per_year", "sign_on_bonus", "employer_401k_per_year",
                "first_year_total", "later_year_total")
        out["difference"] = {"of": [second["name"], first["name"]],
                             "changes": changes({k: first[k] for k in keys}, {k: second[k] for k in keys})}
    return out
