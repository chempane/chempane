"""Ein Rechenweg als Daten, aus denen auch der Text entsteht (W26).

Panel und Modell bekommen dieselbe Rechnung: das Panel die Schritte als Daten, das Modell den Text.
Damit beides nicht auseinanderläuft, setzt `Working` den Text aus genau den Feldern zusammen, die auch
im Payload stehen. Eine Zeile ist eine Vorlage mit Platzhaltern auf ihre Schritte:

    c = Step("c", "A/(εl)", f"{a:.7g}/({eps:g} × {d:g})", conc, "{:.7g} mol/L")
    w.add("{c.symbol} = {c.formula} = {c.put} = **{c.shown}**", c=c)     # oder kurz: w.eq(c, bold=True)

Vorlagen sind feste Zeichenketten. Eingaben des Nutzers (Substanz, Einheit) stehen nur in Feldern,
sonst würde eine geschweifte Klammer darin als Platzhalter gelesen.

Kein Import außer der Standardbibliothek: der Rechenkern läuft auch ohne Server (test_rechenkern_rein.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite


class Caution(str):
    """Hinweis, der das Ergebnis einschränkt. Im Text ein Satz wie jeder andere, im Panel hervorgehoben."""


@dataclass
class Step:
    """Ein Schritt oder Ergebnis. `value` ist eine Zahl samt Anzeige `fmt` ("{:.2f} %") oder fertiger Text."""

    symbol: str = ""
    formula: str = ""
    put: str = ""  # eingesetzte Zahlen
    value: float | str | None = None
    fmt: str = "{}"
    title: str = ""
    note: str = ""
    unit: str = ""
    warn: bool = False
    shown: str = ""
    group: str = ""
    id: str = ""

    def __post_init__(self):
        if not self.shown and self.value is not None:
            self.shown = self.fmt.format(self.value)
        if isinstance(self.value, str):
            self.value = None
        self.unit = self.unit or (self.fmt.rpartition("}")[2].strip() if self.value is not None else "")


@dataclass
class Table:
    """`pick`: Zeilen sind im Panel wählbar (Banden). `notes` hat dann einen Satz je Zeile, auch leer."""

    columns: list[str]
    rows: list[list[str]]
    title: str = ""
    pick: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class Note:
    text: str
    warn: bool = False


class Working:
    def __init__(self, title: str, sep: str = "\n"):
        self.title, self.sep = title, sep
        self.headline = ""
        self.group = ""  # Überschrift der folgenden Schritte im Panel
        self.steps: list[Step] = []
        self.results: list[Step] = []
        self.tables: list[Table] = []
        self.notes: list[Note] = []
        self._lines = [f"# {title}"]

    @property
    def text(self) -> str:
        return self.sep.join(self._lines)

    # --- Text und Daten zugleich ------------------------------------------------------------------

    def add(self, template: str, *, results: tuple[str, ...] = (), cont: bool = False, **steps: Step) -> None:
        """Eine Textzeile aus Schritten. `results` nennt die Schlüssel, die oben im Panel stehen; `cont` setzt
        die vorige Zeile fort."""
        line = template.format(**steps)
        if cont:
            self._lines[-1] += " " + line
        else:
            self._lines.append(line)
        self.keep(*steps.values())
        self.results += [steps[key] for key in results]

    def keep(self, *steps: Step) -> None:
        """Schritte ins Payload; wer schon darin steht (Überschrift und Rechenweg), nur einmal."""
        for step in steps:
            if not step.id:
                step.id = f"s{len(self.steps) + 1}"
                step.group = step.group or self.group
                self.steps.append(step)

    def head(self, template: str, **steps: Step) -> None:
        """Das Ergebnis fett unter dem Titel. Die Schritte darin stehen auch im Panel oben."""
        self.headline = template.format(**steps)
        self._lines += ["", f"**{self.headline}**", ""]
        self.results += steps.values()

    def eq(self, step: Step, *, bold: bool = False, before: str = "", after: str = "") -> None:
        """„c = Formel = Zahlen = **Ergebnis**“; leere Teile entfallen. `after` steht im Panel am Schritt,
        eine `Caution` oben bei den Warnungen."""
        shown = f"**{step.shown}**" if bold else step.shown
        self._lines.append(before + " = ".join(p for p in (step.symbol, step.formula, step.put, shown) if p) + after)
        if isinstance(after, Caution):
            self.notes.append(Note(after.lstrip(" ."), True))
        elif after.strip(" ."):
            step.note = after.lstrip(" .")
        self.keep(step)
        if bold:
            self.results.append(step)

    def say(self, text: str, *, bullet: bool = False, before: str = "") -> None:
        """Ein Satz zur Rechnung: Annahme, Hinweis oder (`Caution`) Warnung."""
        self._lines.append(("- " if bullet else before) + text)
        self.notes.append(Note(str(text), isinstance(text, Caution)))

    def also(self, text: str, join: str = " ") -> None:
        """Wie `say`, aber in derselben Textzeile wie das Vorige."""
        self._lines[-1] += join + text
        self.notes.append(Note(str(text), isinstance(text, Caution)))

    def table(self, table: Table, bold_first: bool = False) -> None:
        self._lines += [f"| {' | '.join(table.columns)} |", "|" + "---|" * len(table.columns)]
        for first, *rest in table.rows:
            self._lines.append(f"| {' | '.join([f'**{first}**' if bold_first else first, *rest])} |")
        self.tables.append(table)

    # --- nur Text ---------------------------------------------------------------------------------

    def raw(self, *lines: str) -> None:
        """Überschriften und Leerzeilen. Was der Nutzer wissen muss, gehört nicht hierher."""
        self._lines += lines

    # --- Payload ----------------------------------------------------------------------------------

    def data(self) -> dict:
        """Felder von payloads.CalculationPayload, leere weggelassen."""

        def step(s: Step) -> dict:
            number = s.value if isinstance(s.value, (int, float)) and isfinite(s.value) else None
            found = {"id": s.id, "title": s.title, "symbol": s.symbol, "formula": s.formula, "substituted": s.put,
                     "display": s.shown, "value": number, "unit": s.unit if number is not None else "", "note": s.note,
                     "group": s.group, "warn": s.warn}
            # Kein `v in ("", None, False)`: 0 == False, eine berechnete Null fiele heraus
            return {k: v for k, v in found.items() if v != "" and v is not None and v is not False}

        results = []
        for s in self.results:
            if s.id not in results:
                results.append(s.id)
        return {
            "name": self.title, "headline": self.headline, "results": results, "steps": [step(s) for s in self.steps],
            "tables": [{"title": t.title, "columns": t.columns, "rows": t.rows, "pick": t.pick, "notes": t.notes}
                       for t in self.tables],
            "notes": [{"text": n.text, "warn": n.warn} for i, n in enumerate(self.notes) if n not in self.notes[:i]],
            "text": self.text,
        }
