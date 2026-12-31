"""Pydantic payload models for MCP structured output."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    model_serializer,
    model_validator,
)

from chempane.plot_svg import compact_plot_svg


class _PlotSvg(BaseModel):
    """Basis der Diagramm-Payloads: das Matplotlib-SVG geht gekürzt ins Ergebnis.

    Ein Serializer am Feld statt eines Aufrufs an jeder Baustelle — so kann kein neues
    Diagrammwerkzeug das Kürzen vergessen (plot_svg.py nennt die Messung).
    """

    svg: str = ""

    @field_serializer("svg")
    def _kurz(self, value: str) -> str:
        return compact_plot_svg(value)


class AtomData(BaseModel):
    idx: int
    el: str
    x: float
    y: float
    hCount: int = 0
    charge: int = 0


class FunctionalGroup(BaseModel):
    name: str
    atomIndices: list[int] = []
    # Zahl der Gruppen, nicht der markierten Atome — das Panel zeigt sie
    # neben dem Namen, und dort liest sie jeder als "wie viele davon".
    count: int = 1
    color: str = "#999999"


class StereoWarning(BaseModel):
    """Ein Stereoelement, dessen Konfiguration die Eingabe offen lässt."""

    kind: str  # "atom" | "double_bond"
    # Indizes in `atoms` desselben Payloads. Leer, wenn die Zeichnung die
    # Atome nicht mehr zeigt (abgekürzte Gruppen) — der Hinweis bleibt dann.
    atoms: list[int] = []
    label: str = ""


class LipinskiData(BaseModel):
    mw: float | None = None
    logP: float | None = None
    hbd: int | None = None
    hba: int | None = None
    passes: bool = False
    violations: int = 0


class IsomerCandidate(BaseModel):
    """One structure a family name ("xylene", "Glucose") can mean."""

    label: str
    name: str = ""
    smiles: str
    svg: str = ""


class ProteinView(BaseModel):
    """Protein cartoon for the panel (backbone N/Cα/O, secondary structure, bound groups)."""

    # Docstring steht im Ausgabeschema (Modell liest es) → Englisch.
    # Bewusst ohne `type`: Teil von ProteinPayload/Protein3DPayload, kein eigenes Panel.
    title: str = ""
    subtitle: str = ""
    source: str = ""  # "pdb" | "alphafold"
    identifier: str = ""  # PDB-ID oder AlphaFold-Modell
    colorBy: str = "ss"  # Ausgangsfarbe: "ss" | "chain"
    # Je Kette: id, label, color, first, last, segments=[{ca: Base64 int16 in
    # 0,1 Å, o: Base64 int8 O−Cα in 0,1 Å, ss: "HEC…", q: AlphaFold-
    # Konfidenzklasse 1–4 je Rest, r: Restnummern als Läufe [erste, Anzahl]}] — Format in protein_view.py
    chains: list[dict[str, Any]] = []
    # Cofaktoren/Metallionen/Inhibitoren: code, name, chain, e (Elemente), xyz (wie ca)
    ligands: list[dict[str, Any]] = []
    citation: str = ""
    plddtMean: float | None = None
    ssSource: str = "deposited"  # "computed": eigene DSSP-artige Zuweisung
    # Antikörper: IgG-Schema im Panel. start "scheme"|"structure", highlight
    # "fab"|"igg"|"" (welcher Teil des IgG die gezeigte Struktur ist), caption.
    scheme: dict[str, str] | None = None


class NewmanSubstituent(BaseModel):
    """One substituent in a Newman projection."""

    label: str
    # Winkel im Uhrzeigersinn von oben, wie der Betrachter (vor dem vorderen Atom) sieht.
    angle: float


class NewmanAtom(BaseModel):
    """Front or rear atom of a Newman projection."""

    locant: int
    # Reihenfolge im Uhrzeigersinn aus Betrachtersicht, Bezugssubstituent zuerst.
    substituents: list[NewmanSubstituent] = []
    reference: str = ""
    # True, wenn die Eingabe die Konfiguration an diesem Atom offen lässt.
    unspecified: bool = False


class NewmanView(BaseModel):
    """Newman projection along one C–C bond of the main chain."""

    bond: str  # z. B. "C2-C3"; vorn steht der kleinere Lokant
    front: NewmanAtom
    rear: NewmanAtom
    # Torsionswinkel Bezug vorn → Bezug hinten, Vorzeichen nach IUPAC, (-180, 180].
    dihedral: int
    conformation: str = ""  # z. B. "antiperiplanar (anti)"; "" bei anderen Winkeln
    staggered: bool = False
    eclipsed: bool = False
    bonds: list[str] = []  # alle wählbaren Bindungen, z. B. ["C1-C2", "C2-C3"]
    defaultBond: str = ""
    note: str = ""


class MoleculeCore(BaseModel):
    # Kern mit genau den Feldern, die der gehostete Server ausliefert
    # (RemoteMoleculePayload, eingefroren in tests/test_remote_freeze.py).
    # Neue lokale Felder gehören in MoleculePayload, nie hierher.
    type: str = "molecule"
    svg: str = ""
    atoms: list[AtomData] = []
    # Zusatzansichten des Panels ("all_h", "fischer", "haworth"): nur, OB es
    # sie gibt. Die Zeichnungen holt das Panel beim ersten Klick per
    # generate_molecule(**viewRequest, view=…) — eager machten sie 55–60 % der
    # Antwort aus, und das Modell liest den ganzen Text mit (26.10.2026).
    views: list[str] = []
    # Aufruf, der dieselbe Zeichnung wiederholt: das SMILES aus resolve()
    # (gleiche Atomreihenfolge → Highlights bleiben gültig) plus Zeichenoptionen.
    viewRequest: dict[str, Any] = {}
    # Nur bei generate_molecule(view=…): die angeforderte Zusatzansicht. Das
    # Panel holt sie so per Klick; ruft das Modell view selbst, startet das
    # Panel auf ihr (initialView), alles andere bleibt wie gewohnt.
    initialView: str = ""
    viewSvg: str = ""
    viewAtoms: list[AtomData] = []
    # Ringzucker: warum es keine Fischer-Projektion gibt (ein Satz).
    projectionNote: str = ""
    name: str = ""
    subtitle: str = ""
    properties: dict[str, str] = {}
    functionalGroups: list[FunctionalGroup] = []
    # Unbestimmte Stereozentren/Doppelbindungen; stereoNote ist derselbe
    # Befund als Satz fürs Modell, falls kein Panel angezeigt wird.
    stereoWarnings: list[StereoWarning] = []
    stereoNote: str = ""
    # Schreibweise, unter der der Name gefunden wurde, wenn nicht wörtlich
    # ("Dexamethason" → "Dexamethasone"); "" bei wörtlichem Treffer/SMILES.
    foundAs: str = ""
    lipinski: LipinskiData | None = None
    # Geschriebene Dateien: {"png": pfad, "svg": pfad, "cdxml": pfad}.
    # PNG/SVG sind die Primärformate; cdxml nur auf Anforderung (dann ist
    # zusätzlich cdxml_path gesetzt — Kompatibilität für UI + open_chemdraw_file).
    files: dict[str, str] = {}
    cdxml_path: str = ""
    # Nur bei type="ambiguous" gefüllt (AmbiguousPayload): der Name meint
    # mehrere Isomere, gezeichnet wurde keins. Die Felder stehen hier und nicht
    # nur in der Unterklasse, damit das outputSchema von generate_molecule sie
    # ehrlich zeigt — die Annotation bleibt MoleculePayload (eine Union würde
    # das SDK in {"result": …} wickeln).
    message: str = ""
    candidates: list[IsomerCandidate] = []
    # Nur bei type="protein" gefüllt (ProteinPayload, E8): ein Protein- oder
    # Antikörpername, gezeichnet als Rückgratspur statt Strukturformel.
    protein: ProteinView | None = None


class HybridizationGroup(BaseModel):
    """Heavy atoms that share a hybridization label, or a caveat about some of them."""

    # "sp³" | "sp²" | "sp" | "no simple label" (kind "label": every heavy atom is
    # in exactly one) · "lone pair in conjugation" | "terminal atoms" (kind "caveat").
    name: str
    kind: str = "label"
    atomIndices: list[int] = []  # Indizes in `atoms` desselben Payloads
    count: int = 0
    color: str = "#999999"
    note: str = ""  # was das Etikett bedeutet bzw. warum der Hinweis dasteht


class MoleculeHighlight(BaseModel):
    """Part of the structure marked on request (generate_molecule highlight)."""

    # Docstring steht im Ausgabeschema (Modell liest es) → Englisch.
    kind: str  # "group" | "keyword" | "smarts"
    label: str  # was markiert ist, englisch ("Ester", "Stereocenters", "SMARTS C(=O)O")
    group: str = ""  # Servername der funktionellen Gruppe (Chip im Panel), sonst ""
    atomIndices: list[int] = []  # Indizes in `atoms` desselben Payloads
    count: int = 0  # Zahl der Treffer (Gruppen, Ringe, Zentren, Atome)
    color: str = "#999999"  # Panelfarbe; die Dateien mischen sie wie der Glow mit Weiß


class MoleculePayload(MoleculeCore):
    # Lokaler Server: Kern plus Felder, die der gehostete Server nicht kennt.
    # Nur bei generate_molecule(view="newman") gefüllt.
    newman: NewmanView | None = None
    # Hybridisierung der Schweratome (chempane.hybridization); leer bei
    # Zusatzansichten und Proteinen.
    hybridization: list[HybridizationGroup] = []
    # Ohne Netz aus der Struktur gerechnet (chempane.descriptors): rotatableBonds
    # (Veber), fractionSp3 (None ohne C), rings, aromaticRings, stereocenters.
    descriptors: dict[str, Any] = {}
    # Nur bei generate_molecule(highlight=…). Ohne Bestellung fehlt der Schlüssel
    # ganz (Serializer unten): das Ergebnis bleibt feldgleich zu vorher.
    highlight: MoleculeHighlight | None = None
    # Mechanismus-Knöpfe, die der Server für diesen Stoff zeichnet
    # (mechanism_substrate.follow_up_mechanisms); das Panel bietet nur diese an.
    # Leer → Schlüssel fehlt (Serializer unten), wie bei highlight.
    followUpMechanisms: list[str] = []

    @model_serializer(mode="wrap")
    def _ohne_leeres_highlight(self, handler):
        data = handler(self)
        if isinstance(data, dict):
            if data.get("highlight", 0) is None:
                del data["highlight"]
            if data.get("followUpMechanisms", 0) == []:
                del data["followUpMechanisms"]
        return data


class ProteinPayload(MoleculePayload):
    """Protein instead of a skeletal formula: cartoon (generate_molecule)."""

    type: str = "protein"


class AmbiguousPayload(MoleculePayload):
    """Auswahl statt Zeichnung: ein Familienname, mehrere Kandidaten.

    Unterklasse, damit generate_molecule weiter `-> MoleculePayload` annotiert
    bleibt; das SDK serialisiert die Instanz samt eigenem `type`.
    """

    type: str = "ambiguous"


class MolEntry(BaseModel):
    svg: str = ""
    name: str = ""
    # Stöchiometrischer Koeffizient in einer Reaktion; 1 wird nicht gezeigt.
    coefficient: int = 1


class ReactionBalance(BaseModel):
    """Atom and charge balance of the equation as drawn (all coefficients 1)."""

    # Docstring steht im Ausgabeschema (Modell liest es) → Englisch.
    # Bewusst ohne `type`: kein eigenes Panel, nur ein Teil von ReactionPayload.

    balanced: bool
    # Element → (rechts − links); + = rechts mehr. Leer, wenn ausgeglichen.
    difference: dict[str, int] = {}
    chargeDifference: int = 0  # Gesamtladung rechts − links
    # Kleinste ganzzahlige Koeffizienten, Edukte dann Produkte; None, wenn die
    # Eingabe ausgeglichen ist oder es keinen eindeutigen positiven Satz gibt.
    suggestedCoefficients: list[int] | None = None
    formulas: list[str] = []  # Hill-Formeln, gleiche Reihenfolge
    summary: str = ""  # Badge-Text fürs Panel, z. B. "right side lacks H₂O"
    suggestedEquation: str = ""  # z. B. "2 H₂ + O₂ → 2 H₂O"
    note: str = ""  # derselbe Befund als Satz fürs Modell
    # Atomökonomie in Prozent für das Zielprodukt (erstes Produkt, beim
    # Retropfeil der erste Stoff links); None ohne ausgeglichene Gleichung.
    atomEconomy: float | None = None
    atomEconomyNote: str = ""  # Rechenweg bzw. Grund, warum keine Zahl dasteht


class ReactionPayload(BaseModel):
    type: str = "reaction"
    name: str = ""
    conditions: str = ""
    conditions_below: str = ""
    arrow: str = "forward"
    reactants: list[MolEntry] = []
    products: list[MolEntry] = []
    files: dict[str, str] = {}
    cdxml_path: str = ""
    # None, wenn sich die Bilanz nicht prüfen lässt (Platzhalteratome).
    balance: ReactionBalance | None = None
    # Gezeichnete Koeffizienten (Edukte, dann Produkte); leer = alle 1.
    coefficients: list[int] = []
    # Die Aufrufargumente ohne `formats`/`coefficients`: der Knopf „Apply
    # coefficients“ wiederholt damit denselben Aufruf mit Koeffizienten.
    request: dict[str, Any] = {}


class BatchPayload(BaseModel):
    type: str = "batch"
    molecules: list[MoleculePayload] = []
    cdxml_paths: list[str] = []
    failed: list[str] = []


class SpectrumPeak(BaseModel):
    position: float
    intensity: float = 1.0
    width: float | None = None
    label: str = ""


class SpectrumPayload(_PlotSvg):
    type: str = "spectrum"
    spectrum_type: str
    name: str = ""
    svg: str = ""
    files: dict[str, str] = {}


# Same names as tlc.SPOT_COLORS (test-enforced); "" keeps the neutral gray spot.
TlcSpotColor = Literal[
    "", "yellow", "orange", "red", "pink", "purple", "blue", "blue-green", "green", "yellow-green", "brown", "gray"
]


class TlcSpot(BaseModel):
    """One spot on a TLC lane. rf is the ratio substance/front (0…1)."""

    rf: float
    label: str = ""
    # 1.0 = strong spot, ~0.3 = faint — only affects how solid it is drawn.
    intensity: float = 1.0
    color: TlcSpotColor = ""


class TlcLane(BaseModel):
    """One application point on the plate, e.g. "Edukt" or "Co-Spot"."""

    name: str
    spots: list[TlcSpot] = []


class TlcPayload(_PlotSvg):
    type: str = "tlc"
    name: str = ""
    solvent: str = ""
    detection: str = ""
    lanes: list[TlcLane] = []
    svg: str = ""
    files: dict[str, str] = {}


class ScopeEntry(BaseModel):
    """One product in a substrate-scope figure (the grid's cells)."""

    structure: str
    # Identifier printed under the structure, e.g. "1a". Left empty the tool
    # numbers the entries itself (1a, 1b, 1c …), as papers do.
    label: str = ""
    # Yield as printed: "78%", "78" (a % is added) or free text ("quant.").
    yield_text: str = ""
    # Anything extra the figure carries: "ee 94%", "dr 10:1", "12 h, 60 °C".
    notes: str = ""


class ScopePayload(BaseModel):
    type: str = "scope"
    name: str = ""
    conditions: str = ""
    columns: int = 0
    entries: list[ScopeEntry] = []
    # Entries (or header components) that could not be resolved — the figure
    # is drawn from the rest, like batch_generate does.
    failed: list[str] = []
    svg: str = ""
    files: dict[str, str] = {}


class DatabaseRow(BaseModel):
    key: str
    val: str


class GhsHazard(BaseModel):
    code: str  # "H302", "H300+H310"
    text: str = ""
    # Nur ECHA-Aggregate nennen einen Anteil; None heisst "nicht angegeben",
    # nie 0 %.
    percent: float | None = None


class GhsNotClassified(BaseModel):
    """Eine Quelle meldet ausdruecklich "erfuellt die GHS-Kriterien nicht"."""

    percent: float | None = None
    reports: int | None = None
    total: int | None = None


class GhsGroup(BaseModel):
    """Die Einstufung EINER Quelle (PubChem ReferenceNumber)."""

    id: str  # stabil: "ghs-<ReferenceNumber>"
    source: str  # lesbarer Quellenname
    record_name: str = ""
    url: str = ""
    lead: bool = False
    note: str = ""  # z. B. "record name differs: …"
    signal: str = ""
    hazards: list[GhsHazard] = []
    pictograms: list[str] = []
    p_codes: list[str] = []
    not_classified: GhsNotClassified | None = None
    reports_total: int | None = None


class DatabaseSource(BaseModel):
    type: str  # "PubChem" | "GHS" — zugleich der Reiter im Panel, je Typ einer
    source: str
    url: str
    rows: list[DatabaseRow] = []
    # GHS: eine Gruppe je Quelle, Leitquelle zuerst. Leer + `note`, wenn PubChem
    # nichts hat oder der Abruf scheiterte (status "empty" / "error").
    groups: list[GhsGroup] = []
    status: str = ""
    note: str = ""


class DatabasePayload(BaseModel):
    type: str = "database"
    molecule_svg: str = ""
    sources: list[DatabaseSource] = []
    # Dieselben Strukturdaten wie im MoleculePayload — damit das Panel zwischen
    # Datenblatt und Struktur umschalten kann, ohne dafuer nachzuladen. RDKit
    # rechnet beides lokal in Millisekunden; teuer ist nur das Netz, und das
    # steckt in `sources`, die ohnehin schon geholt wurden.
    atoms: list[AtomData] = []
    functionalGroups: list[FunctionalGroup] = []
    stereoWarnings: list[StereoWarning] = []
    stereoNote: str = ""
    foundAs: str = ""
    name: str = ""
    smiles: str = ""


class MechanismStepPayload(BaseModel):
    svg: str
    label: str
    is_transition_state: bool = False


class MechanismPayload(BaseModel):
    type: str = "mechanism"
    name: str
    reaction_type: str
    steps: list[MechanismStepPayload]
    current_step: int = 0
    # Etappe B (0.8.0): True = die Substrate des Nutzers sind gezeichnet; False = Vorlage.
    substrates_drawn: bool = False
    # Warum die Vorlage gezeichnet ist, obwohl die Substrate passen ("" im Normalfall)
    fallback_reason: str = ""
    # Etappe E2: konkurrierende Eliminierung (E1/E2) in einem Satz je Hinweis; [] = keine
    notes: list[str] = []
    # Etappe E2: jeder Schritt ist ein Gleichgewicht (Fischer) — das Panel zeichnet ⇌ statt →
    reversible: bool = False


class ReactionSpec(BaseModel):
    """Reaction visual on an Anki card side (names or SMILES)."""

    reactants: list[str]
    products: list[str]
    conditions: str = ""


class SpectrumSpec(BaseModel):
    """Spectrum visual on an Anki card side."""

    spectrum_type: str
    peaks: list[SpectrumPeak]
    title: str = ""


class CardSide(BaseModel):
    """One side of an Anki card: text plus at most one rendered visual."""

    text: str = ""
    structure: str = ""  # compound name or SMILES
    reaction: ReactionSpec | None = None
    spectrum: SpectrumSpec | None = None


class AnkiCard(BaseModel):
    front: CardSide
    back: CardSide
    tags: list[str] = []
    # Basic-and-Reversed: EINE Notiz erzeugt BEIDE Richtungen (Front→Back
    # und Back→Front). Schließt cloze aus.
    reversed: bool = False
    # Cloze/Lückentext: front.text trägt die {{c1::...}}-Lücken, back.text
    # wird Ankis "Back Extra"-Feld. Schließt reversed aus.
    cloze: bool = False


class AnkiCardPreview(BaseModel):
    """One card as the panel previews it: text as in the deck, image as a small PNG data URI."""

    front: str = ""
    back: str = ""
    front_image: str = ""
    back_image: str = ""


class AnkiDeckPayload(BaseModel):
    type: str = "anki_deck"
    delivery: str = "apkg"
    name: str
    cards: int
    media: int
    fronts: list[str] = []
    file: str = ""
    # Etappe 5: Vorschau der ersten Karten fürs Panel; leer bei älteren Ergebnissen.
    previews: list[AnkiCardPreview] = []


class StandardAddition(BaseModel):
    """Equal aliquots, added concentrations at final volume, one final volume or one per point."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    unit: Literal["mg/L", "µg/mL", "ug/mL", "mg/mL", "g/L", "mol/L", "mmol/L", "µmol/L"]
    aliquot_ml: float = Field(gt=0)
    final_ml: float | list[float]
    dilution_factor: float = Field(default=1, ge=1)


class InternalStandard(BaseModel):
    """Internal-standard levels and responses paired with each calibration point."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    concentrations: list[Annotated[float, Field(gt=0)]]
    signals: list[float]
    blank: float = 0


class AssaySample(BaseModel):
    """Repeat readings of one preparation, in measurement order."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    readings: list[float] = Field(min_length=1, max_length=20)
    dilution_factors: list[Annotated[float, Field(ge=1)]] = Field(default_factory=list, max_length=10)
    stock_ml: float | None = Field(default=None, gt=0)
    sample_mg: float | None = Field(default=None, gt=0)
    tablets: int | None = Field(default=None, gt=0, le=1_000_000)
    is_concentration: float | None = Field(default=None, gt=0)
    is_readings: list[float] | None = Field(default=None, min_length=1, max_length=20)
    reference: float | None = Field(default=None, gt=0)
    spike_added: float | None = Field(default=None, gt=0)
    unspiked: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_preparation(self):
        if (self.spike_added is None) != (self.unspiked is None):
            raise ValueError("Spike recovery needs both spike_added and unspiked.")
        if self.reference is not None and self.spike_added is not None:
            raise ValueError("Use either reference or spike_added with unspiked.")
        if self.stock_ml is None and (self.sample_mg is not None or self.tablets is not None):
            raise ValueError("Provide stock_ml to calculate content from sample_mg or tablets.")
        return self


class CalibrationAssay(BaseModel):
    """Standard concentration unit and separate sample preparations."""

    model_config = ConfigDict(extra="forbid")
    unit: Literal["mg/L", "µg/mL", "ug/mL", "mg/mL", "g/L"]
    samples: list[AssaySample] = Field(min_length=1, max_length=20)
    internal_standard: InternalStandard | None = None

    @model_validator(mode="after")
    def check_total(self):
        for sample in self.samples:
            if self.internal_standard is None:
                if sample.is_concentration is not None or sample.is_readings is not None:
                    raise ValueError("Provide internal_standard for the calibration points.")
            elif sample.is_concentration is None or sample.is_readings is None:
                raise ValueError("Each sample needs is_concentration and paired is_readings.")
        if sum(len(s.readings) for s in self.samples) > 20:
            raise ValueError("Use at most 20 readings across all samples.")
        return self


class PlotPayload(_PlotSvg):
    """Generic rendered diagram (titration curve, species distribution, …)."""

    type: str = "plot"
    name: str
    subtitle: str = ""
    svg: str = ""
    files: dict[str, str] = {}
    # Zahlen und Warnungen, die zum Diagramm gehören und nicht in den Untertitel
    # passen — etwa die zurückgerechneten Proben einer Kalibriergeraden. Leer
    # bei allen älteren Plots, deshalb rückwärtskompatibel.
    notes: list[str] = []


class CurvePayload(PlotPayload):
    """Computed curve whose input values the panel can change."""

    # Werkzeug, Argumente und änderbare Felder (chempane/plot_inputs.py). Eigene Klasse, damit Kalibriergerade,
    # Energieprofil und Vergleich ihr Schema behalten. Leer: Das Panel zeigt keine Regler (alte Chats).
    inputs: dict[str, Any] = {}


class CalcStep(BaseModel):
    """One step: heading or symbol, formula, substituted numbers, result as shown and as a number."""

    id: str
    title: str = ""
    symbol: str = ""
    formula: str = ""
    substituted: str = ""
    display: str = ""
    value: float | None = None
    unit: str = ""
    note: str = ""
    group: str = ""
    warn: bool = False


class CalcTable(BaseModel):
    columns: list[str]
    rows: list[list[str]]
    title: str = ""
    # Zeilen sind wählbar (IR-Banden); notes trägt dann einen Satz je Zeile, auch leer
    pick: bool = False
    notes: list[str] = []


class CalcNote(BaseModel):
    text: str
    warn: bool = False


class CalculationPayload(BaseModel):
    """Worked calculation or prediction. `text` is the full answer in words."""

    type: str = "calculation"
    text: str
    name: str
    headline: str = ""
    # Kennungen der Schritte, die oben als Ergebnis stehen
    results: list[str] = []
    steps: list[CalcStep] = []
    tables: list[CalcTable] = []
    notes: list[CalcNote] = []


class Molecule3DPayload(BaseModel):
    """3D conformer for the interactive panel viewer (ball-and-stick)."""

    type: str = "molecule3d"
    name: str
    atoms: list[dict] = []
    bonds: list[dict] = []
    files: dict[str, str] = {}
    # Aus dem RDKit-Molekül (16.11.2026): die Atomliste trägt nur Elementsymbole, also weder
    # Isotope noch Ladungen — daraus gerechnet zeigte das Panel D2O mit 18,02 g/mol.
    formula: str = ""
    molar_mass: float | None = None
    # Nur bei type="protein" (Protein3DPayload, E8): Rückgratspur statt Konformer.
    subtitle: str = ""
    message: str = ""
    protein: ProteinView | None = None


class Protein3DPayload(Molecule3DPayload):
    """Protein instead of a conformer: rotatable cartoon (generate_3d)."""

    type: str = "protein"
