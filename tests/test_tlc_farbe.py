"""Fleckfarbe auf der DC-Platte: benannte Laborfarben, ohne Angabe bleibt die Zeichnung wie bisher."""

import re
from typing import get_args

import pytest
from pydantic import ValidationError

from chempane.payloads import TlcSpot, TlcSpotColor
from chempane.tlc import SPOT_COLORS, SPOT_FACE, build_plate, render_tlc_svg

# Spinat-Farbstoffe auf Kieselgel, Hexan/Aceton 7:3
LEAF = [{"name": "Spinach", "spots": [
    {"rf": 0.93, "label": "carotene", "color": "orange"},
    {"rf": 0.46, "label": "chlorophyll a", "color": "blue-green"},
    {"rf": 0.17, "color": "yellow"}]}]


def _fills(svg):
    """Füllfarben der Flecken in Zeichenreihenfolge (Ellipsen tragen als einzige Kurvenbefehle und clip-path)."""
    return re.findall(r'<path d="[^"]* C [^"]*" clip-path="[^"]*" style="fill: (#[0-9a-f]{6})', svg)


def test_spots_are_drawn_in_their_color():
    svg = re.sub(r"\s*\n\s*", " ", render_tlc_svg(LEAF))
    assert _fills(svg) == [SPOT_COLORS[c][0] for c in ("orange", "blue-green", "yellow")]


@pytest.mark.parametrize("extra", [{}, {"color": ""}, {"color": None}])
def test_without_a_color_the_spot_stays_grey(extra):
    svg = re.sub(r"\s*\n\s*", " ", render_tlc_svg([{"name": "A", "spots": [{"rf": 0.5, **extra}]}]))
    assert _fills(svg) == [SPOT_FACE]


def test_model_and_renderer_know_the_same_colors():
    assert set(get_args(TlcSpotColor)) == {"", *SPOT_COLORS}
    assert TlcSpot(rf=0.5).color == ""


def test_colors_are_distinct():
    assert len({face for face, _ in SPOT_COLORS.values()}) == len(SPOT_COLORS)


@pytest.mark.parametrize("bad", ["#ff0000", "red; stroke: url(x)", "ultraviolet"])
def test_unknown_color_is_refused_with_the_choices(bad):
    with pytest.raises(ValidationError):
        TlcSpot(rf=0.5, color=bad)
    with pytest.raises(ValueError, match="blue-green"):
        build_plate([{"name": "A", "spots": [{"rf": 0.5, "color": bad}]}])


@pytest.mark.parametrize("rf", [0.90, 0.92, 0.93, 0.97])
def test_label_never_touches_the_solvent_front(rf):
    """β-Carotin bei Rf 0,93: Die Frontlinie lief durch den Namen."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from chempane.tlc import build_figure

    fig = build_figure([{"name": "Leaf", "spots": [{"rf": rf, "label": "β-carotene"}]}])
    canvas = FigureCanvasAgg(fig)
    ax = fig.axes[0]
    text = next(t for t in ax.texts if t.get_text() == "β-carotene")
    box = text.get_window_extent(canvas.get_renderer())
    front = ax.transData.transform((1, 1.0))[1]
    assert box.y1 < front or box.y0 > front


@pytest.mark.parametrize("rfs", [(0.81, 0.92), (0.80, 0.93), (0.85, 0.93), (0.70, 0.81, 0.92)])
def test_names_of_neighbours_near_the_front_do_not_cover_each_other(rfs):
    """Fremdprüfung 28.12.2026: 0,81 und 0,92 schrieben ihre Namen an dieselbe Stelle."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from chempane.tlc import build_figure

    names = [f"substance {i}" for i in range(len(rfs))]
    fig = build_figure([{"name": "A", "spots": [{"rf": r, "label": n} for r, n in zip(rfs, names, strict=True)]}])
    renderer = FigureCanvasAgg(fig).get_renderer()
    boxes = [t.get_window_extent(renderer) for t in fig.axes[0].texts if t.get_text() in names]
    assert len(boxes) == len(rfs)
    assert not [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:] if a.overlaps(b)]
