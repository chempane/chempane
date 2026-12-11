"""generate_energy_profile: Energie gegen Reaktionskoordinate.

Unabhängige Prüfung gegen Handwerte (nicht gegen eine zweite Rechnung im selben
Modul) und gegen die gezeichneten Linien der Figur — das Bild ist der Befund,
nicht eine parallele Hilfsfunktion.
"""

from pathlib import Path

import pytest

from chempane import energy_profile as ep
from chempane.server import generate_energy_profile

# --- Handwerte ------------------------------------------------------------------


def test_einstufig_exotherm_ea_und_delta_aus_handwerten():
    a = ep.analyze([0, 85, -40])
    assert a.barriers == [85]
    assert a.delta == -40
    assert a.rate_determining == [1]


def test_zweistufig_barrieren_und_geschwindigkeitsbestimmender_schritt():
    a = ep.analyze([0, 60, 20, 45, -30])
    assert a.barriers == [60, 25]
    assert a.delta == -30
    assert a.rate_determining == [1]


# Gold Book R05139 (rate-controlling step): A + B ⇌ C (1), C + D → Produkte (2).
# k2[D] ≫ k−1: Schritt 1 bestimmt; k2[D] ≪ k−1 (Vorgleichgewicht): Schritt 2.
# Im Diagramm: von C aus ist der Rückweg über ÜZ1 leichter als der Weg über ÜZ2.


def test_gold_book_fall_schneller_zweiter_schritt():
    # von C (40) aus: zurück 10, vorwärts 5 → k2[D] ≫ k−1 → Schritt 1
    assert ep.analyze([0, 50, 40, 45, -10]).rate_determining == [1]


def test_gold_book_fall_vorgleichgewicht_zweiter_schritt_bestimmt():
    # von C (40) aus: zurück 10, vorwärts 30 → k2[D] ≪ k−1 → Schritt 2,
    # obwohl die Barriere von Schritt 1 (50) größer ist als die von Schritt 2 (30).
    a = ep.analyze([0, 50, 40, 70, -10])
    assert a.barriers == [50, 30]
    assert a.rate_determining == [2]


def test_tiefe_zwischenstufe_zaehlt_vom_tiefsten_vorherigen_zustand():
    # Energetic span (Acc. Chem. Res. 2011, 44, 101): ÜZ2 liegt 70 über der Zwischenstufe −50,
    # ÜZ1 nur 30 über den Edukten — Schritt 2 bestimmt, obwohl ÜZ1 höher liegt.
    a = ep.analyze([0, 30, -50, 20, -80])
    assert a.rate_determining == [2]
    assert a.span == 70


# --- Prüfungen der Eingabe ------------------------------------------------------


@pytest.mark.parametrize("energies, fragment", [
    ([0, 85], "odd number"),
    ([0, 85, 40, -10], "odd number"),
    ([0, -5, -40], "point 2"),
    ([0, 60, 70, 45, -30], "point 2"),
    ([0, 60, 20, 10, -30], "point 3"),
    ([0, 60, 20, 45, 50], "point 4"),
    ([0, float("nan"), -40], "finite"),
])
def test_folge_muss_abwechseln_und_sagt_was_nicht_passt(energies, fragment):
    with pytest.raises(ValueError, match=fragment):
        ep.check_profile(energies)


def test_katalysierter_weg_muss_dieselben_enden_haben(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    with pytest.raises(ValueError, match="same reactants and products"):
        generate_energy_profile(energies=[0, 85, -40], catalyzed_energies=[0, 50, -30])


def test_genau_ein_weg_zur_kurve(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    with pytest.raises(ValueError, match="energies or a template"):
        generate_energy_profile()
    with pytest.raises(ValueError, match="not both"):
        generate_energy_profile(energies=[0, 85, -40], template="exothermic")


def test_etiketten_passen_zur_punktzahl(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    with pytest.raises(ValueError, match="3 labels"):
        generate_energy_profile(energies=[0, 85, -40], labels=["A", "B"])


# --- Die gezeichnete Kurve --------------------------------------------------------


def _line(fig, gid):
    return next(line for line in fig.axes[0].lines if line.get_gid() == gid)


@pytest.mark.parametrize("energies", [[0, 85, -40], [0, 60, 20, 45, -30], [0, 30, -50, 20, -80]])
def test_kurve_hat_ihre_extrema_genau_an_den_gegebenen_punkten(energies):
    fig = ep.build_figure(energies, ep.default_labels(len(energies)))
    line = _line(fig, "profile")
    xs, ys = list(line.get_xdata()), list(line.get_ydata())
    # Die Linie läuft durch jeden stationären Punkt …
    for i, e in enumerate(energies):
        assert any(abs(x - i) < 1e-12 and abs(y - e) < 1e-12 for x, y in zip(xs, ys)), (i, e)
    # … und zwischen zwei Punkten streng monoton, ohne Überschwingen.
    for i in range(len(energies) - 1):
        lo, hi = sorted((energies[i], energies[i + 1]))
        seg = [y for x, y in zip(xs, ys) if i <= x <= i + 1]
        assert min(seg) >= lo - 1e-12 and max(seg) <= hi + 1e-12, i
        steigend = energies[i + 1] > energies[i]
        diffs = [b - a for a, b in zip(seg, seg[1:])]
        assert all(d >= 0 for d in diffs) if steigend else all(d <= 0 for d in diffs), i
    # Innere Extrema der Linie liegen nur auf den gegebenen Punkten.
    for k in range(1, len(ys) - 1):
        if (ys[k] - ys[k - 1]) * (ys[k + 1] - ys[k]) < 0:
            assert any(abs(xs[k] - i) < 1e-12 for i in range(len(energies))), xs[k]


def test_tangente_an_jedem_punkt_waagrecht():
    fig = ep.build_figure([0, 85, -40], ep.default_labels(3))
    line = _line(fig, "profile")
    xs, ys = list(line.get_xdata()), list(line.get_ydata())
    for i, e in enumerate([0, 85, -40]):
        k = min(range(len(xs)), key=lambda j: abs(xs[j] - i))
        for j in (k - 1, k + 1):
            if 0 <= j < len(xs) and xs[j] != xs[k]:
                slope = (ys[j] - ys[k]) / (xs[j] - xs[k])
                # Steigung am Nachbarpunkt (Abstand 1/60) klein gegen die Stufenhöhe
                assert abs(slope) < 0.1 * 125, (i, slope)


def test_katalysierte_kurve_liegt_an_den_enden_deckungsgleich():
    fig = ep.build_figure(
        [0, 85, -40], ep.default_labels(3), catalyzed=[0, 50, 10, 45, -40]
    )
    main, cat = _line(fig, "profile"), _line(fig, "profile-catalyzed")
    mx, my = list(main.get_xdata()), list(main.get_ydata())
    cx, cy = list(cat.get_xdata()), list(cat.get_ydata())
    assert (cx[0], cy[0]) == (mx[0], my[0])
    assert (cx[-1], cy[-1]) == (mx[-1], my[-1])
    assert max(cy) == 50 < max(my) == 85


def _arrows(fig):
    return {a.get_gid(): a for a in fig.axes[0].texts if a.get_gid()}


def test_pfeile_zeigen_auf_die_richtigen_niveaus():
    fig = ep.build_figure([0, 60, 20, 45, -30], ep.default_labels(5))
    arrows = _arrows(fig)
    # Eₐ je Schritt: vom vorhergehenden Minimum bis zum Übergangszustand
    for gid, (lo, hi, x) in {"barrier-1": (0, 60, 1), "barrier-2": (20, 45, 3)}.items():
        a = arrows[gid]
        (x1, y1), (x2, y2) = a.xy, a.xyann
        assert {y1, y2} == {lo, hi}, gid
        assert x1 == x2 == x, gid
    d = arrows["delta"]
    assert {d.xy[1], d.xyann[1]} == {0, -30}


# --- Ohne Zahlen: Lehrbuch-Vorlagen ---------------------------------------------------


@pytest.mark.parametrize("template", sorted(ep.TEMPLATES))
def test_vorlage_ist_ehrlich_qualitativ(template, tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(template=template)
    assert "schematic, not to scale" in p.subtitle
    assert "not to scale" in p.svg
    assert "kJ" not in p.svg and "kJ" not in " ".join(p.notes)
    fig = ep.build_figure(**ep.template_kwargs(template))
    ax = fig.axes[0]
    assert not [t for t in ax.get_yticklabels() if t.get_text()]
    for text in _arrows(fig).values():
        assert not any(ch.isdigit() for ch in text.get_text()), text.get_text()


def test_vorlagen_decken_die_lehrbuchfaelle_ab():
    assert {"exothermic", "endothermic", "sn1_e1", "sn2_e2", "catalysis"} <= set(ep.TEMPLATES)
    assert ep.analyze(ep.TEMPLATES["exothermic"]["energies"]).delta < 0
    assert ep.analyze(ep.TEMPLATES["endothermic"]["energies"]).delta > 0
    sn1 = ep.analyze(ep.TEMPLATES["sn1_e1"]["energies"])
    assert len(sn1.barriers) == 2 and sn1.rate_determining == [1]
    assert len(ep.analyze(ep.TEMPLATES["sn2_e2"]["energies"]).barriers) == 1
    cat = ep.TEMPLATES["catalysis"]
    assert cat["catalyzed"][0] == cat["energies"][0] and cat["catalyzed"][-1] == cat["energies"][-1]


def test_sn1_vorlage_nennt_den_ersten_schritt(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    joined = " ".join(generate_energy_profile(template="sn1_e1").notes)
    assert "Step 1" in joined and "rate-determining" in joined
    assert len(generate_energy_profile(template="sn1_e1").notes) == 1


# --- Das Werkzeug ---------------------------------------------------------------------


def test_werkzeug_schreibt_dateien_und_nennt_die_zahlen(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(energies=[0, 85, -40], title="Exothermic step")
    assert p.type == "plot" and p.name == "Exothermic step"
    assert Path(p.files["png"]).exists() and Path(p.files["svg"]).exists()
    joined = " ".join(p.notes)
    assert "Eₐ = 85 kJ/mol" in joined
    assert "ΔE = −40 kJ/mol" in joined


def test_groesse_bestimmt_achse_und_symbole(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    g = generate_energy_profile(energies=[0, 60, 20, 45, -30], quantity="G")
    joined = " ".join(g.notes)
    assert "ΔG‡ step 1 = 60 kJ/mol" in joined and "ΔG‡ step 2 = 25 kJ/mol" in joined
    assert "ΔG = −30 kJ/mol" in joined and "exergonic" in joined
    assert "Gibbs energy" in g.svg
    assert "rate-determining: step 1 " in joined.lower()
    h = generate_energy_profile(energies=[0, 80, 30], quantity="H")
    assert "ΔH‡ = 80 kJ/mol" in " ".join(h.notes) and "endothermic" in " ".join(h.notes)
    assert "Enthalpy" in h.svg


def test_katalysator_vergleich_mit_zahlen(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(energies=[0, 85, -40], catalyzed_energies=[0, 50, 10, 45, -40])
    joined = " ".join(p.notes)
    assert "catalyzed" in joined.lower() and "50 kJ/mol" in joined


def test_ohne_titel_ueberschreibt_kein_profil_das_andere(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    a = generate_energy_profile(energies=[0, 85, -40])
    b = generate_energy_profile(energies=[0, 80, -40])
    assert a.files["png"] != b.files["png"]
    assert a.files["png"] == generate_energy_profile(energies=[0, 85, -40]).files["png"]


def test_unparsbarer_mathtext_im_titel_stuerzt_nicht(tmp_path, monkeypatch):
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(energies=[0, 85, -40], labels=["A $#$ B", "TS", "P"], title="A $#$ B")
    assert p.files["png"]


def test_notizen_bleiben_knapp(tmp_path, monkeypatch):
    """Jede Notizzeile macht die Figur im Panel flacher (PlotView --plot-notes)."""
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(energies=[0, 60, 20, 45, -30], catalyzed_energies=[0, 40, 10, 35, -30])
    assert len(p.notes) == 3
    assert p.notes[0] == "Eₐ step 1 = 60 kJ/mol · Eₐ step 2 = 25 kJ/mol · ΔE = −30 kJ/mol (products lower)"


def test_spanne_wird_nie_als_schrittbarriere_ausgegeben(tmp_path, monkeypatch):
    """0/50/40/70/−10: Schrittbarrieren 50 und 30, bestimmend Schritt 2 mit Spanne 70.

    70 ist keine Barriere eines Schritts — Untertitel und Faktenzeile dürfen sie nicht
    als Eₐ ausgeben; der Satz zum bestimmenden Schritt nennt sie als Höhe über dem Tiefsten.
    """
    monkeypatch.setattr("chempane.server.PLOT_DIR", tmp_path)
    p = generate_energy_profile(energies=[0, 50, 40, 70, -10])
    assert "Eₐ 70" not in p.subtitle and "rate-determining step 2" in p.subtitle
    assert p.notes[0].startswith("Eₐ step 1 = 50 kJ/mol · Eₐ step 2 = 30 kJ/mol")
    assert "70 kJ/mol" not in p.notes[0]
    assert "step 2 — TS2 lies highest above the lowest state before it (70 kJ/mol)" in p.notes[1]


def test_katalysierte_spanne_heisst_effektiv():
    # katalysiert: ÜZ2 (45) liegt 45 über den Edukten, aber nur 35 über der Zwischenstufe 10
    # direkt davor — 45 ist keine Schrittbarriere, also „eff.“.
    fig = ep.build_figure([0, 85, -40], ep.default_labels(3), catalyzed=[0, 30, 10, 45, -40])
    label = _arrows(fig)["barrier-catalyzed-label"].get_text()
    assert "eff." in label and "45" in label
    # Liegt das Tiefste direkt davor, ist es die Schrittbarriere — ohne „eff.“.
    fig = ep.build_figure([0, 85, -40], ep.default_labels(3), catalyzed=[0, 30, -20, 35, -40])
    label = _arrows(fig)["barrier-catalyzed-label"].get_text()
    assert "eff." not in label and "55" in label


def test_ohne_einheit_keine_leeren_klammern():
    fig = ep.build_figure([0, 85, -40], ep.default_labels(3), unit="")
    assert "[]" not in fig.axes[0].get_ylabel()
    assert not _arrows(fig)["barrier-1-label"].get_text().endswith(" ")
