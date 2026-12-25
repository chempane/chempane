"""generate_pk_curve + generate_dose_response: PlotPayload (type='plot'), Panel unverändert."""

from pathlib import Path

import pytest

from chempane import pk, pk_plots
from chempane.server import generate_dose_response, generate_pk_curve


def test_pk_curve_schreibt_dateien_und_payload(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_pk_curve(dose_mg=500, vd_l=70, ke_per_h=0.15, ka_per_h=1.2, bioavailability=0.8, drug="Ibuprofen")
    assert p.type == "plot"
    assert p.name == "Ibuprofen"
    assert "<svg" in p.svg
    assert Path(p.files["png"]).exists() and Path(p.files["svg"]).exists()
    assert any("Cmax" in n for n in p.notes)


def test_pk_curve_mehrfachgabe_nennt_steady_state_in_den_notizen(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_pk_curve(dose_mg=500, vd_l=70, half_life_h=4.62, tau_h=8)
    joined = " ".join(p.notes)
    assert "Css,av" in joined and "R = 1.43" in joined


def test_pk_curve_widerspruch_wird_benannt(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    with pytest.raises(ValueError, match="contradict"):
        generate_pk_curve(dose_mg=500, vd_l=70, ke_per_h=0.15, clearance_l_per_h=20)


def test_pk_figure_hoechster_punkt_stimmt_mit_cmax_der_formel():
    """Bild und Zahl: die gezeichnete Kurve erreicht genau Cmax aus pk.cmax."""
    fig = pk_plots.build_pk_figure(500, 70, 0.15, f=0.8, ka=1.2)
    line = fig.axes[0].lines[0]
    assert max(line.get_ydata()) == pytest.approx(pk.cmax(500, 0.8, 70, 0.15, 1.2), rel=2e-3)


def test_pk_figure_legende_ausserhalb_der_achse():
    # Die Legende steht als Zeile über der Achse (plot_style.legend_row), nicht mehr rechts
    # daneben: außerhalb der Kurven bleibt sie, und die Achse behält die Breite.
    fig = pk_plots.build_pk_figure(500, 70, 0.15, ka=1.2, tau=8, mec=2, mtc=6)
    fig.canvas.draw()
    ax = fig.axes[0]
    legende, achse = ax.get_legend().get_window_extent(), ax.get_window_extent()
    assert legende.y0 >= achse.y1 - 1
    assert achse.width >= 0.85 * fig.get_window_extent().width


def test_pk_grenzen_stehen_an_ihren_linien():
    """MEC, MTC und Css,av tragen ihren Namen an der Linie statt in der Legende."""
    fig = pk_plots.build_pk_figure(500, 70, 0.15, ka=1.2, tau=8, mec=2, mtc=6)
    ax = fig.axes[0]
    texte = [t.get_text() for t in ax.texts]
    assert "MEC 2 mg/L" in texte and "MTC 6 mg/L" in texte
    assert any(t.startswith("Css,av = ") for t in texte)
    legende = [t.get_text() for t in ax.get_legend().get_texts()]
    assert legende == ["single dose", "oral, every 8 h"]


def test_dose_response_schreibt_dateien_und_payload(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_dose_response(ec50=10, unit="nM", antagonist_concentration=20, antagonist_kb=10, drug="Agonist A")
    assert p.type == "plot"
    assert "<svg" in p.svg
    assert Path(p.files["png"]).exists()
    joined = " ".join(p.notes)
    assert "EC50 = 10 nM" in joined and "r = 3" in joined and "30 nM" in joined


def test_dose_response_antagonist_braucht_beide_angaben(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    with pytest.raises(ValueError, match="antagonist_kb"):
        generate_dose_response(ec50=10, antagonist_concentration=20)


def test_dose_response_nur_hilfslinien_gestrichelt_oder_gepunktet():
    fig = pk_plots.build_dose_response_figure(ec50=10, antagonist=20, kb=10)
    ax = fig.axes[0]
    curves, labels = ax.get_legend_handles_labels()
    assert labels == ["agonist, EC50 = 10 nM", "+ competitive antagonist 20 nM (r = 3)"]
    assert [line.get_linestyle() for line in curves] == ["-", "-"]
    guides = [line for line in ax.lines if line not in curves]
    assert len(guides) == 3
    vertical = [line for line in guides if len(set(line.get_xdata())) == 1]
    horizontal = [line for line in guides if len(set(line.get_ydata())) == 1]
    assert sorted((line.get_xdata()[0], line.get_linestyle()) for line in vertical) == [(10, ":"), (30, ":")]
    assert [(line.get_ydata()[0], line.get_linestyle()) for line in horizontal] == [(50, "--")]


def test_dose_response_figure_kurve_geht_bei_ec50_durch_die_haelfte():
    fig = pk_plots.build_dose_response_figure(ec50=10, emax=100, hill=1.5)
    xs, ys = fig.axes[0].lines[0].get_xdata(), fig.axes[0].lines[0].get_ydata()
    i = min(range(len(xs)), key=lambda k: abs(xs[k] - 10))
    assert ys[i] == pytest.approx(50, abs=1.0)


def test_ohne_namen_ueberschreiben_sich_verschiedene_kurven_nicht(tmp_path, monkeypatch):
    """Desktop-Chat 03.10.2026: ohne `drug` hieß jede Datei pk-pharmacokinetics.png — die nächste
    Kurve überschrieb die vorige."""
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    a = generate_pk_curve(dose_mg=500, vd_l=70, ke_per_h=0.15, ka_per_h=1.2, tau_h=8)
    b = generate_pk_curve(dose_mg=250, vd_l=70, ke_per_h=0.15)
    assert a.files["png"] != b.files["png"]
    # gleiche Parameter → gleiche Datei (idempotent, keine Dateiflut beim Wiederholen)
    a2 = generate_pk_curve(dose_mg=500, vd_l=70, ke_per_h=0.15, ka_per_h=1.2, tau_h=8)
    assert a2.files["png"] == a.files["png"]


def test_dose_response_ohne_namen_ueberschreibt_nicht(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    a = generate_dose_response(ec50=10)
    b = generate_dose_response(ec50=10, antagonist_concentration=20, antagonist_kb=10)
    c = generate_dose_response(ec50=50)
    assert len({a.files["png"], b.files["png"], c.files["png"]}) == 3


def test_orale_gaben_trennen_einzeldosis_und_dauergabe(tmp_path, monkeypatch):
    from chempane.remote import remote_generate_pk_curve

    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    params = dict(dose_mg=40, vd_l=280, half_life_h=4, ka_per_h=1.5, bioavailability=0.25)
    single = [
        "t½ = 4 h · CL = 48.5 L/h · Vd = 280 L",
        "Cmax = 0.0269 mg/L at tmax = 1.63 h · AUC = 0.206 mg·h/L",
    ]
    for plot in (generate_pk_curve, remote_generate_pk_curve):
        assert plot(**params).notes == single
        notes = plot(**params, tau_h=8).notes
        assert "Single dose Cmax = 0.0269 mg/L at tmax = 1.63 h · Single dose AUC = 0.206 mg·h/L" in notes
        assert "Cmax,ss = 0.0373 mg/L at tmax,ss = 1.41 h · Cmin,ss = 0.0135 mg/L" in notes
