"""Benannte Punkte im SVG (W23): der Datenblock `chempane-points` je Diagrammtyp.

Geprüft wird am gekürzten SVG, wie es ins Panel geht: Der Ort jedes Punkts wird gegen den
gezeichneten Marker bzw. gegen die gezeichnete Kurve gemessen, nicht gegen die eigene Rechnung.
"""

import html
import json
import math
import re

import pytest

from chempane import (
    calibration,
    calibration_plot,
    energy_profile,
    ph_plots,
    pk_plots,
    plot_readout,
    spectrum,
)
from chempane.plot_svg import compact_plot_svg

NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:e-?\d+)?")


def points_of(svg):
    found = re.findall(r'<desc id="chempane-points">(.*?)</desc>', svg, re.S)
    assert len(found) <= 1
    return json.loads(html.unescape(found[0])) if found else None


def by_id(svg):
    return {p["id"]: p for p in points_of(svg)["points"]}


def group(svg, gid):
    """Inhalt der Gruppe mit dieser Kennung, bis zu ihrem schließenden Tag."""
    start = svg.index(f'<g id="{gid}">')
    depth = 0
    for m in re.finditer(r"<g\b[^>]*>|</g>", svg[start:]):
        depth += 1 if m[0].startswith("<g") else -1
        if depth == 0:
            return svg[start:start + m.end()]
    raise AssertionError(gid)


def markers(svg, color):
    """Mitte jedes gezeichneten Markers in dieser Farbe (ohne Achsenstriche)."""
    return [(float(x), float(y)) for x, y in
            re.findall(rf'<use [^>]*?x="([^"]+)" y="([^"]+)" style="fill: {color.lower()}', svg)]


def curves(svg):
    """Jeder lange Linienzug der Zeichnung als Punktliste."""
    out = []
    for d in re.findall(r'<path d="(M [^"]+)" clip-path', svg):
        v = list(map(float, NUMBER.findall(d)))
        if len(v) > 60:
            out.append(list(zip(v[::2], v[1::2])))
    return out


def to_line(point, line):
    """Abstand des Punkts vom Linienzug in SVG-Einheiten."""
    px, py = point
    best = math.inf
    for (x0, y0), (x1, y1) in zip(line, line[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = max(0, min(1, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy or 1)))
        best = min(best, math.hypot(px - x0 - t * dx, py - y0 - t * dy))
    return best


def near(at, places):
    return min(math.dist(at, p) for p in places)


def titration(**kw):
    args = dict(pka_values=[3.13, 4.76, 6.4], c_acid=0.1, v_acid_ml=25, c_titrant=0.1, title="Citric acid") | kw
    return compact_plot_svg(ph_plots.render_titration_svg(**args))


def spec(kind, peaks, **kw):
    return compact_plot_svg(spectrum.render_spectrum_svg(kind, peaks, **kw))


def calib(x=(1, 2, 5, 10, 20), y=(0.052, 0.101, 0.255, 0.498, 1.004), unknowns=(), x_label="Concentration [mg/L]", **kw):
    reg = calibration.linear_regression(list(x), list(y))
    us = [calibration.interpolate(s, reg, unit="mg/L") for s in unknowns]
    return compact_plot_svg(calibration_plot.render_svg(regression=reg, unknowns=us, x_label=x_label, **kw))


def energy(energies=(0, 85, 30, 60, -40), **kw):
    kw = {"labels": energy_profile.default_labels(len(energies))} | kw
    return compact_plot_svg(energy_profile.render_svg(energies=list(energies), **kw))


# --- Titration und Speziesverteilung ---------------------------------------------------------------


def test_titration_points_carry_what_the_picture_and_the_notes_say():
    data = points_of(titration())
    assert (data["v"], data["plot"]) == (1, "titration")
    assert (data["x"], data["y"]) == ({"name": "Titrant volume", "unit": "mL"}, {"name": "pH", "unit": ""})
    assert [(p["id"], p["kind"], p["label"], p["text"], p["x"], p["y"]) for p in data["points"]] == [
        ("buffer1", "buffer", "Buffer point 1", "12.5 mL · pH = pKa1 = 3.13", 12.5, 3.13),
        ("ep1", "equivalence", "EP 1", "25 mL · pH 3.95 · no visible jump in water", 25, 3.95),
        ("buffer2", "buffer", "Buffer point 2", "37.5 mL · pH = pKa2 = 4.76", 37.5, 4.76),
        ("ep2", "equivalence", "EP 2", "50 mL · pH 5.58 · no visible jump in water", 50, 5.58),
        ("buffer3", "buffer", "Buffer point 3", "62.5 mL · pH = pKa3 = 6.4", 62.5, 6.4),
        ("ep3", "equivalence", "EP 3", "75 mL · pH 9.40", 75, 9.4),
    ]
    one = by_id(titration(pka_values=[4.76]))
    assert (one["ep1"]["label"], one["ep1"]["text"], one["buffer1"]["label"]) == ("EP", "25 mL · pH 8.73", "Buffer point")


@pytest.mark.parametrize("pkas", [[4.76], [3.13, 4.76, 6.4], [0.9, 1.6, 2.0, 2.7, 6.2, 10.3], [2.15, 7.2, 12.35]])
def test_titration_points_sit_on_marker_and_curve(pkas):
    svg = titration(pka_values=pkas)
    (curve,) = curves(svg)
    drawn = markers(svg, "#0072b2")
    points = points_of(svg)["points"]
    assert len(points) == 2 * len(pkas)
    for p in points:
        assert to_line(p["at"], curve) < 1, p["id"]
        if p["kind"] == "buffer":
            assert near(p["at"], drawn) < 0.02


def test_buffer_point_away_from_the_pka_names_both_like_the_picture():
    svg = titration(pka_values=[2.15, 7.2, 12.35])
    third = by_id(svg)["buffer3"]
    shown = re.search(r">(pH [\d.]+ \(pKa3 = 12\.35\))<", svg)[1]
    assert third["text"] == f"62.5 mL · {shown}"
    assert third["y"] == float(shown.split()[1])


@pytest.mark.parametrize("pka", [-3.0, 0.0, 14.0, 15.7])
def test_pka_without_a_marker_is_no_point(pka):
    svg = titration(pka_values=[pka])
    assert markers(svg, "#0072b2") == []
    assert [p["id"] for p in points_of(svg)["points"]] in (["ep1"], [])


@pytest.mark.parametrize("pkas, alpha", [([4.76], "0.50"), ([4.0, 4.1], None), ([0.9, 1.6, 2.0, 2.7, 6.2, 10.3], None)])
def test_species_points_sit_where_the_two_curves_cross(pkas, alpha):
    svg = compact_plot_svg(ph_plots.render_species_svg(pkas))
    lines = curves(svg)
    points = points_of(svg)["points"]
    assert [p["x"] for p in points] == pkas
    for k, p in enumerate(points):
        assert to_line(p["at"], lines[k]) < 1 and to_line(p["at"], lines[k + 1]) < 1
    if alpha:
        assert points[0]["text"] == f"pH 4.76 · α {alpha}"
    else:
        assert min(p["y"] for p in points) < 0.45, "nahe pKa: nicht bei α = 0,5"


# --- Spektren ----------------------------------------------------------------------------------------

PEAKS = {
    "ir": ([2980, 1740, 1240], "cm⁻¹"), "nir": ([5200, 6900, 8300], "cm⁻¹"), "raman": ([620, 1000, 1600], "cm⁻¹"),
    "uv_vis": ([260, 275, 340], "nm"), "fluorescence": ([420, 450, 520], "nm"), "ord": ([260, 300, 330], "nm"),
    "cd": ([193, 208, 222], "nm"), "nmr_1h": ([7.26, 7.24, 2.3], "ppm"), "nmr_13c": ([170.5, 60.1, 14], "ppm"),
    "ms": ([43, 61, 88], ""),
}


@pytest.mark.parametrize("kind", spectrum.SPECTRUM_TYPES)
def test_every_peak_is_a_point_on_the_drawn_curve(kind):
    positions, unit = PEAKS[kind]
    sign = -1 if kind in ("cd", "ord") else 1
    peaks = [{"position": p, "intensity": (1, 0.8 * sign, 0.5)[i], "label": ("A", "", "C")[i]} for i, p in enumerate(positions)]
    svg = spec(kind, peaks)
    data = points_of(svg)
    assert data["plot"] == f"spectrum_{kind}"
    assert [p["x"] for p in data["points"]] == positions
    assert all("y" not in p for p in data["points"]), "Intensitäten sind schematisch"
    for p, position in zip(data["points"], positions):
        assert p["text"] == (f"{position:g} {unit}" if unit else f"m/z {position}")
        if kind == "ms":
            tops = [tuple(map(float, m)) for m in re.findall(r"M \S+ \S+ L (\S+) (\S+) ", group(svg, "LineCollection_1"))]
            assert near(p["at"], tops) < 0.02
        else:
            assert to_line(p["at"], max(curves(svg), key=len)) < 1
    assert [p["label"] for p in data["points"]] == ["A", data["points"][1]["text"], "C"], "ohne Beschriftung steht die Position"


def test_twenty_crowded_bands_and_a_peak_at_the_edge():
    crowd = [{"position": 1500 + 12 * i, "intensity": 1.0} for i in range(20)]
    svg = spec("raman", crowd)
    line = max(curves(svg), key=len)
    points = points_of(svg)["points"]
    assert len(points) == 20 and all(to_line(p["at"], line) < 1 for p in points)
    edge = spec("ir", [{"position": 4000, "label": "left"}, {"position": 400, "label": "right"}])
    assert [p["label"] for p in points_of(edge)["points"]] == ["left", "right"]
    negative = by_id(spec("nmr_1h", [{"position": -0.05, "label": "TMS"}]))["peak1"]
    assert (negative["text"], negative["x"]) == ("−0.05 ppm", -0.05)


# --- Pharmakologie -------------------------------------------------------------------------------------


def test_cmax_only_for_the_oral_single_dose():
    svg = compact_plot_svg(pk_plots.render_pk_svg(dose=500, vd=40, ke=0.15, ka=1.2))
    (p,) = points_of(svg)["points"]
    assert f">Cmax {p['text'].split(' at ')[0]}<" in svg and f">at {p['text'].split(' at ')[1]}<" in svg
    assert near(p["at"], markers(svg, "#0072b2")) < 0.02
    assert "delta" not in points_of(svg)
    for kw in ({"ka": 1.2, "tau": 8}, {"tau": 8}, {}):
        assert points_of(pk_plots.render_pk_svg(dose=500, vd=40, ke=0.15, **kw)) is None


@pytest.mark.parametrize("emax", [100, 62.5])
def test_ec50_and_the_shifted_one_with_the_ratio_of_the_legend(emax):
    svg = compact_plot_svg(pk_plots.render_dose_response_svg(ec50=12.345, unit="nM", emax=emax, antagonist=100, kb=9.7))
    data = points_of(svg)
    ec, shifted = data["points"]
    assert (ec["text"], shifted["text"]) == ("12.345 nM", "140 nM")
    r = re.search(r"\(r = ([\d.]+)\)", svg)[1]
    assert data["delta"] == [{"symbol": "Dose ratio r", "text": r}]
    for p, line in zip((ec, shifted), curves(svg)):
        assert to_line(p["at"], line) < 1
        guide = [float(x) for x in re.findall(r'<path d="M ([\d.]+) [\d.]+ L \1 ', svg)]
        assert min(abs(p["at"][0] - x) for x in guide) < 0.02, "auf der senkrechten Hilfslinie, logarithmische Achse"
    alone = points_of(pk_plots.render_dose_response_svg(ec50=10))
    assert [p["id"] for p in alone["points"]] == ["ec50"] and "delta" not in alone


# --- Kalibriergerade ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("diagnostics", [False, True])
@pytest.mark.parametrize("falling", [False, True])
def test_standards_and_samples_sit_on_their_markers(diagnostics, falling):
    y = (0.052, 0.101, 0.255, 0.498, 1.004)
    y = y[::-1] if falling else y
    svg = calib(y=y, unknowns=[0.35, 1.2], diagnostics=diagnostics)
    points = by_id(svg)
    assert len(points) == 7
    for p in points.values():
        color = "#0072b2" if p["kind"] == "standard" else "#d55e00"
        assert near(p["at"], markers(svg, color)) < 0.02, p["id"]
        assert p["group"] == ("Standards" if p["kind"] == "standard" else "Samples")
    if diagnostics:  # zwei Achsen: Die Punkte gehören zur oberen
        lower = float(re.search(r'<g id="axes_2">.*?<path d="M \S+ \S+ L \S+ \S+ L \S+ (\S+) ', svg)[1])
        assert all(p["at"][1] < lower for p in points.values())
    assert re.fullmatch(r"1 mg/L · signal [\d.]+ · residual −?[\d.e−]+", points["std1"]["text"])
    assert points["sample2"]["text"].endswith(" · extrapolated")


def test_sample_reads_like_the_picture_also_when_grouped():
    svg = calib(unknowns=[0.35])
    p = by_id(svg)["sample1"]
    shown = re.search(r'fill: #d55e00" x=[^>]*>([\d.]+)</text>', svg)[1]
    assert p["text"] == f"{shown} mg/L · signal 0.35" and p["x"] == float(shown)
    many = calib(unknowns=[0.1 * i for i in range(1, 9)], diagnostics=True)
    assert sum(p["kind"] == "sample" for p in points_of(many)["points"]) == 8, "im Bild ohne Zahl, im Block mit"


def test_exact_line_has_zero_residuals():
    svg = calib(x=(1, 2, 3), y=(0.1, 0.2, 0.3))
    assert all(p["text"].endswith("residual 0") for p in points_of(svg)["points"])


def test_standard_addition_with_its_negative_intercept():
    reg = calibration.linear_regression([0, 1, 2, 3], [0.2, 0.31, 0.4, 0.5])
    reg["addition_intercept"] = -reg["intercept"] / reg["slope"]
    svg = compact_plot_svg(calibration_plot.render_svg(regression=reg, x_label="Added concentration (mg/L)"))
    points = by_id(svg)
    cut = points["x-intercept"]
    assert cut["x"] < 0 and cut["text"] == f"−{abs(cut['x']):g} mg/L"
    assert f">x-intercept {cut['text'].split()[0]}<" in svg
    assert near(cut["at"], markers(svg, "#d55e00")) < 0.02
    assert points["std1"]["label"] == "Addition 1"
    assert points_of(svg)["x"] == {"name": "Added concentration", "unit": "mg/L"}


# --- Energieprofil -----------------------------------------------------------------------------------------------


def test_energy_points_with_the_numbers_of_the_user():
    svg = energy()
    data = points_of(svg)
    assert [(p["kind"], p["label"], p["text"], p["y"]) for p in data["points"]] == [
        ("reactants", "Reactants", "0 kJ/mol", 0), ("ts", "TS1", "85 kJ/mol", 85), ("intermediate", "I1", "30 kJ/mol", 30),
        ("ts", "TS2", "60 kJ/mol", 60), ("products", "Products", "−40 kJ/mol", -40),
    ]
    assert data["delta"] == [{"of": "y", "symbol": "ΔE", "sig": 4}]
    (line,) = curves(svg)
    for p in data["points"]:
        assert "x" not in p and to_line(p["at"], line) < 1
        if p["kind"] != "ts":
            assert near(p["at"], markers(svg, "#1a1a1a")) < 0.02


def test_catalyzed_path_is_its_own_group_without_doubled_end_points():
    svg = energy((0, 90, -30), catalyzed=[0, 55, 15, 45, -30], quantity="G")
    data = points_of(svg)
    assert [(p["label"], p["group"]) for p in data["points"]] == [
        ("Reactants", "uncatalyzed"), ("TS", "uncatalyzed"), ("Products", "uncatalyzed"),
        ("Cat. TS1", "catalyzed"), ("Cat. I1", "catalyzed"), ("Cat. TS2", "catalyzed")]
    main, cat = curves(svg)
    assert all(to_line(p["at"], cat if p["group"] == "catalyzed" else main) < 1 for p in data["points"])
    assert data["delta"][0]["symbol"] == "ΔG"


@pytest.mark.parametrize("template", energy_profile.TEMPLATES)
def test_templates_never_show_their_inner_numbers(template):
    svg = compact_plot_svg(energy_profile.render_svg(**energy_profile.template_kwargs(template)))
    data = points_of(svg)
    assert data["schematic"] is True and "delta" not in data
    assert data["y"]["unit"] == ""
    assert all(set(p) <= {"id", "kind", "label", "text", "at", "group"} and p["text"] == "schematic" for p in data["points"])


def test_reaction_without_an_energy_difference():
    assert [p["y"] for p in points_of(energy((0, 50, 0)))["points"]] == [0, 50, 0]


# --- Vertrag -------------------------------------------------------------------------------------------------------

NASTY = '</desc><script>alert(1)</script> & " $x$ ]]> Übung'


def nasty(kind):
    if kind == "spectrum":
        return spectrum.render_spectrum_svg("ir", [{"position": 1740, "label": NASTY}], title=NASTY)
    if kind == "energy":
        return energy_profile.render_svg(energies=[0, 50, -10], labels=[NASTY, "TS", "P"], unit=NASTY)
    if kind == "dose":
        return pk_plots.render_dose_response_svg(ec50=10, unit=NASTY)
    reg = calibration.linear_regression([1, 2, 3], [0.1, 0.21, 0.3])
    return calibration_plot.render_svg(regression=reg, x_label=f"{NASTY} [mg/L]", y_label=NASTY)


def nasty_place(kind, data):
    first = data["points"][0]
    return {"spectrum": first["label"], "energy": first["label"], "dose": first["text"], "calibration": data["y"]["name"]}[kind]


@pytest.mark.parametrize("kind", ["spectrum", "energy", "dose", "calibration"])
def test_foreign_text_stays_text(kind):
    for svg in (nasty(kind), compact_plot_svg(nasty(kind))):
        assert "<script" not in svg
        assert NASTY in nasty_place(kind, points_of(svg)), "Klartext, ohne Maskierung für Mathtext"


def test_unparsable_mathtext_is_not_escaped_in_the_block():
    svg = spectrum.render_spectrum_svg("ir", [{"position": 1740, "label": "A $#$ B"}])
    assert by_id(svg)["peak1"]["label"] == "A $#$ B"


def test_block_survives_compaction_and_doses_and_leaves_the_readout_alone():
    full = pk_plots.render_pk_svg(dose=500, vd=40, ke=0.15, ka=1.2)
    find = re.compile(r'<desc id="chempane-points">.*?</desc>', re.S)
    readout = re.compile(r'<desc id="chempane-readout">(.*?)</desc>', re.S)
    block = find.search(full)[0]
    assert find.search(compact_plot_svg(full))[0] == block
    assert find.search(plot_readout.with_doses(full, [(0.0, 1.0, 1.0)]))[0] == block
    fig = pk_plots.build_pk_figure(dose=500, vd=40, ke=0.15, ka=1.2)
    assert json.loads(html.unescape(readout.search(full)[1])) == json.loads(json.dumps(plot_readout.readout(fig)))
    assert full.index("chempane-readout") < full.index("chempane-points")


def test_diagram_without_named_points_stays_as_it_was():
    from matplotlib.figure import Figure

    fig = Figure()
    fig.add_subplot().plot([1, 2], [1, 2])
    assert plot_readout.embed("<svg></svg>", fig) == "<svg></svg>"


# --- Größe auf der Leitung ------------------------------------------------------------------------------------------

LONG = 40


def _assay(internal):
    x = [float(i) for i in range(1, 21)]
    samples = [dict(readings=[1234.567 * (1.3 + 0.9 * i)], dilution_factors=[10, 5, 2], stock_ml=100, sample_mg=123.4,
                    tablets=10, reference=3.3, **({"is_concentration": 2.5, "is_readings": [1000.0]} if internal else {}))
               for i in range(20)]
    assay = {"unit": "mg/L", "samples": samples}
    if internal:
        assay["internal_standard"] = {"concentrations": [2.5] * 20, "signals": [1000.0 + i for i in range(20)]}
    return dict(concentrations=x, signals=[1234.567 * c + 17.13 * (i % 3) for i, c in enumerate(x)], assay=assay, diagnostics=True)


def _largest(char):
    text, title = char * LONG, char * 120
    return {
        "generate_spectrum": [
            dict(spectrum_type=kind, title=title, peaks=[{"position": start + step * i, "intensity": 90 - 3 * i, "label": text} for i in range(20)])
            for kind, start, step in (("ir", 670, 170), ("ir", 1500, 30), ("nmr_1h", 0.5, 0.55), ("ms", 20, 11), ("cd", 210, 15))],
        "generate_calibration_curve": [_assay(internal) | dict(substance=title, y_label=text) for internal in (False, True)],
        "generate_energy_profile": [dict(energies=[0, 80, 20, 90, 10, 70, -5, 60, -40], labels=[text] * 9, unit=text, title=title,
                                         catalyzed_energies=[0, 50, 10, 45, 5, 40, 0, 30, -40])],
        "generate_species_distribution": [dict(substance=title, pka_values=[0.9, 1.6, 2.0, 2.7, 6.2, 10.3], labels=[text] * 7)],
        "generate_dose_response": [dict(ec50=10, unit=text, antagonist_concentration=100, antagonist_kb=10, drug=title)],
    }


@pytest.mark.parametrize("char", ["W", "ü", "漢", "&", '"', "<"])
def test_the_block_never_makes_the_hosted_server_refuse_a_drawing(char):
    """Diese Eingaben zeichnete der Server auch vor W23; mit dem Block dürfen sie nicht zu groß werden."""
    import asyncio

    from chempane.remote import MAX_RESULT_CHARS, create_remote_server, result_size

    server = create_remote_server(("all",))
    for tool, cases in _largest(char).items():
        for args in cases:
            result = asyncio.run(server.call_tool(tool, args))
            assert not result.is_error, (tool, result.content[0].text[:120])
            assert result_size(result) < MAX_RESULT_CHARS
            if char == "W":
                assert points_of(result.structured_content["svg"]), "mit gewöhnlichem Text ist der Block immer da"


def test_block_gives_way_when_the_notes_fill_the_result():
    """Die Grenze gilt dem ganzen Ergebnis: Lange Notizen zählen mit, nicht nur das SVG (Fremdprüfung 29.12.2026)."""
    import asyncio

    from chempane.remote import MAX_RESULT_CHARS, create_remote_server, result_size

    args = _assay(True) | {"substance": "漢" * 120}
    args["assay"]["unit"] = "µg/mL"
    for sample in args["assay"]["samples"]:
        sample["dilution_factors"] = [10.1234] * 10
    result = asyncio.run(create_remote_server(("all",)).call_tool("generate_calibration_curve", args))
    assert not result.is_error, result.content[0].text[:120]
    assert result_size(result) < MAX_RESULT_CHARS
    assert points_of(result.structured_content["svg"]) is None
    assert json.loads(result.content[0].text) == result.structured_content


def test_internal_standard_names_ratios_not_concentrations():
    from chempane.server import _calibration_figure

    a = _assay(True)
    payload, _ = _calibration_figure(a["concentrations"], a["signals"], None, "", "Concentration", "Signal", False, assay=a["assay"])
    data = points_of(payload.svg)
    assert [d["symbol"] for d in data["delta"]] == ["Δ concentration ratio", "Δ signal ratio"]
    assert data["x"] == {"name": "Concentration ratio (analyte / IS)", "unit": ""}
    for p in data["points"]:
        assert p["text"].startswith("ratio ") and "· signal ratio " in p["text"], p["text"]
        assert "mg/L" not in p["text"]


def test_station_without_a_label_gets_the_default_name_in_the_block_only():
    svg = energy((0, 50, -20), labels=["Reactants", " ", "Products"])
    assert [p["label"] for p in points_of(svg)["points"]] == ["Reactants", "TS", "Products"]
    assert svg.count("TS") == 1


def test_ratio_wording_follows_the_calculation_not_the_axis_text():
    label = "Concentration ratio (%)"
    plain = points_of(calib(x_label=label))["points"]
    assert all("ratio" not in p["text"] for p in plain)
    assert points_of(calib(x_label=label, ratio=True))["points"][0]["text"].startswith("ratio 1 · signal ratio 0.052")
