"""Laboratory statistics for independent measurements and matched pairs."""

from math import hypot, sqrt, ulp
from statistics import mean, stdev
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from chempane.calculator.schema import without_titles
from chempane.calculator.stats import _grubbs_critical_exact, _t_quantile
from chempane.calculator.working import Caution, Step, Working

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


def _interval(estimate: float, se: float, df: float) -> tuple[float, Step]:
    # Keine Tabellenrundung der Welch-Freiheitsgrade.
    critical = _t_quantile(.975, df)
    radius = critical * se
    return critical, Step(
        "95% CI", put=f"{estimate:.6g} ± {critical:.6g} × {se:.6g}",
        value=f"[{estimate - radius:.6g}, {estimate + radius:.6g}]", note=f"df = {df:.6g}",
    )


def _replicates(q: ReplicateStats) -> Working:
    n, avg, sd = len(q.values), mean(q.values), stdev(q.values)
    w = Working("Replicate statistics", "\n\n")
    w.add("{n.symbol} = {n.shown}, {m.symbol} = {m.shown}, {s.symbol} = {s.shown} ({s.note}).", results=("m",),
          n=Step("n", value=n), m=Step("mean", value=avg, fmt="{:.6g}"),
          s=Step("sample SD", value=sd, fmt="{:.6g}", note="divisor n − 1"))
    if avg:
        w.add("{r.symbol} = {r.shown} ({r.formula}).", results=("r",),
              r=Step("RSD", "100 × SD / |mean|", value=100 * sd / abs(avg), fmt="{:.6g}%"))
    else:
        w.say(Caution("RSD undefined at zero mean."))
    if q.reference is not None:
        bias = avg - q.reference
        w.add("Against {r.symbol} {r.shown}, {b.formula} gives {b.symbol} = {b.shown}.",
              r=Step("fixed reference", value=q.reference, fmt="{:.6g}"), b=Step("bias", "mean − reference", value=bias, fmt="{:.6g}"))
        if q.reference:
            w.add("{r.symbol} = {r.formula} = {r.shown}.",
                  r=Step("Relative bias", "100 × bias / reference", value=100 * bias / q.reference, fmt="{:.6g}%"))
        else:
            w.say("Relative to zero: relative bias undefined.")
    if sd:
        w.add("Mean {c.symbol} = {c.put} = {c.shown} ({c.note}).", c=_interval(avg, sd / sqrt(n), n - 1)[1])
    else:
        w.say(Caution("Mean interval unavailable: no observed spread."))
    w.say("Assumes independent, approximately normal repeats. This describes repeatability only.")
    return w


def _t_test(q: OneSampleT | CompareMeans) -> Working:
    n = len(q.values)
    df = n - 1
    if isinstance(q, OneSampleT):
        title = "One-sample t-test"
        delta = mean(q.values) - q.reference
        sd = stdev(q.values)
        difference = Step("Mean − fixed reference", put=f"{mean(q.values):.6g} − ({q.reference:.6g})", value=delta, fmt="{:.6g}")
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
        difference = Step(f"Mean of {n} paired differences (values − other)", value=delta, fmt="{:.6g}")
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
        difference = Step("Mean difference", put=f"{mean(q.values):.6g} − ({mean(q.other):.6g})", value=delta, fmt="{:.6g}")
    w = Working(title, "\n\n")
    if q.method == "welch_t":
        w.say(f"Independent samples (n = {n}, {m}).")
        w.add("{s.symbol} = {s.formula} = {s.put}.", cont=True, s=Step("SE", "√(SD₁²/n₁ + SD₂²/n₂)", f"√({a:.6g}² + {b:.6g}²)"))
    else:
        se = sd / sqrt(n)
        if not se:
            raise ValueError("The standard error is zero. Check the measurements or pair differences.")
        w.add("{s.symbol} = {s.formula} = {s.put}.", s=Step("SE", "SD / √n", f"{sd:.6g} / √{n}"))
    w.add("{d.symbol} = " + ("{d.put} = " if difference.put else "") + "{d.shown}.", cont=True, d=difference)
    critical, interval = _interval(delta, se, df)
    t = delta / se
    w.add("{t.symbol} = {t.formula} = {t.put} = {t.shown}. **{v.shown}** ({v.note}).", results=("v", "t"),
          t=Step("t", "difference / SE", f"{delta:.6g} / {se:.6g}", t, "{:.6g}"),
          v=Step(title="Verdict", value="Reject H0" if abs(t) > critical else "Do not reject H0",
                 note=f"zero mean difference, two-sided α = 0.05, critical |t| = {critical:.6g}"))
    w.add("Difference {c.symbol} = {c.put} = {c.shown} ({c.note}).", c=interval)
    w.say("Assumes independent observations or pairs and approximate "
          "normality of the samples or pair differences. Non-rejection does not establish equivalence.")
    return w


def _grubbs(q: GrubbsCheck) -> Working:
    n, avg, sd = len(q.values), mean(q.values), stdev(q.values)
    if not sd:
        raise ValueError("Grubbs requires nonzero spread.")
    pos, x = max(enumerate(q.values, 1), key=lambda pair: abs(pair[1] - avg))
    g = abs(x - avg) / sd
    critical = _grubbs_critical_exact(n)
    flagged = g > critical
    w = Working("Grubbs check", "\n\n")
    w.add("{g.symbol} = {g.formula} = {g.put} = {g.shown}. {c.symbol} = {c.shown} ({c.note}).", results=("g",),
          g=Step("G", "|x − mean| / SD", f"|{x:.6g} − ({avg:.6g})| / {sd:.6g}", g, "{:.6g}"),
          c=Step("Critical G", value=critical, fmt="{:.6g}", note=f"n = {n}, two-sided α = 0.05"))
    w.add("{v.title}: **{v.shown}**. {v.note}.", results=("v",),
          v=Step(title=f"Observation #{pos}", value="Flag for review" if flagged else "No flag", note="No value removed", warn=flagged))
    w.also("For one suspected outlier in approximately normal data. Do not iterate after exclusion.")
    return w


def _control(q: ControlChart) -> Working:
    width = 3 * q.control_sd
    low, high = q.target - width, q.target + width
    tolerance = 2 * ulp(max(abs(q.target), width))
    flagged = [f"#{i}" for i, x in enumerate(q.values, 1)
               if not low - tolerance <= x <= high + tolerance]
    w = Working("Individual QC limits", "\n\n")
    w.eq(Step("Target ± 3 × baseline SD", put=f"{q.target:.6g} ± 3 × {q.control_sd:.6g}", value=f"[{low:.6g}, {high:.6g}]"), after=".")
    w.add("{o.title}: {o.shown} ({o.note}).", results=("o",),
          o=Step(title="Outside limits", value=", ".join(flagged) or "none", note=f"{len(flagged)} of {len(q.values)}", warn=bool(flagged)))
    w.say("Single-point rule only. "
          "Use an independent stable baseline for individual readings. Control limits are not specifications.")
    return w


def _budget(q: UncertaintyBudget) -> Working:
    if len(q.standard_uncertainties) != len(q.sensitivities):
        raise ValueError("Provide one sensitivity coefficient per uncertainty.")
    pairs = list(zip(q.standard_uncertainties, q.sensitivities))
    contributions = [u * c for u, c in pairs]
    combined = hypot(*contributions)
    if not combined:
        raise ValueError("At least one sensitivity must be nonzero.")
    k = q.coverage_factor
    expanded = k * combined
    w = Working("Uncertainty budget", "\n\n")
    w.say("First-order propagation of independent standard uncertainties. "
          "Each cᵢ × uᵢ is in output units.")
    w.group = "Contributions cᵢ × uᵢ"
    rows = {f"s{i}": Step(title=f"#{i}", put=f"{c:.6g} × {u:.6g}", value=v, fmt="{:.6g}",
                          note=f"{100 * (v / combined)**2:.5g}% of variance")
            for i, ((u, c), v) in enumerate(zip(pairs, contributions), 1)}
    w.add("\n".join(f"- {{{key}.title}}: {{{key}.put}} = {{{key}.shown}} ({{{key}.note}})" for key in rows), **rows)
    w.group = "Combined"
    w.add("{c.formula} gives {c.symbol} = {c.shown}. {e.symbol} = {e.formula} = {e.shown} ({e.note}).",
          c=Step("u_c", "√Σ(cᵢ × uᵢ)²", value=combined, fmt="{:.6g}"), e=Step("U", "k × u_c", value=expanded, fmt="{:.6g}", note=f"k = {k:.6g}"))
    w.add("{r.title}: **{r.shown}**.", results=("r",),
          r=Step(title="Result with expanded uncertainty", value=f"{q.estimate:.6g} ± {expanded:.6g}"))
    w.also("The coverage factor alone does not establish a confidence level.")
    return w


def evaluate(request: QualityRequest) -> Working:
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
