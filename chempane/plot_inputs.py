"""Eingaben einer Kurve, die das Panel ändern darf (W27).

`inputs` in der Payload trägt drei Dinge:

- `tool` und `arguments`: der Aufruf, der genau diese Kurve ergibt (nur gesetzte Argumente).
- `fields`: was man daran ändern kann, mit Zeichen, Name, Einheit und Bereich des Reglers. Den Wert nennt das Feld
  nicht, er steht in `arguments`; `index` zeigt in eine Liste (pKa). `replaces` nennt Argumente, die beim Ändern
  wegfallen, weil sie dieselbe Größe beschreiben (ke, t½, CL).

Ein Bereich mit `log` geht über ganze Zehnerpotenzen und ist logarithmisch, sonst gilt `step`. Er ist eine
Bedienhilfe und keine Grenze: Ob ein Wert gilt, entscheidet das Werkzeug, und dessen Meldung zeigt das Panel.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

# Eine Zehnerpotenz unter dem Wert bis zwei darüber: Verdoppeln und Verzehnfachen gehen immer
_BELOW, _ABOVE = 1, 2
# Fließkommazahlen reichen weiter, gezeichnet wird dort nichts Sinnvolles mehr
_MIN_EXP, _MAX_EXP = -300, 300


def _exponent(value: float) -> int:
    return int(f"{value:e}".split("e")[1])


def _decades(value: float, below: int = _BELOW, above: int = _ABOVE) -> dict[str, Any]:
    e = min(max(_exponent(value), _MIN_EXP + below), _MAX_EXP - above)
    return {"min": float(f"1e{e - below}"), "max": float(f"1e{e + above}"), "log": True}


def _linear(value: float, low: float, high: float, step: float) -> dict[str, Any]:
    """Fester Bereich; nur wenn Claudes Startwert außerhalb liegt, reicht er bis zur nächsten ganzen Zahl, aber nie bis 0."""
    return {"min": low if value >= low else math.floor(value) or value, "max": high if value <= high else math.ceil(value), "step": step}


def _field(name: str, symbol: str, label: str, unit: str, scale: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"name": name, "symbol": symbol, "label": label, **({"unit": unit} if unit else {}), **scale, **extra}


def _pka(values: list[float]) -> list[dict[str, Any]]:
    many = len(values) > 1
    return [
        _field("pka_values", name := f"pKa{i + 1}" if many else "pKa", name, "", _linear(v, 0, 14, 0.01), index=i)
        for i, v in enumerate(values)
    ]


def _titration(a: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _field("c_acid", "c(acid)", "Acid concentration", "mol/L", _decades(a["c_acid"])),
        _field("v_acid_ml", "V(acid)", "Acid volume", "mL", _decades(a["v_acid_ml"])),
        _field("c_titrant", "c(titrant)", "Titrant concentration", "mol/L", _decades(a["c_titrant"])),
        *_pka(a["pka_values"]),
    ]


def _species(a: dict[str, Any]) -> list[dict[str, Any]]:
    return _pka(a["pka_values"])


def _dose_response(a: dict[str, Any]) -> list[dict[str, Any]]:
    unit = a["unit"]
    fields = [
        _field("ec50", "EC50", "Agonist EC50", unit, _decades(a["ec50"], 2, 3)),
        # 100 heißt Prozent, sonst ist die Einheit unbekannt
        _field("emax", "Emax", "Maximal response", "%" if a["emax"] == 100 else "", _decades(a["emax"], 1, 1)),
        _field("hill", "Hill", "Hill coefficient", "", _linear(a["hill"], 0.1, 5, 0.1)),
    ]
    if a.get("antagonist_kb") is not None:
        # [B] = 0 hat keine Zehnerpotenz: Dann gibt KB die Größenordnung vor
        fields += [
            _field("antagonist_concentration", "[B]", "Antagonist concentration", unit,
                   _decades(a["antagonist_concentration"] or a["antagonist_kb"], 2, 3)),
            _field("antagonist_kb", "KB", "Antagonist KB", unit, _decades(a["antagonist_kb"], 2, 3)),
        ]
    return fields


# Eine Größe, drei Schreibweisen; die erste angegebene gilt (Reihenfolge wie pk.resolve)
_ELIMINATION = (
    ("ke_per_h", "ke", "Elimination constant", "1/h"),
    ("half_life_h", "t½", "Half-life", "h"),
    ("clearance_l_per_h", "CL", "Clearance", "L/h"),
)


def _pk(a: dict[str, Any]) -> list[dict[str, Any]]:
    given = [row for row in _ELIMINATION if row[0] in a]
    (name, symbol, label, unit), rest = given[0], [row[0] for row in given[1:]]
    fields = [
        _field("dose_mg", "Dose", "Dose", "mg", _decades(a["dose_mg"])),
        # Steht neben ke oder t½ auch die Clearance da, folgt sie aus dem neuen Vd
        _field("vd_l", "Vd", "Volume of distribution", "L", _decades(a["vd_l"]),
               **({"replaces": ["clearance_l_per_h"]} if "clearance_l_per_h" in rest else {})),
        _field(name, symbol, label, unit, _decades(a[name]), **({"replaces": rest} if rest else {})),
    ]
    if a.get("ka_per_h"):
        fields += [
            _field("ka_per_h", "ka", "Absorption constant", "1/h", _decades(a["ka_per_h"])),
            _field("bioavailability", "F", "Bioavailability", "", {"min": 0.01, "max": 1, "step": 0.01}),
        ]
    for name, symbol, label, unit in (
        ("tau_h", "τ", "Dosing interval", "h"),
        ("mec_mg_per_l", "MEC", "Minimal effective concentration", "mg/L"),
        ("mtc_mg_per_l", "MTC", "Minimal toxic concentration", "mg/L"),
    ):
        if name in a:
            fields.append(_field(name, symbol, label, unit, _decades(a[name])))
    return fields


_FIELDS: dict[str, Callable[[dict[str, Any]], list[dict[str, Any]]]] = {
    "generate_titration_curve": _titration,
    "generate_species_distribution": _species,
    "generate_dose_response": _dose_response,
    "generate_pk_curve": _pk,
}


def describe(tool: str, **arguments: Any) -> dict[str, Any]:
    """`inputs` für eine fertig geprüfte Kurve; `None` heißt nicht angegeben."""
    given = {k: v for k, v in arguments.items() if v is not None}
    return {"tool": tool, "arguments": given, "fields": _FIELDS[tool](given)}
