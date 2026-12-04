"""The profile: the six quiz answers plus the dashboard's what-if controls.

Saved on the server as data/profile.json (git-ignored; data/users/<id>/profile.json for
someone signed in with Google), never in the browser. Key names match
eval/profiles/default.json and engine/fields.md, so a saved profile can go straight to the
agent as its --profile.

The six quiz questions start as None (not answered yet). A control left as None is filled in
when the plan is built: the 401(k) percent with the rate that gets the full match, the health
plan with the lowest-cost plan for the doctor-visits answer.
"""
import json
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .settings import LOCAL_USER, profile_path

QUIZ_KEYS = ("filing_status", "city", "coverage", "doctor_visits", "emergency_fund_months", "student_loans")

FilingStatus = Literal["single", "married_filing_jointly", "married_filing_separately", "head_of_household"]
Coverage = Literal["employee_only", "employee_spouse", "employee_children", "family"]
PayFrequency = Literal["weekly", "biweekly", "semimonthly", "monthly"]
# How often a bonus is paid, and the payments a year that makes. "once" is a one-time payment.
BonusPaid = Literal["yearly", "twice_a_year", "quarterly", "monthly", "once"]
BONUS_PAYMENTS = {"yearly": 1, "twice_a_year": 2, "quarterly": 4, "monthly": 12, "once": 1}


class StudentLoan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    balance: float = Field(ge=0, description="usd still owed")
    rate_percent: float = Field(ge=0, le=100, description="yearly interest, 4.5 means 4.5%")
    term_years: float = Field(default=10, gt=0, description="years left; 10 is the standard federal plan")
    type: Literal["federal", "private"] = "federal"


class W4(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step2_checked: bool = False
    step3_credits: float = Field(default=0, ge=0)
    step4a_other_income: float = Field(default=0, ge=0)
    step4b_deductions: float = Field(default=0, ge=0)
    step4c_extra: float = Field(default=0, ge=0)


class TypedPlan(BaseModel):
    """A health plan typed in, for the person's own coverage."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    plan_type: Literal["hdhp", "ppo", "hmo", "epo"]
    premium_per_check: float = Field(ge=0)
    deductible: float = Field(ge=0, description="usd per year")
    out_of_pocket_max: float = Field(ge=0, description="usd per year")
    employer_hsa_annual: float = Field(default=0, ge=0, description="usd per year; only counts on an HDHP")


class TypedMatch(BaseModel):
    """The 401(k) match: match_percent of what you put in, up to a percent of pay, or up to the
    IRS limit (every cap None), or up to a share of the IRS limit, or up to a dollar amount of match."""
    model_config = ConfigDict(extra="forbid")
    match_percent: float = Field(ge=0, le=500)
    up_to_percent_of_pay: Optional[float] = Field(default=None, gt=0, le=100)
    up_to_percent_of_irs_limit: Optional[float] = Field(default=None, gt=0, le=100)
    max_match_per_year: Optional[float] = Field(default=None, gt=0, description="usd: the most the company adds")

    @model_validator(mode="after")
    def one_cap(self):
        caps = (self.up_to_percent_of_pay, self.up_to_percent_of_irs_limit, self.max_match_per_year)
        if sum(cap is not None for cap in caps) > 1:
            raise ValueError("a match has one cap: a percent of pay, a share of the IRS limit, or a dollar amount")
        return self


class TypedRsu(BaseModel):
    """A stock grant (RSUs): its value, and how it vests."""
    model_config = ConfigDict(extra="forbid")
    grant_value: float = Field(ge=0, description="usd, as the offer states it")
    vesting_years: float = Field(gt=0, le=20)
    vests_per_year: int = Field(default=4, ge=1, le=12)
    first_vest_months: Optional[float] = Field(default=None, gt=0, le=240, description="None: one interval in")


class TypedBonus(BaseModel):
    """A bonus beyond the Pay card's yearly one: a percent of salary or an amount, yearly or once."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    percent: Optional[float] = Field(default=None, ge=0, le=500, description="% of salary")
    amount: Optional[float] = Field(default=None, ge=0, description="usd, for the whole year")
    paid: BonusPaid = Field(default="yearly", description="how often; the percent or amount is for the whole year")
    once: bool = Field(default=False, description="the same as paid: once; kept for profiles saved before `paid`")

    @model_validator(mode="after")
    def percent_or_amount(self):
        if (self.percent is None) == (self.amount is None):
            raise ValueError("a bonus is a percent of salary or an amount, one of them")
        if self.once and self.paid == "yearly":
            self.paid = "once"
        self.once = self.paid == "once"
        return self


class TypedEspp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    discount_percent: float = Field(ge=0, lt=100)
    offering_period_months: float = Field(gt=0, le=60)
    lookback: bool = False
    holding_period_months: Optional[float] = Field(default=None, ge=0, description="None: not stated")
    max_contribution_percent: Optional[float] = Field(default=None, gt=0, le=100)


class Typed(BaseModel):
    """Values typed in because no document gave them. Each one is used ahead of the documents."""
    model_config = ConfigDict(extra="forbid")
    health_plans: list[TypedPlan] = []
    match: Optional[TypedMatch] = None
    espp: Optional[TypedEspp] = None
    rsu: Optional[TypedRsu] = None
    bonuses: list[TypedBonus] = Field(default=[], max_length=10)
    enrollment_deadline: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The six quiz questions.
    filing_status: Optional[FilingStatus] = Field(default=None, description="W-4 Step 1(c)")
    city: Optional[str] = Field(default=None, description="Where you work; picks the city wage tax, if any")
    coverage: Optional[Coverage] = Field(default=None, description="Who the health plan covers")
    doctor_visits: Optional[Literal["rarely", "a_few_times", "often"]] = None
    emergency_fund_months: Optional[float] = Field(default=None, ge=0, description="Months of expenses saved")
    student_loans: Optional[list[StudentLoan]] = Field(default=None, description="[] means no loans")

    # Dashboard controls (the what-if sliders and pickers).
    health_plan: Optional[str] = Field(default=None, description="Plan name as the guide writes it")
    # The 401(k) choice. The app's control sets dollars a year; the percent is how the eval's
    # profiles say it. Dollars win when both are set; with neither, it starts at the full match.
    retirement_401k_per_year: Optional[float] = Field(default=None, ge=0)
    retirement_401k_percent: Optional[float] = Field(default=None, ge=0, le=100)
    retirement_401k_type: Literal["traditional", "roth"] = "traditional"
    espp_percent: float = Field(default=0, ge=0, le=100)
    hsa_per_year: Optional[float] = Field(default=None, ge=0, description="Your own HSA money through payroll, usd a year; "
                                                                          "used only while the chosen plan has an HSA")
    savings_goal_per_check: float = Field(default=600, ge=0, description="usd per check, across every account")
    age: Optional[int] = Field(default=None, ge=14, le=120)

    # Typed in on the Pay card. Salary and frequency are for when no document states them (no
    # offer letter) and are used ahead of the documents when set; the other two no document gives.
    annual_salary: Optional[float] = Field(default=None, ge=0)
    pay_frequency: Optional[PayFrequency] = None
    bonus_percent: Optional[float] = Field(default=None, ge=0, le=500, description="Expected yearly bonus, % of salary")
    bonus_paid: BonusPaid = Field(default="yearly", description="How often that bonus is paid")
    start_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$",
                                      description="First day of work, when no document states it")
    extra_pay_per_check: Optional[float] = Field(default=None, ge=0, description="Other taxable pay on every check")

    # Not asked yet: the engine's defaults.
    state: Literal["CO"] = "CO"
    w4: W4 = W4()
    co_dr0004_submitted: bool = False

    # Values typed in on the Documents screen for what no document gave.
    typed: Typed = Typed()

    # Checklist items the new hire ticked off.
    checklist_done: list[str] = []


def quiz_complete(profile):
    return all(profile.get(key) is not None for key in QUIZ_KEYS)


def load_profile(user=LOCAL_USER):
    """A person's saved profile as a dict, or the defaults when nothing is saved yet."""
    path = profile_path(user)
    saved = json.loads(path.read_text()) if path.is_file() else {}
    return Profile(**saved).model_dump()


def merged(profile, changes):
    """`profile` with `changes` applied and checked; raises pydantic.ValidationError on a bad value."""
    return Profile(**{**profile, **changes}).model_dump()


def save_profile(changes, user=LOCAL_USER):
    """Apply `changes` to a person's saved profile, write it, and return it."""
    profile = merged(load_profile(user), changes)
    path = profile_path(user)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, indent=2) + "\n")
    return profile
