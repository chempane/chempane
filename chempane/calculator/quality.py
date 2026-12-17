"""Laboratory statistics for independent measurements and matched pairs."""

from math import hypot, sqrt, ulp
from statistics import mean, stdev
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.stats import _grubbs_critical_exact, _t_quantile

Reading = Annotated[float, Field(ge=-1e30, le=1e30)]
Positive = Annotated[float, Field(ge=1e-30, le=1e30)]
Series = Annotated[list[Reading], Field(min_length=2, max_length=100)]


class _Quality(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, json_schema_extra=without_titles)


class ReplicateStats(_Quality):
    """Repeatability and optional bias against a fixed reference."""

    method: Literal["replicate_stats"]
    values: Series
    reference: Reading | None = None


class OneSampleT(_Quality):
    method: Literal["one_sample_t"]
    values: Series
    reference: Reading


class CompareMeans(_Quality):
    """Matched pairs in order or independent samples for Welch."""

    method: Literal["paired_t", "welch_t"]
    values: Series
    other: Series


class GrubbsCheck(_Quality):
    method: Literal["grubbs"]
    values: list[Reading] = Field(min_length=3, max_length=100)


class ControlChart(_Quality):
    """Individual observations with a fixed target and independent baseline SD."""

    method: Literal["control_chart"]
    values: list[Reading] = Field(min_length=1, max_length=100)
    target: Reading
    control_sd: Positive


class UncertaintyBudget(_Quality):
    """Independent standard uncertainties paired with signed sensitivity coefficients."""

    method: Literal["uncertainty_budget"]
    estimate: Reading
    standard_uncertainties: list[Positive] = Field(min_length=1, max_length=100)
    sensitivities: list[Reading] = Field(min_length=1, max_length=100)
    coverage_factor: float = Field(ge=1, le=100)


QualityRequest = ReplicateStats | OneSampleT | CompareMeans | GrubbsCheck | ControlChart | UncertaintyBudget


def _interval(estimate: float, se: float, df: float) -> tuple[float, str]:
    # Keine Tabellenrundung der Welch-Freiheitsgrade.
    critical = _t_quantile(.975, df)
    radius = critical * se
    return critical, (
        f"95% CI = {estimate:.6g} ± {critical:.6g} × {se:.6g} "
        f"= [{estimate - radius:.6g}, {estimate + radius:.6g}] (df = {df:.6g})."
    )


def _replicates(q: ReplicateStats) -> str:
    n, avg, sd = len(q.values), mean(q.values), stdev(q.values)
    lines = [
        "# Replicate statistics",
        f"n = {n}, mean = {avg:.6g}, sample SD = {sd:.6g} (divisor n − 1).",
        f"RSD = {100 * sd / abs(avg):.6g}% (100 × SD / |mean|)." if avg else "RSD undefined at zero mean.",
    ]
    if q.reference is not None:
        bias = avg - q.reference
        lines.append(f"Against fixed reference {q.reference:.6g}, mean − reference gives bias = {bias:.6g}.")
        lines.append(f"Relative bias = 100 × bias / reference = {100 * bias / q.reference:.6g}%."
                     if q.reference else "Relative to zero: relative bias undefined.")
    if sd:
        lines.append("Mean " + _interval(avg, sd / sqrt(n), n - 1)[1])
    else:
        lines.append("Mean interval unavailable: no observed spread.")
    lines.append("Assumes independent, approximately normal repeats. This describes repeatability only.")
    return "\n\n".join(lines)


def _t_test(q: OneSampleT | CompareMeans) -> str:
    n = len(q.values)
    df = n - 1
    if isinstance(q, OneSampleT):
        title = "One-sample t-test"
        delta = mean(q.values) - q.reference
        sd = stdev(q.values)
        details = f"Mean − fixed reference = {mean(q.values):.6g} − ({q.reference:.6g})"
    elif q.method == "paired_t":
        if n != len(q.other):
            raise ValueError("Provide the same number of observations in matching order.")
        title = "Paired t-test"
        diffs = [a - b for a, b in zip(q.values, q.other)]
        # Nur wenn alle Rundungsintervalle einen gemeinsamen Wert haben,
        # ist eine konstante Differenz mit den Messwerten vereinbar.
        errors = [ulp(a) + ulp(b) + ulp(d) for a, b, d in zip(q.values, q.other, diffs)]
        if max(d - e for d, e in zip(diffs, errors)) <= min(d + e for d, e in zip(diffs, errors)):
            raise ValueError("The standard error is zero within the precision of the pairs.")
        delta, sd = mean(diffs), stdev(diffs)
        details = f"Mean of {n} paired differences (values − other)"
    else:
        title = "Welch t-test"
        m = len(q.other)
        a, b = stdev(q.values) / sqrt(n), stdev(q.other) / sqrt(m)
        se = hypot(a, b)
        if not se:
            raise ValueError("The standard error is zero. Check the measurements.")
        # Normierte Varianzanteile vermeiden Über- und Unterlauf bei s⁴.
        df = 1 / ((a / se)**4 / (n - 1) + (b / se)**4 / (m - 1))
        delta = mean(q.values) - mean(q.other)
        details = (f"Independent samples (n = {n}, {m}). SE = √(SD₁²/n₁ + SD₂²/n₂) = "
                   f"√({a:.6g}² + {b:.6g}²). Mean difference = {mean(q.values):.6g} − ({mean(q.other):.6g})")
    if q.method != "welch_t":
        se = sd / sqrt(n)
        if not se:
            raise ValueError("The standard error is zero. Check the measurements or pair differences.")
        details = f"SE = SD / √n = {sd:.6g} / √{n}. " + details
    critical, interval = _interval(delta, se, df)
    t = delta / se
    verdict = "Reject H0" if abs(t) > critical else "Do not reject H0"
    return (
        f"# {title}\n\n{details} = {delta:.6g}.\n\n"
        f"t = difference / SE = {delta:.6g} / {se:.6g} = {t:.6g}. "
        f"**{verdict}** (zero mean difference, two-sided α = 0.05, critical |t| = {critical:.6g}).\n\n"
        f"Difference {interval}\n\nAssumes independent observations or pairs and approximate "
        "normality of the samples or pair differences. Non-rejection does not establish equivalence."
    )


def _grubbs(q: GrubbsCheck) -> str:
    n, avg, sd = len(q.values), mean(q.values), stdev(q.values)
    if not sd:
        raise ValueError("Grubbs requires nonzero spread.")
    pos, x = max(enumerate(q.values, 1), key=lambda pair: abs(pair[1] - avg))
    g = abs(x - avg) / sd
    critical = _grubbs_critical_exact(n)
    verdict = "Flag for review" if g > critical else "No flag"
    return (
        "# Grubbs check\n\n"
        f"G = |x − mean| / SD = |{x:.6g} − ({avg:.6g})| / {sd:.6g} = {g:.6g}. "
        f"Critical G = {critical:.6g} (n = {n}, two-sided α = 0.05).\n\n"
        f"Observation #{pos}: **{verdict}**. No value removed. "
        "For one suspected outlier in approximately normal data. Do not iterate after exclusion."
    )


def _control(q: ControlChart) -> str:
    width = 3 * q.control_sd
    low, high = q.target - width, q.target + width
    tolerance = 2 * ulp(max(abs(q.target), width))
    flagged = [f"#{i}" for i, x in enumerate(q.values, 1)
               if not low - tolerance <= x <= high + tolerance]
    return (
        "# Individual QC limits\n\n"
        f"Target ± 3 × baseline SD = {q.target:.6g} ± 3 × {q.control_sd:.6g} "
        f"= [{low:.6g}, {high:.6g}].\n\nOutside limits: {', '.join(flagged) or 'none'} "
        f"({len(flagged)} of {len(q.values)}).\n\nSingle-point rule only. "
        "Use an independent stable baseline for individual readings. Control limits are not specifications."
    )


def _budget(q: UncertaintyBudget) -> str:
    if len(q.standard_uncertainties) != len(q.sensitivities):
        raise ValueError("Provide one sensitivity coefficient per uncertainty.")
    pairs = list(zip(q.standard_uncertainties, q.sensitivities))
    contributions = [u * c for u, c in pairs]
    combined = hypot(*contributions)
    if not combined:
        raise ValueError("At least one sensitivity must be nonzero.")
    k = q.coverage_factor
    expanded = k * combined
    rows = [
        f"- #{i}: {c:.6g} × {u:.6g} = {v:.6g} ({100 * (v / combined)**2:.5g}% of variance)"
        for i, ((u, c), v) in enumerate(zip(pairs, contributions), 1)
    ]
    return (
        "# Uncertainty budget\n\nFirst-order propagation of independent standard uncertainties. "
        "Each cᵢ × uᵢ is in output units.\n\n" + "\n".join(rows) +
        f"\n\n√Σ(cᵢ × uᵢ)² gives u_c = {combined:.6g}. U = k × u_c = {expanded:.6g} (k = {k:.6g})."
        f"\n\nResult with expanded uncertainty: **{q.estimate:.6g} ± {expanded:.6g}**. "
        "The coverage factor alone does not establish a confidence level."
    )


def evaluate(request: QualityRequest) -> str:
    """Return a calculation using the measurement units supplied by the caller."""
    if isinstance(request, ReplicateStats):
        return _replicates(request)
    if isinstance(request, (OneSampleT, CompareMeans)):
        return _t_test(request)
    if isinstance(request, GrubbsCheck):
        return _grubbs(request)
    if isinstance(request, ControlChart):
        return _control(request)
    return _budget(request)
