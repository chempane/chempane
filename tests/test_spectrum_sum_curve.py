"""Die Summenkurve ist nie abgeschnitten, und die Beschriftung steht an ihr (W23 § 0).

Vorher endete die Achse der Typen der Art „absorption“ fest bei 1,18. Nahe Banden addieren sich
darüber hinaus: UV/Vis 260 nm (1,0) und 275 nm (0,9) ergeben 1,77, das Maximum fehlte im Bild und
beide Beschriftungen standen mitten im Peak.
"""

import pytest

from chempane import spectrum

UV = [{"position": 260, "intensity": 1.0, "label": "A"}, {"position": 275, "intensity": 0.9, "label": "B"}]
NMR = [
    {"position": 7.26, "intensity": 2, "label": "Ar-H"},
    {"position": 7.24, "intensity": 2, "label": "Ar-H′"},
    {"position": 2.30, "intensity": 3, "label": "CH3"},
]
# Zwanzig gleiche Banden dicht an dicht: Summe weit über 2
CROWD = [{"position": 1500 + 12 * i, "intensity": 1.0, "label": f"b{i}"} for i in range(20)]
CROPPED = {"uv_vis": UV, "nmr_1h": NMR, "raman": CROWD}


def _figure(kind, peaks):
    return spectrum._build_figure(kind, peaks, "", (10.0, 6.5))


def _curve(ax):
    return next(line for line in ax.lines if len(line.get_xdata()) > 100)


@pytest.mark.parametrize("kind", CROPPED)
def test_curve_stays_inside_the_axes(kind):
    fig = _figure(kind, CROPPED[kind])
    ax = fig.axes[0]
    curve = _curve(ax).get_ydata()
    assert max(curve) > 1.18, "der Fall prüft nichts, wenn die Summe unter den alten Rand passt"
    assert max(curve) < ax.get_ylim()[1]


@pytest.mark.parametrize("kind", CROPPED)
def test_labels_point_at_the_drawn_curve(kind):
    fig = _figure(kind, CROPPED[kind])
    ax = fig.axes[0]
    line = _curve(ax)
    height = dict(zip(line.get_xdata(), line.get_ydata()))
    labels = [t for t in ax.texts if t.get_text()]
    assert len(labels) == len(CROPPED[kind])
    renderer = fig._get_renderer()
    points = ax.transData.transform(line.get_xydata())
    for text in labels:
        x, y = text.xy
        assert y == pytest.approx(height[x], abs=1e-9)
        # Die Schrift liegt über der Kurve, nicht im Peak
        box = spectrum._text_box(text, renderer)
        under = points[(points[:, 0] >= box.x0) & (points[:, 0] <= box.x1), 1]
        assert box.y0 > under.max()


# Bytevergleich gegen d390751: Claude outputs/W23/messen.py und bericht.md. Hier die beiden Größen, die sich ändern könnten.
@pytest.mark.parametrize("kind, peaks", [
    ("uv_vis", [{"position": 260, "label": "A"}, {"position": 340, "intensity": 0.9, "label": "B"}]),
    # Kein y-Wert an einer Beschriftung liegt 2 % neben der Einzelbande
    ("fluorescence", [{"position": 420, "label": "A"}, {"position": 520, "intensity": 0.7, "label": "B"}]),
    ("raman", [{"position": 1000, "label": "ring"}, {"position": 1600, "intensity": 0.6}]),
])
def test_what_fits_keeps_the_old_axis(kind, peaks):
    fig = _figure(kind, peaks)
    ax = fig.axes[0]
    assert max(_curve(ax).get_ydata()) <= 1.18
    assert ax.get_ylim() == (0, 1.18)
    for text, peak in zip([t for t in ax.texts if t.get_text()], [p for p in peaks if p.get("label")]):
        assert text.xy == (peak["position"], peak.get("intensity", 1.0))


# W24: Unter dem Rand, aber über den Einzelbanden. „B“ stand bei 0,75, die Kurve lag dort bei 0,89.
UNDER_THE_EDGE = {
    "uv_vis": [{"position": 260, "label": "A"}, {"position": 300, "intensity": 0.75, "label": "B"}],
    "fluorescence": [{"position": 420, "label": "A"}, {"position": 470, "intensity": 0.8, "label": "B"}],
    "raman": [{"position": 1000, "label": "A"}, {"position": 1030, "intensity": 0.5, "label": "B"}],
}


@pytest.mark.parametrize("kind", UNDER_THE_EDGE)
def test_labels_follow_the_sum_below_the_edge_too(kind):
    ax = _figure(kind, UNDER_THE_EDGE[kind]).axes[0]
    line = _curve(ax)
    height = dict(zip(line.get_xdata(), line.get_ydata()))
    assert 1.0 < max(height.values()) <= 1.18, "der Fall prüft sonst nicht den Bereich unter dem Rand"
    assert ax.get_ylim() == (0, 1.18), "die Achse bleibt"
    labels = [t for t in ax.texts if t.get_text()]
    peaks = UNDER_THE_EDGE[kind]
    assert any(height[p["position"]] - p.get("intensity", 1.0) > 0.02 for p in peaks)
    assert [t.xy for t in labels] == [(p["position"], pytest.approx(height[p["position"]], abs=1e-9)) for p in peaks]


# CD und ORD: überlappende Banden mit Vorzeichen. „192“ stand bei Δε 1,1, die Kurve lag dort bei 0,1.
HELIX = [
    {"position": 192, "intensity": 90, "label": "192"},
    {"position": 208, "intensity": -80, "label": "208"},
    {"position": 222, "intensity": -75, "label": "222"},
]


@pytest.mark.parametrize("kind", ["cd", "ord"])
def test_signed_labels_point_at_the_drawn_curve(kind):
    ax = _figure(kind, HELIX).axes[0]
    line = _curve(ax)
    height = dict(zip(line.get_xdata(), line.get_ydata()))
    labels = [t for t in ax.texts if t.get_text()]
    assert len(labels) == 3
    for text in labels:
        x, y = text.xy
        assert y == pytest.approx(height[x], abs=1e-9)


@pytest.mark.parametrize("kind", ["cd", "ord"])
def test_separate_signed_bands_keep_their_labels(kind):
    peaks = [{"position": 250, "label": "A"}, {"position": 450, "intensity": -0.6, "label": "B"}]
    ax = _figure(kind, peaks).axes[0]
    width = spectrum.SPECTRUM_TYPES[kind].default_width if kind == "ord" else 0
    assert [t.xy for t in ax.texts if t.get_text()] == [(250 + width, 1.0), (450 + width, -0.6)]
