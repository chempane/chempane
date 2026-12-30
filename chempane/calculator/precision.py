"""Independent variance comparison and purity by mass balance."""

from math import exp, fsum, isfinite, lgamma, log, log1p
from statistics import variance
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.working import Step, Working

_Reading = Annotated[float, Field(ge=-1e30, le=1e30)]
_Percent = Annotated[float, Field(ge=0, le=100)]


class _Model(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class VarianceFTest(_Model):
    """Two-sided F-test for the variances of two independent samples."""

    method: Literal["f_test"]
    values: list[_Reading] = Field(min_length=2, max_length=100)
    other: list[_Reading] = Field(min_length=2, max_length=100)
    alpha: Literal[0.05, 0.01] = 0.05


class MassBalancePurity(_Model):
    """Mass percentages of one sample. Organic impurities may instead refer to its organic fraction."""

    method: Literal["mass_balance_purity"]
    water_pct: _Percent = 0.0
    solvents_pct: _Percent = 0.0
    residue_pct: _Percent = 0.0
    organic_impurities_pct: list[_Percent] = Field(default_factory=list, max_length=50)
    organic_basis: Literal["as_is", "organic_fraction"] = "as_is"


PrecisionRequest = VarianceFTest | MassBalancePurity


def _betacf(a: float, b: float, x: float) -> float:
    """Evaluate the incomplete beta continued fraction by the modified Lentz method."""
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        m2 = 2 * m
        for num in (m * (b - m) * x / ((a + m2 - 1) * (a + m2)),
                    -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1))):
            d = 1.0 + num * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-15:
            return h
    raise ArithmeticError("incomplete beta did not converge")


def _betai(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * log(x) + b * log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def _f_upper_tail(f: float, d1: int, d2: int) -> float:
    """P(F > f) for F(d1, d2)."""
    return _betai(d2 / 2, d1 / 2, d2 / (d2 + d1 * f))


def _f_upper_quantile(q: float, d1: int, d2: int) -> float:
    """Find f with P(F > f) = q by bisection."""
    lo, hi = 0.0, 1.0
    while _f_upper_tail(hi, d1, d2) > q:
        lo, hi = hi, hi * 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if _f_upper_tail(mid, d1, d2) > q:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-12 * hi:
            break
    return (lo + hi) / 2


def _f_test(q: VarianceFTest) -> Working:
    v1, v2 = variance(q.values), variance(q.other)
    if not v1 and not v2:
        raise ValueError("Both samples have zero spread; there is no variance to compare.")
    if not v1 or not v2:
        raise ValueError("One sample has zero spread, so the variance ratio is undefined. Check resolution and readings.")
    n1, n2 = len(q.values), len(q.other)
    if v1 >= v2:
        big, small, d1, d2, lead = v1, v2, n1 - 1, n2 - 1, "values"
    else:
        big, small, d1, d2, lead = v2, v1, n2 - 1, n1 - 1, "other"
    f = big / small
    if not isfinite(f):
        raise ValueError("Variance ratio out of range. Check the readings.")
    # Bei ungleichen Freiheitsgraden kann selbst für F > 1 die untere Fläche kleiner sein.
    upper = _f_upper_tail(f, d1, d2)
    lower = _f_upper_tail(1 / f, d2, d1)
    p = min(1.0, 2 * min(upper, lower))
    direction = ">" if upper <= lower else "<"
    critical = _f_upper_quantile(q.alpha / 2, d1, d2)
    w = Working("F-test for two variances", "\n\n")
    w.add("{a.symbol} = {a.shown}; {b.symbol} = {b.shown}.", a=Step(f"s² (values, n = {n1})", value=v1, fmt="{:.6g}"),
          b=Step(f"s² (other, n = {n2})", value=v2, fmt="{:.6g}"))
    w.add("{f.symbol} = {f.formula} = {f.put} = **{f.shown}** ({f.note}).", results=("f",),
          f=Step("F", "larger / smaller s²", f"{big:.6g} / {small:.6g}", f, "{:.6g}",
                 note=f"df = {d1}, {d2}; larger variance in {lead}"))
    w.add("{c.symbol} = {c.shown} ({c.note}). {p.symbol} = {p.put} = **{p.shown}**.", results=("p",),
          c=Step("Critical F", value=critical, fmt="{:.6g}", note=f"two-sided α = {q.alpha:g}"),
          p=Step("p", put=f"2 · P(F {direction} {f:.6g})", value=p, fmt="{:.4g}"))
    w.add("**{v.shown}** ({v.note}).", results=("v",),
          v=Step(title="Verdict", value="Reject H0" if f > critical else "Do not reject H0", note="equal variances"))
    w.say("Assumes two independent samples from approximately normal populations. The F-test reacts "
          "strongly to non-normal data and outliers. Non-rejection does not establish equal precision.")
    return w


def _purity(q: MassBalancePurity) -> Working:
    if not (q.model_fields_set & {"water_pct", "solvents_pct", "residue_pct"} or q.organic_impurities_pct):
        raise ValueError("Provide at least one measured impurity percentage.")
    volatile = q.water_pct + q.solvents_pct
    non_organic = volatile + q.residue_pct
    organic = fsum(q.organic_impurities_pct)
    if non_organic >= 100:
        raise ValueError("Water, solvents and residue add up to 100 % or more. Check that all values are % (m/m) of the same sample.")
    if organic >= 100:
        raise ValueError("Related substances add up to 100 % or more. Check the percentages.")
    terms = f"{q.water_pct:g} + {q.solvents_pct:g} + {q.residue_pct:g}"
    org = " + ".join(f"{v:g}" for v in q.organic_impurities_pct) or "0"
    w = Working("Mass-balance purity", "\n\n")
    if q.organic_basis == "as_is":
        if non_organic + organic >= 100:
            raise ValueError("All impurities add up to 100 % or more. Check that all values refer to the same sample basis.")
        purity = 100 - non_organic - organic
        w.say("All contributions as % (m/m) of the sample as received:")
        put = f"100 − ({terms}) − ({org}) = 100 − {non_organic:.6g} − {organic:.6g}"
    else:
        purity = (100 - non_organic) * (100 - organic) / 100
        w.say("Related substances as mass percentages of the organic fraction:")
        put = f"(100 − ({terms})) × (100 − ({org})) / 100 = {100 - non_organic:.6g} × {100 - organic:.6g} / 100"
    w.eq(Step("P", put=put, value=purity, fmt="{:.6g} %"), bold=True, after=".")
    dry = purity / (100 - volatile) * 100
    w.add("{s.title}: {s.put} = {s.shown}.", s=Step(title="On the dried, solvent-free basis", put=f"P × 100 / (100 − {volatile:.6g})",
                                                    value=dry, fmt="{:.6g} %"))
    w.say("Omitted contributions are treated as zero. Use non-overlapping mass fractions from the same sample. "
          "Undetected impurities stay hidden; a mass balance does not replace an assay.")
    return w


def evaluate(request: PrecisionRequest) -> Working:
    if isinstance(request, VarianceFTest):
        return _f_test(request)
    return _purity(request)
