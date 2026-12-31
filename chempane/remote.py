"""Separat startbarer Remote-MCP-Konnektor über Streamable HTTP (Pilot).

Anwendungsfall: Name oder SMILES → interaktive 2D-Struktur mit funktionellen Gruppen
im MCP-App-Panel. Bewusst getrennt vom lokalen stdio-Server (`chempane.server`):
- schreibt keine Dateien und liest keine lokalen Pfade
- kein Anki, kein save_png, kein geteilter serverseitiger Panel-Cache
- zustandsloses Streamable HTTP (`stateless_http=True`)
- Eingabe-, Größen-, Nebenläufigkeits- und Rate-Limits für den öffentlichen Betrieb

Start lokal:
    uv run python -m chempane.remote
"""

from __future__ import annotations

import asyncio
import functools
import html
import inspect
import ipaddress
import json
import logging
import math
import os
import re
import sys
import threading
import time
import unicodedata
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from importlib.metadata import version as _pkg_version
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import (
    TransportSecurityMiddleware,
    TransportSecuritySettings,
)
from mcp.types import CallToolResult, Icon, TextContent, ToolAnnotations
from pydantic import BaseModel
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect, Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from chempane import mechanism_arrows, plot_points, remote_budget
from chempane.arg_errors import BoundedErrorServer
from chempane.calculator.lab import LabRequest
from chempane.generator import generate_2d, stereo_fixed_by_cage
from chempane.payloads import (
    CalculationPayload,
    CalibrationAssay,
    CurvePayload,
    FunctionalGroup,
    MechanismPayload,
    Molecule3DPayload,
    MoleculeCore,
    PlotPayload,
    ProteinView,
    ReactionPayload,
    SpectrumPayload,
    SpectrumPeak,
    StandardAddition,
    TlcLane,
    TlcPayload,
)
from chempane.remote_prompts import register_starter_prompts
from chempane.render_style import condense_groups, get_style
from chempane.resolver import (
    _ROUTE_CACHE_MAX,
    _ROUTE_CACHE_TTL_SECONDS,
    NameResolutionError,
    parse_smiles_input,
    purge_expired_routes,
    resolve,
    structure_notation,
)
from chempane.result_budget import calculation_result
from chempane.server import (
    _RESOURCE_URI,
    _UI_META,
    ContentMethod,
    EnergyQuantity,
    EnergyTemplate,
    PhTopic,
    PkTopic,
    SolutionTopic,
    SpectroTopic,
    _ambiguous_payload,
    _calibration_figure,
    _comparison_figure,
    _conformer_payload,
    _dose_response_figure,
    _energy_profile_figure,
    _follow_up_mechanisms,
    _found_as,
    _mechanism_figure,
    _pk_figure,
    _projection_note,
    _projection_views,
    _reaction_scheme,
    _shown_name,
    _species_figure,
    _spectrum_figure,
    _spectrum_prediction,
    _stereo_fields,
    _stereo_variants_payload,
    _titration_figure,
    _tlc_figure,
    _user_facing_errors,
    _view_drawing,
    calculate_content,
    calculate_lab,
    calculate_ph,
    calculate_pharmacokinetics,
    calculate_solution,
    chem_app_ui,
)
from chempane.settings import PACKAGE, env
from chempane.svg_renderer import (
    extract_atom_data,
    extract_functional_groups,
    render_svg,
)
from chempane.validator import Severity, validate_input

MAX_INPUT_LENGTH = 500
MAX_LABEL_LENGTH = 120
MAX_HEAVY_ATOMS = 200
_MAX_TRACKED_CLIENTS = 10_000
# Logo in serverInfo; dieselbe Datei wie /favicon.ico.
_ICON_URL = "https://mcp.chempane.com/assets/icon.png"
# Claude leitet MCP-Tool-Aufrufe über das eigene Backend; laut Anthropic-Doku (Connector-Authentifizierung,
# „outbound traffic … originates from") kommen sie aus diesen Bereichen. Ein Limit je IP wäre dort ein
# gemeinsamer Deckel für alle Nutzer, deshalb zählt der Bereich als ein Schlüssel mit eigenem Limit.
_ANTHROPIC_EGRESS = ("160.79.104.0/21", "153.61.216.0/21")
_SHARED_KEY = "shared-egress"
# Deckel der OAuth-Erkundungspfade als Vielfaches des Werkzeuglimits (30/min je IP → 120/min).
_DISCOVERY_FACTOR = 4
# mcp.chempane.com läuft über Cloudflare: Fly sieht dann eine Cloudflare-Adresse als Gegenstelle, die echte
# steht in CF-Connecting-IP. Dem Kopf wird nur geglaubt, wenn die Gegenstelle aus diesen Bereichen kommt
# (https://www.cloudflare.com/ips-v4 und /ips-v6, gelesen am 26.11.2026) — chempane.fly.dev ist auch direkt
# erreichbar, und dort könnte ihn jeder selbst setzen.
_CLOUDFLARE_RANGES = (
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
)
# Logger, deren Meldungen Eingaben zitieren können (Fehlertexte der Tools, Namen im Resolver).
_INPUT_BEARING_LOGGERS = ("mcp", "chempane", "urllib3")
# Ausgeliefert ohne Schalter: genau dieses Werkzeug (eingefroren in tests/test_remote_freeze.py).
_DEFAULT_TOOLS = ("generate_molecule",)
# Positivliste für CHEMPANE_REMOTE_TOOLS, in Registrierreihenfolge: nur Werkzeuge, die auf dem Server
# rechnen und keinen neuen Empfänger von Daten brauchen. generate_molecule ist immer dabei — das Panel
# ruft es für Ansichten und Stereo-Varianten, und der Verzeichniseintrag beschreibt es.
REMOTE_TOOL_NAMES = (
    "generate_molecule",
    "generate_3d",
    "generate_reaction",
    "generate_energy_profile",
    "generate_titration_curve",
    "generate_species_distribution",
    "predict_spectrum",
    "calculate_ph",
    "generate_spectrum",
    "generate_tlc",
    "generate_calibration_curve",
    "generate_pk_curve",
    "generate_dose_response",
    "calculate_solution",
    "calculate_content",
    "calculate_pharmacokinetics",
    "calculate_lab",
    "compare_molecules",
    "generate_mechanism",
    "generate_protein_or_antibody",
)

_REMOTE_INSTRUCTIONS = """\
chempane draws one chemical compound as an interactive 2D skeletal structure with \
highlighted functional groups, molecular formula and molar mass.
It answers requests to see a compound's structure, also when they name no tool; a compound \
name on its own ("caffeine") is drawn by generate_molecule.
Input is an English or IUPAC compound name or a SMILES string; a name in another \
language goes in `label`."""


class RemoteMoleculePayload(MoleculeCore):
    """MoleculePayload mit Remote-Flag für das Panel (keine lokalen Aktionen)."""

    remote: bool = True


# Eigene Ansichtenliste: angeboten und gezeichnet wird nur, was hier steht —
# egal, was der lokale Server künftig kann (tests/test_remote_freeze.py).
_REMOTE_VIEWS = ("all_h", "fischer", "haworth", "chair")
_REMOTE_UNKNOWN_VIEW = "Unknown view '{view}' — use all_h, fischer, haworth or chair."


class RemoteMoleculeToolsPayload(RemoteMoleculePayload):
    """2D structure for the panel, with the tools this server offers (panel buttons follow them)."""

    remoteTools: list[str] = []


class RemoteMoleculeMechanismsPayload(RemoteMoleculeToolsPayload):
    """2D structure with supported mechanism follow-ups."""

    followUpMechanisms: list[str] = []


class RemoteMechanismPayload(MechanismPayload):
    """Complete mechanism in one hosted panel."""

    remote: bool = True
    remoteTools: list[str] = []


class RemotePlotPayload(PlotPayload):
    """Rendered diagram from the hosted server (no files)."""

    remote: bool = True
    remoteTools: list[str] = []


class RemoteCurvePayload(CurvePayload):
    """Computed curve from the hosted server; the panel can redraw it with changed values."""

    remote: bool = True
    remoteTools: list[str] = []


class RemoteReactionPayload(ReactionPayload):
    """Reaction scheme from the hosted server (no files)."""

    remote: bool = True
    remoteTools: list[str] = []


class RemoteMolecule3DPayload(Molecule3DPayload):
    """3D conformer from the hosted server (atoms and bonds only, no files)."""

    remote: bool = True
    remoteTools: list[str] = []


class RemoteSpectrumPayload(SpectrumPayload):
    """Schematic spectrum from the hosted server (no files)."""

    remote: bool = True
    remoteTools: list[str] = []


class RemoteTlcPayload(TlcPayload):
    """TLC plate sketch from the hosted server (no files)."""

    remote: bool = True
    remoteTools: list[str] = []


def active_remote_tools(raw: str | None = None) -> tuple[str, ...]:
    """Werkzeugmenge aus CHEMPANE_REMOTE_TOOLS (Kommaliste oder `all`), in Registrierreihenfolge.

    Leer oder ungesetzt: nur generate_molecule, wie ohne Schalter. Ein unbekannter Name ist
    ein Startfehler — ein still weggelassenes Werkzeug fiele erst im Betrieb auf.
    """
    text = env("REMOTE_TOOLS") if raw is None else raw
    names = [n.strip() for n in text.split(",") if n.strip()]
    if any(n.lower() == "all" for n in names):
        return REMOTE_TOOL_NAMES
    unknown = [n for n in names if n not in REMOTE_TOOL_NAMES]
    if unknown:
        raise ValueError(
            f"CHEMPANE_REMOTE_TOOLS: unknown tool {', '.join(repr(n) for n in unknown)}. "
            f"Allowed: {', '.join(REMOTE_TOOL_NAMES)} — or 'all'."
        )
    return tuple(n for n in REMOTE_TOOL_NAMES if n in names or n in _DEFAULT_TOOLS)


def _core_fields(payload) -> dict:
    """Nur die Felder des eingefrorenen Kerns — lokale Zusatzfelder bleiben draußen."""
    return payload.model_dump(include=set(MoleculeCore.model_fields))


@dataclass(frozen=True)
class RemoteConfig:
    host: str = "127.0.0.1"
    port: int = 8792
    allowed_hosts: tuple[str, ...] = ("127.0.0.1:*", "localhost:*", "[::1]:*", "testserver")
    allowed_origins: tuple[str, ...] = ()
    rate_limit_requests: int = 30
    rate_limit_window_seconds: float = 60.0
    shared_ranges: tuple[str, ...] = _ANTHROPIC_EGRESS
    shared_rate_limit_requests: int = 600
    # Obergrenze für alle Anfragen eines Tages zusammen: der Host kennt kein Ausgabenlimit.
    daily_limit_requests: int = 50_000
    max_concurrent: int = 4
    # Kurze Spitzen warten auf einen freien Platz; erst danach kommt 503.
    queue_wait_seconds: float = 10.0
    # Wartende halten je eine Verbindung offen; darüber hinaus kommt sofort 503.
    max_queued: int = 32
    proxy_ranges: tuple[str, ...] = _CLOUDFLARE_RANGES
    max_request_body_bytes: int = 65_536
    # So lange darf ein Client für seinen Body brauchen, bevor er einen Rechenplatz bekommt.
    body_timeout_seconds: float = 5.0
    trust_proxy: bool = False
    # Nur annehmen, was aus den Proxy-Netzen kommt: die Adresse des Hosts führt sonst am Proxy vorbei.
    require_proxy: bool = False
    path: str = "/mcp"
    # Betreiber und Kontakt der Datenschutzseite: nur aus der Umgebung des Hosts, nie im Repo.
    operator: str = ""
    contact: str = ""
    # Ausgelieferte Werkzeuge (CHEMPANE_REMOTE_TOOLS); ohne Schalter nur generate_molecule.
    tools: tuple[str, ...] = _DEFAULT_TOOLS

    @classmethod
    def from_env(cls) -> RemoteConfig:
        host = env("REMOTE_HOST", "127.0.0.1").strip() or "127.0.0.1"
        port = int(env("REMOTE_PORT") or os.environ.get("PORT") or "8792")
        raw_hosts = env("REMOTE_ALLOWED_HOSTS").strip()
        if raw_hosts:
            allowed_hosts = tuple(h.strip() for h in raw_hosts.split(",") if h.strip())
        else:
            allowed_hosts = ("127.0.0.1:*", "localhost:*", "[::1]:*")
        raw_origins = env("REMOTE_ALLOWED_ORIGINS").strip()
        allowed_origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
        raw_shared = env("REMOTE_SHARED_RANGES").strip()
        shared_ranges = (
            tuple(r.strip() for r in raw_shared.split(",") if r.strip()) if raw_shared else _ANTHROPIC_EGRESS
        )
        raw_proxies = env("REMOTE_PROXY_RANGES").strip()
        proxy_ranges = (
            tuple(r.strip() for r in raw_proxies.split(",") if r.strip()) if raw_proxies else _CLOUDFLARE_RANGES
        )
        return cls(
            host=host,
            port=port,
            allowed_hosts=allowed_hosts,
            allowed_origins=allowed_origins,
            rate_limit_requests=max(1, int(env("REMOTE_RATE_LIMIT", "30"))),
            rate_limit_window_seconds=max(1.0, float(env("REMOTE_RATE_WINDOW", "60"))),
            shared_ranges=shared_ranges,
            shared_rate_limit_requests=max(1, int(env("REMOTE_SHARED_RATE_LIMIT", "600"))),
            daily_limit_requests=max(1, int(env("REMOTE_DAILY_LIMIT", "50000"))),
            max_concurrent=max(1, int(env("REMOTE_MAX_CONCURRENT", "4"))),
            queue_wait_seconds=max(0.0, float(env("REMOTE_QUEUE_WAIT", "10"))),
            max_queued=max(0, int(env("REMOTE_MAX_QUEUED", "32"))),
            proxy_ranges=proxy_ranges,
            max_request_body_bytes=max(4096, int(env("REMOTE_MAX_BODY_BYTES", "65536"))),
            body_timeout_seconds=max(0.5, float(env("REMOTE_BODY_TIMEOUT", "5"))),
            trust_proxy=env("REMOTE_TRUST_PROXY").strip().lower() in {"1", "true", "yes"},
            require_proxy=env("REMOTE_REQUIRE_PROXY").strip().lower() in {"1", "true", "yes"},
            operator=env("REMOTE_OPERATOR").strip(),
            contact=env("REMOTE_CONTACT").strip(),
            tools=active_remote_tools(),
        )


def _validate_text_input(name_or_smiles: str, label: str) -> tuple[str, str]:
    cleaned = (name_or_smiles or "").strip()
    if not cleaned:
        raise ValueError("Please provide a compound name or SMILES string.")
    if len(cleaned) > MAX_INPUT_LENGTH:
        raise ValueError(f"Input is too long ({len(cleaned)} chars; maximum is {MAX_INPUT_LENGTH}).")
    if any(ord(ch) < 32 for ch in cleaned):
        raise ValueError("Input contains invalid control characters.")
    clean_label = (label or "").strip()
    if len(clean_label) > MAX_LABEL_LENGTH:
        raise ValueError(f"Label is too long ({len(clean_label)} chars; maximum is {MAX_LABEL_LENGTH}).")
    return cleaned, clean_label


def _local_rdkit_properties(mol, smiles: str) -> dict[str, str]:
    from rdkit.Chem import Descriptors, rdMolDescriptors

    return {
        "formula": rdMolDescriptors.CalcMolFormula(mol),
        "mw": f"{Descriptors.MolWt(mol):.2f} g/mol",
        "smiles": smiles,
    }


def remote_generate_molecule(
    name_or_smiles: str,
    label: str = "",
    annotate_stereo: bool = False,
    abbreviate_groups: bool = False,
    render_style: str = "",
    stereo_variants: bool = False,
    view: str = "",
) -> RemoteMoleculePayload:
    """Draw one compound as an interactive 2D chemical structure with functional groups.

    Renders a 2D skeletal formula (or requested projection) on the server with RDKit
    and returns an interactive panel showing the drawing, formula, molar mass and
    highlighted functional groups. Read-only: writes no files.

    Input is an English or IUPAC compound name or a SMILES string; a name in another
    language belongs in `label`.

    Args:
        name_or_smiles: English/IUPAC compound name or SMILES string (max 500 chars).
        label: Optional display name below the structure (may be localized).
        annotate_stereo: True prints CIP stereodescriptors (R/S, E/Z).
        abbreviate_groups: True contracts common substituents (Ph, OAc, Boc).
        render_style: "", "compact", "presentation" or "grayscale".
        stereo_variants: True lists stereoisomers (max 3 open centers) as a pick list.
        view: Optional view ("all_h", "fischer", "haworth", "chair").
    """
    cleaned, clean_label = _validate_text_input(name_or_smiles, label)
    get_style(render_style)

    try:
        resolved = resolve(cleaned)
    except NameResolutionError as exc:
        if exc.kind == "protein":
            raise _ProteinInput(
                f"'{cleaned}' is a protein or antibody. This remote pilot draws small-molecule "
                "2D structures only (up to 200 heavy atoms)."
            ) from exc
        if exc.kind != "ambiguous":
            raise
        ambig = _ambiguous_payload(cleaned, exc.candidates)
        return RemoteMoleculePayload(**_core_fields(ambig), remote=True)

    smiles, mol = resolved
    heavy = mol.GetNumHeavyAtoms()
    if heavy > MAX_HEAVY_ATOMS:
        raise ValueError(
            f"Structure has {heavy} heavy atoms; this remote pilot is limited to {MAX_HEAVY_ATOMS} heavy atoms."
        )

    found_as = _found_as(resolved)
    if stereo_variants:
        variants = _stereo_variants_payload(cleaned, clean_label, smiles, mol)
        return RemoteMoleculePayload(**_core_fields(variants), remote=True)
    if view and view not in _REMOTE_VIEWS:
        raise ValueError(_REMOTE_UNKNOWN_VIEW.format(view=view))

    mol = generate_2d(mol)
    for issue in validate_input(mol):
        if issue.severity == Severity.ERROR:
            raise ValueError(f"Input validation failed: {issue.message}")

    display_name = clean_label or _shown_name(cleaned)
    drawn = condense_groups(mol) if abbreviate_groups else mol

    view_svg, view_atoms = "", []
    if view:
        if view == "all_h" and abbreviate_groups:
            raise ValueError("All H is not available for abbreviated drawings.")
        view_svg, view_atoms = _view_drawing(view, cleaned, mol, annotate_stereo, render_style)

    properties = _local_rdkit_properties(mol, smiles)
    groups = [FunctionalGroup(**g) for g in extract_functional_groups(mol)]
    atoms = [] if abbreviate_groups else extract_atom_data(mol)
    views = [] if abbreviate_groups else ["all_h"]
    views += [v for v in _projection_views(mol) if v in _REMOTE_VIEWS]
    view_request: dict[str, object] = {"name_or_smiles": smiles}
    if annotate_stereo:
        view_request["annotate_stereo"] = True
    if render_style:
        view_request["render_style"] = render_style

    return RemoteMoleculePayload(
        type="molecule",
        remote=True,
        svg=render_svg(
            drawn,
            fill_container=True,
            annotate_stereo=annotate_stereo,
            style=render_style,
        ),
        atoms=atoms,
        views=views,
        viewRequest=view_request,
        projectionNote=_projection_note(mol),
        name=display_name,
        properties=properties,
        functionalGroups=groups,
        **_stereo_fields(mol, atoms),
        foundAs=found_as,
        lipinski=None,
        files={},
        cdxml_path="",
        initialView=view,
        viewSvg=view_svg,
        viewAtoms=view_atoms,
    )


# --- Weitere Werkzeuge hinter CHEMPANE_REMOTE_TOOLS ------------------------------------------
# Jedes ruft nur den dateifreien Teil des lokalen Werkzeugs (`_…_figure`, `_reaction_scheme` …).
# Die Grenzen begrenzen Rechenzeit und Ergebnisgröße: ohne load_panel_part (kein Plattencache)
# muss jedes Ergebnis in einem Stück unter 120.000 Zeichen bleiben (tests/test_remote_tools.py).

MAX_TEXT_LENGTH = 120  # Titel, Stoffname, Beschriftung unter einer Struktur
MAX_SHORT_TEXT = 40  # Punkt- und Speziesnamen, Einheit, Indikatorname
MAX_3D_HEAVY_ATOMS = 80
# Zeitdeckel der 3D-Einbettung: Primärweg, dann Distanzgeometrie (lokal 30 s + 10 s).
EMBED_TIMEOUT_S = 10
EMBED_FALLBACK_TIMEOUT_S = 5
MAX_REACTION_SPECIES = 6
# Summe über alle Stoffe: die Größe folgt der Summe, nicht dem größten Stoff.
MAX_REACTION_HEAVY_ATOMS = 60
MAX_CONDITION_LENGTH = 200
# 9 Punkte (4 Stufen) mit katalysiertem Weg und vollen Texten: 99.412 Zeichen; 13 Punkte: 122.926.
MAX_ENERGY_POINTS = 9
# Ergebnisdeckel je Aufruf (ganzes CallToolResult, ASCII-maskiertes JSON wie tests/test_result_size.py):
# Desktop zeigt ab rund 150.000 Zeichen kein Panel, und ohne Plattencache gibt es kein Nachladen.
# Was darüber läge, wird abgelehnt, nie gekürzt. generate_molecule verkleinert vorher stufenweise
# und sichtbar (remote_budget.py), in beiden Betriebsarten.
MAX_RESULT_CHARS = 110_000
MAX_PKA_VALUES = 6  # EDTA hat sechs; lokal ohne Obergrenze


def _check_text(value: str | None, what: str, limit: int = MAX_TEXT_LENGTH) -> str:
    text = (value or "").strip()
    if len(text) > limit:
        raise ValueError(f"{what} is too long ({len(text)} chars; maximum is {limit}).")
    if any(ord(ch) < 32 for ch in text):
        raise ValueError(f"{what} contains invalid control characters.")
    return text


def _check_texts(values: list[str] | None, what: str, limit: int) -> list[str] | None:
    if values is None:
        return None
    return [_check_text(v, what, limit) for v in values]


def _check_pka_count(pka_values: list[float] | None) -> None:
    if pka_values and len(pka_values) > MAX_PKA_VALUES:
        raise ValueError(f"At most {MAX_PKA_VALUES} pKa values; got {len(pka_values)}.")


def _shown(text: str) -> str:
    """Eingabe für eine Fehlermeldung: kurz zitiert, ein langes SMILES nicht in voller Länge."""
    return f"'{text}'" if len(text) <= 60 else "The structure"


def _limited_resolver(max_heavy: int, budget: list[int] | None = None, *, bound_graph=False):
    """`resolve` mit den Grenzen dieses Servers: Länge, Proteine, Schweratome.

    `budget` (eine Liste mit einer Zahl) zählt die Schweratome über mehrere Aufrufe herunter —
    für Grenzen, die für die Summe aller Stoffe eines Aufrufs gelten.
    """

    def resolve_limited(text: str):
        cleaned, _ = _validate_text_input(text, "")
        try:
            resolved = resolve(cleaned)
        except NameResolutionError as exc:
            if exc.kind == "protein":
                raise _ProteinInput(
                    f"{_shown(cleaned)} is a protein or antibody. This server draws small molecules only."
                ) from exc
            raise
        heavy = resolved[1].GetNumHeavyAtoms()
        if budget is not None:
            budget[0] -= heavy
            if budget[0] < 0:
                raise ValueError(
                    f"The species have more than {max_heavy} heavy atoms in total; "
                    f"this tool is limited to {max_heavy}."
                )
        elif heavy > max_heavy:
            raise ValueError(
                f"{_shown(cleaned)} has {heavy} heavy atoms; this tool is limited to {max_heavy} heavy atoms."
            )
        # Isotopenwasserstoff und getrennte H-Fragmente zählen nicht als
        # Schweratome, müssen aber ebenfalls gezeichnet und verglichen werden.
        if bound_graph and resolved[1].GetNumAtoms() > max_heavy:
            raise ValueError(f"At most {max_heavy} explicit atoms per structure, including hydrogen.")
        return resolved

    return resolve_limited


def _remote(cls, payload):
    """Lokales Payload → Klasse dieses Servers (remote=True, ohne Dateien)."""
    return cls(**payload.model_dump(exclude={"files", "cdxml_path"}))


_PUBCHEM_3D_TIMEOUT = 3.0


def _matches_3d_identity(key: str, candidate) -> bool:
    """Nur bei offener Stereoangabe darf das Konformer eine Form festlegen."""
    from rdkit import Chem

    plain = Chem.RemoveHs(candidate)
    if "-UHFFFAOYSA-" in key:
        # Nur Stereo entfernen. Damit bleiben auch Isotopenverwechslungen,
        # abweichende Konnektivität und andere Protonierungsstufen erkennbar.
        Chem.RemoveStereochemistry(plain)
        plain.RemoveAllConformers()  # InChI würde die Konfiguration aus 3D erneut ableiten.
    return Chem.MolToInchiKey(plain) == key


def _bond_graph(mol) -> str:
    """Standard-InChI vereinigt teils Tautomere und neutrale mit zwitterionischen Formen."""
    from rdkit import Chem

    copy = Chem.Mol(mol)
    # Erst Stereo lösen, damit auch H an einer stereogenen Doppelbindung entfällt.
    Chem.RemoveStereochemistry(copy)
    return Chem.MolToSmiles(Chem.RemoveHs(copy))


def _pubchem_3d_mol(mol):
    """Fertiges 3D-Mol (mit H) aus PubChem über den InChIKey; None bei jedem Rückfallgrund.

    Sendet nie SMILES oder InChI nach außen. Prüft, dass der geladene Eintrag
    echte 3D-Koordinaten hat, zur angefragten Identität passt, die Atomzahl einhält
    und bei wasserstoffhaltigen Stoffen explizite Wasserstoffe mitbringt.
    """
    from rdkit import Chem

    from chempane.databases import pubchem_3d_sdf_by_inchikey

    deadline = time.monotonic() + _PUBCHEM_3D_TIMEOUT
    try:
        inchikey = Chem.MolToInchiKey(mol)
    except Exception:
        return None
    if not inchikey:
        return None
    sdf = pubchem_3d_sdf_by_inchikey(inchikey, timeout=deadline - time.monotonic())
    if not sdf:
        return None
    try:
        mol3d = Chem.MolFromMolBlock(sdf, removeHs=False, sanitize=True)
        if mol3d is None or mol3d.GetNumConformers() == 0:
            return None
        if not mol3d.GetConformer().Is3D():
            return None
        if mol3d.GetNumHeavyAtoms() > MAX_3D_HEAVY_ATOMS:
            return None
        if any(a.GetTotalNumHs() > 0 for a in mol.GetAtoms()) and not any(
            a.GetAtomicNum() == 1 for a in mol3d.GetAtoms()
        ):
            return None
        if not _matches_3d_identity(inchikey, mol3d) or _bond_graph(mol) != _bond_graph(mol3d):
            return None
        return mol3d if time.monotonic() < deadline else None
    except Exception:
        return None


# Nur fertige Geometrien ohne Anzeigenamen. Getippte Eingaben dürfen auch
# bei warmem Speicher nie den PubChem-Weg eines Stoffnamens verwenden.
_CONFORMER_LIMIT = 64
_CONFORMER_TTL = 300
_CONFORMERS: dict[tuple[bool, str, str], tuple[float, Molecule3DPayload]] = {}
_CONFORMER_LOCK = threading.Lock()


def _purge_conformers():
    with _CONFORMER_LOCK:
        now = time.monotonic()
        for key, (expires, _) in list(_CONFORMERS.items()):
            if expires <= now:
                del _CONFORMERS[key]


def _has_open_stereo(mol):
    from rdkit import Chem

    # Legt ein Käfig alles fest (Cuban, Adamantan), ist nichts offen, obwohl
    # RDKit die Brückenköpfe nennt.
    if stereo_fixed_by_cage(mol):
        return False
    # Terminales =NH in Amidinen/Guanidinen: RDKit meldet auch hier eine
    # offene C=N-Konfiguration. Nur diese Bindung ausnehmen, weder Oxime
    # noch N-substituierte Imine oder weitere Stereozentren (z. B. Arginin).
    amidine = Chem.MolFromSmarts("[CX3](-[NX3])=[NX2H1+0]")
    skip = {mol.GetBondBetweenAtoms(c, n).GetIdx() for c, _, n in mol.GetSubstructMatches(amidine)}
    return any(
        item.specified == Chem.StereoSpecified.Unspecified
        and not (item.type == Chem.StereoType.Bond_Double and item.centeredOn in skip)
        for item in Chem.FindPotentialStereo(mol)
    )


# Von vier HTTP-Plätzen bleibt einer für andere Werkzeuge frei. Zwei
# Wartende reichen für drei parallele Vergleiche. Auch beim Wechsel vom
# Werkzeug zur CPU gilt dieselbe Frist, kein zweites Wartefenster.
_HEAVY_CALLS = threading.BoundedSemaphore(3)
_WAITERS = threading.BoundedSemaphore(2)
_SLOT_DEADLINE: ContextVar[float | None] = ContextVar("slot_deadline", default=None)
_3D_SLOT = threading.Lock()
_CPU_SLOT = threading.Lock()


@contextmanager
def _short_wait(slot, message):
    if not slot.acquire(blocking=False):
        if not _WAITERS.acquire(blocking=False):
            raise ToolError(message)
        try:
            deadline = _SLOT_DEADLINE.get()
            remaining = 3.0 if deadline is None else max(0.0, deadline - time.monotonic())
            if not slot.acquire(timeout=remaining):
                raise ToolError(message)
        finally:
            _WAITERS.release()
    try:
        yield
    finally:
        slot.release()


@contextmanager
def _heavy_call(message):
    if not _HEAVY_CALLS.acquire(blocking=False):
        raise ToolError(message)
    try:
        yield
    finally:
        _HEAVY_CALLS.release()


@contextmanager
def _slot_wait(slot, message, seconds=3.0):
    token = _SLOT_DEADLINE.set(time.monotonic() + seconds)
    try:
        with _short_wait(slot, message):
            yield
    finally:
        _SLOT_DEADLINE.reset(token)


@contextmanager
def _tool_slot(slot, message, seconds=3.0):
    with _heavy_call(message), _slot_wait(slot, message, seconds):
        yield


# Derselbe Schlüssel wie beim HTTP-Limit, nur als prozesslokaler Hash.
# Der stateless MCP-Task und sein Worker erben den Kontext der Anfrage.
_EMBED_NETWORK: ContextVar[int | None] = ContextVar("embed_network", default=None)
_MAX_ACCOUNTS = 4096


@dataclass
class _Credit:
    capacity: float
    per_minute: float
    spent: float = 0.0
    last: float = 0.0

    def outstanding(self, now):
        return max(0.0, self.spent - (now - self.last) * self.per_minute / 60)

    def check(self, now, reason):
        self.spent = self.outstanding(now)
        self.last = now
        if self.spent >= self.capacity:
            seconds = int((self.spent - self.capacity) * 60 / self.per_minute) + 1
            raise ToolError(f"3D, comparison and protein rendering: {reason}. Please retry in about {seconds} seconds.")


@dataclass
class _EmbeddingBudget:
    """Nur unter _CPU_SLOT. Auch Fehlversuche verbrauchen CPU."""

    accounts: dict[int | None, _Credit] = field(default_factory=dict)
    # https://fly.io/docs/machines/cpu-performance/ — shared-cpu-1x nach Burst:
    # 5 ms je 80 ms. Lokale cgroup mit dieser Quote unter Dauerlast:
    # 1,874 CPU-s in 30 s, 375/375 Perioden gedrosselt. Von 3,75 CPU-s/min
    # bleiben bei 2 für neue Einbettungen rechnerisch 1,75 für den
    # Rest. Puffer 16 s: selbst nach beiden RDKit-Fristen (10 + 5 s) bleibt
    # noch Platz für den nächsten Anschluss. Kein Warten auf freie Kapazität.
    emergency: _Credit = field(default_factory=lambda: _Credit(16, 2))

    def purge(self, now):
        self.accounts = {k: v for k, v in self.accounts.items() if v.outstanding(now) > 0}

    def embed(self, mol):
        from chempane.structure3d import embed_3d

        with self.charge():
            return embed_3d(mol, timeout_s=EMBED_TIMEOUT_S, fallback_timeout_s=EMBED_FALLBACK_TIMEOUT_S)

    @contextmanager
    def charge(self):
        with _short_wait(_CPU_SLOT, "3D, comparison and protein rendering are busy. Please retry shortly."):
            with self._account():
                yield

    @contextmanager
    def _account(self):
        from chempane.image_export import SEARCH_CPU

        now = time.monotonic()
        self.purge(now)
        key = _EMBED_NETWORK.get()
        account = self.accounts.get(key)
        if account is None:
            if len(self.accounts) >= _MAX_ACCOUNTS:
                raise ToolError("3D, comparison and protein rendering accounting is at capacity. Please retry later.")
            account = _Credit(1, 1)
        account.check(now, "your network has used its CPU credit")
        self.emergency.check(now, "server-wide CPU limit reached")
        self.accounts[key] = account
        # Der Suchprozess meldet die eigene CPU-Zeit inklusive Kaltstart.
        token = SEARCH_CPU.set(0.0)
        start = time.thread_time()
        try:
            yield
        finally:
            elapsed = time.thread_time() - start + SEARCH_CPU.get()
            SEARCH_CPU.reset(token)
            account.spent += elapsed
            self.emergency.spent += elapsed


_EMBED_BUDGET = _EmbeddingBudget()


def _conformer(mol, typed: bool) -> Molecule3DPayload:
    from rdkit import Chem

    # Der Standard-InChIKey allein vereinigt u. a. Tautomere.
    try:
        key = (typed, Chem.MolToInchiKey(mol), Chem.MolToSmiles(mol))
    except Exception:
        key = None
    _purge_conformers()
    if key:
        with _CONFORMER_LOCK:
            if key in _CONFORMERS:
                return _CONFORMERS[key][1]

    # Netzwerk und Einbettung halten keine Cache-Sperre.
    mol3d = None if typed else _pubchem_3d_mol(mol)
    source = "PubChem 3D" if mol3d is not None else "RDKit 3D"
    if mol3d is None:
        mol3d = _EMBED_BUDGET.embed(mol)
    payload = _conformer_payload("", mol3d)
    payload.subtitle = f"{source} · Computed conformer"
    if _has_open_stereo(mol):
        payload.subtitle += " · Stereo unspecified, one possible form shown"
    if key:
        with _CONFORMER_LOCK:
            if key not in _CONFORMERS and len(_CONFORMERS) >= _CONFORMER_LIMIT:
                del _CONFORMERS[next(iter(_CONFORMERS))]
            _CONFORMERS[key] = (time.monotonic() + _CONFORMER_TTL, payload)
    return payload


def remote_generate_3d(name_or_smiles: str, label: str = "") -> RemoteMolecule3DPayload:
    """Generate a 3D conformer of one compound, shown as a rotatable ball-and-stick model.

    For names, tries a computed PubChem conformer by InChIKey. For typed
    structures or a missing match, uses RDKit on the server. Returns atoms and
    bonds with explicit hydrogens. Read-only: writes no files.

    Input is an English or IUPAC compound name or a SMILES string; a name in another
    language belongs in `label`. Small molecules only, up to 80 heavy atoms; the
    embedding stops after 15 seconds.

    Args:
        name_or_smiles: English/IUPAC compound name or SMILES string (max 500 chars).
        label: Optional display name (max 120 chars).
    """
    with _tool_slot(_3D_SLOT, "The 3D slot is busy. Please retry shortly.", seconds=1.5):
        clean_label = _check_text(label, "Label")
        resolved = _limited_resolver(MAX_3D_HEAVY_ATOMS)(name_or_smiles)
        _, mol = resolved
        payload = _conformer(mol, typed=getattr(resolved, "user_structure", True))
        result = _remote(RemoteMolecule3DPayload, payload)
        result.name = clean_label or _shown_name(name_or_smiles.strip())
        return result


# Pro Prozess höchstens eine Gerüstsuche und eine Schrittfolge. Die
# Namenssuche zählt mit, damit auch langsame Dienste Plätze frei lassen.
_COMPARE_SLOT = threading.Lock()
_MECHANISM_SLOT = threading.Lock()
_MAX_COMPARE = 60
_MAX_MECHANISM = 30
# Die optionale Vorschau bleibt auf kleine Moleküle beschränkt. Keine
# weitere Zeichnung nach 50 ms starten, auch wenn noch Partner passen.
_PREVIEW_ATOMS = 11
_PREVIEW_SECONDS = 0.050


def _pair_inputs(values: list[str]) -> list[str]:
    """Beide Felder vor der ersten Namenssuche lokal prüfen."""
    if len(values) != 2:
        raise ValueError("Provide exactly two structures.")
    pair = [_validate_text_input(v, "")[0] for v in values]
    for text in pair:
        if parse_smiles_input(text) is None:
            notation = structure_notation(text)
            if notation and (notation[0] == "SMILES" or notation[1] is None):
                raise ValueError("Enter each structure alone. Keep any label separate from the structure.")
    return pair


def remote_compare_molecules(
    structures: list[str], labels: list[str] | None = None, title: str = "",
) -> RemotePlotPayload:
    """Compare two molecular structures side by side and highlight differences.

    Highlights show connectivity and bond-order changes. Check stereochemistry
    separately. For two cyclic structures, ring bonds match only ring bonds.
    The scaffold search on the server times out after one second and returns no partial
    comparison. The result must be under 110,000 characters. Read-only, no files.

    Args:
        structures: Exactly two English/IUPAC names or SMILES, up to 500 characters
            and 60 explicit atoms each, including explicit hydrogen.
        labels: Optional pair of display labels, up to 40 characters each.
        title: Optional heading, up to 120 characters.
    """
    busy = "Structure comparison is busy. Please retry shortly."
    with _heavy_call(busy):
        if labels is not None and len(labels) != 2:
            raise ValueError("Provide one label per structure.")
        pair = _pair_inputs(structures)
        labels = _check_texts(labels, "label", 40)
        title = _check_text(title, "Title")
        resolve_one = _limited_resolver(_MAX_COMPARE, bound_graph=True)
        resolved = {name: resolve_one(name) for name in dict.fromkeys(pair)}
        # Erst nachschlagen, dann den Platz belegen: eine langsame Quelle hält sonst andere Vergleiche auf.
        with _slot_wait(_COMPARE_SLOT, busy), _EMBED_BUDGET.charge():
            payload, *_ = _comparison_figure(
                pair, labels, title, resolve_fn=resolved.__getitem__, mcs_timeout=1,
            )
            payload.svg = remote_budget.compact_svg(payload.svg)
            return _remote(RemotePlotPayload, payload)


def remote_generate_mechanism(
    reaction_type: Literal["sn2", "sn1", "e2", "e1", "addition_hx", "fischer_ester", "ester_hydrolysis_base"],
    substrates: list[str],
    current_step: int = 0,
) -> RemoteMechanismPayload:
    """Draw the steps of a reaction mechanism with curved arrows for two substrates.

    Built on the server for the supplied pair. The complete result must be
    under 110,000 characters. Unsupported pairs are refused. Read-only, no files.

    Args:
        reaction_type: sn2 or sn1 substitution, e2 or e1 elimination, addition_hx
            (alkene plus HCl, HBr or HI), fischer_ester (acid plus alcohol) or
            ester_hydrolysis_base (alkyl ester plus hydroxide).
        substrates: Exactly two English/IUPAC names or SMILES, at most 500 characters
            each and 30 heavy atoms in total (up to 30 explicit atoms per
            structure). For substitution and elimination, give the alkyl halide
            and its partner. SN2 accepts hydroxide, cyanide, iodide, bromide,
            alkoxide, phenoxide, azide, thiolate or hydrosulfide.
        current_step: 0 for the overview or a step number starting at 1.
    """
    with _tool_slot(_MECHANISM_SLOT, "Mechanism drawing is busy. Please retry shortly."):
        return _hosted_steps(reaction_type, _pair_inputs(substrates), current_step)


def _hosted_steps(reaction_type, pair, current_step):
    payload = _mechanism_figure(
        reaction_type, pair, current_step,
        resolve_fn=_limited_resolver(_MAX_MECHANISM, [_MAX_MECHANISM], bound_graph=True), hosted=True,
    )
    for step in payload.steps:
        step.svg = remote_budget.compact_svg(step.svg)
    return _remote(RemoteMechanismPayload, payload)


def _hosted_follow_ups(smiles: str, tools) -> list[str]:
    from chempane.mechanism_substrate import FOLLOW_UP_PARTNERS

    mol = parse_smiles_input(smiles)
    if mol is None or mol.GetNumAtoms() > _PREVIEW_ATOMS:
        return []
    # Die Schrittzahl allein genügt nicht: selbst bei gleicher Kettenlänge
    # entscheidet die konkrete Zeichnung, ob beide JSON-Kopien Platz haben.
    available = []
    deadline = time.monotonic() + _PREVIEW_SECONDS
    for key in _follow_up_mechanisms(smiles):
        if time.monotonic() >= deadline:
            break
        family, partner, first = FOLLOW_UP_PARTNERS[key]
        pair = [partner, smiles] if first else [smiles, partner]
        try:
            steps = _hosted_steps(family, pair, 0)
        except ValueError:
            continue
        steps.remoteTools = list(tools)
        for step in steps.steps:
            step.svg = mechanism_arrows.strip(step.svg)  # fiele weg, bevor der Server ablehnt
        if remote_budget.wire_size(steps.model_dump(mode="json", by_alias=True)) < MAX_RESULT_CHARS:
            available.append(key)
    return available


def remote_generate_reaction(
    reactants: list[str],
    products: list[str],
    conditions: str = "",
    name: str = "",
    abbreviate_groups: bool = False,
    render_style: str = "",
    arrow: Literal["forward", "equilibrium", "retro"] = "forward",
    conditions_below: str = "",
    coefficients: list[int] | None = None,
) -> RemoteReactionPayload:
    """Draw a reaction scheme (reactants → products) in the interactive panel.

    Draws each species on the server with RDKit, the arrow with conditions above
    and below it, checks the atom and charge balance of the equation as drawn and
    gives the atom economy for the first product.
    Read-only: writes no files.

    Reactants and products are English or IUPAC names or SMILES strings. At most
    6 species with 60 heavy atoms in total. A drawing too large to display
    (over 110,000 characters) is refused, not shortened.

    Args:
        reactants: English/IUPAC reactant names or SMILES (max 500 chars each).
        products: English/IUPAC product names or SMILES (max 500 chars each).
        conditions: Text above the arrow, e.g. "H2SO4, 0-5 °C" (max 200 chars).
        name: Optional display name (max 120 chars).
        abbreviate_groups: True draws common substituents as labels (Ph, OAc, tBu).
        render_style: "", "compact", "presentation" or "grayscale".
        arrow: "forward" (→), "equilibrium" (⇌) or "retro" (⇒).
        conditions_below: Text under the arrow, e.g. "reflux, 2 h" (max 200 chars).
        coefficients: One whole number per species, reactants then products.
    """
    total = len(reactants or []) + len(products or [])
    if total > MAX_REACTION_SPECIES:
        raise ValueError(f"At most {MAX_REACTION_SPECIES} species per reaction; got {total}.")
    conditions = _check_text(conditions, "conditions", MAX_CONDITION_LENGTH)
    conditions_below = _check_text(conditions_below, "conditions_below", MAX_CONDITION_LENGTH)
    name = _check_text(name, "Name")
    budget = [MAX_REACTION_HEAVY_ATOMS]
    payload, _ = _reaction_scheme(
        reactants, products, conditions, name, abbreviate_groups, render_style,
        arrow, conditions_below, coefficients,
        resolve_fn=_limited_resolver(MAX_REACTION_HEAVY_ATOMS, budget),
    )
    return _remote(RemoteReactionPayload, payload)


def remote_generate_energy_profile(
    energies: list[float] | None = None,
    labels: list[str] | None = None,
    template: EnergyTemplate | None = None,
    catalyzed_energies: list[float] | None = None,
    quantity: EnergyQuantity = "E",
    unit: str = "kJ/mol",
    title: str = "",
) -> RemotePlotPayload:
    """Draw a reaction's energy profile: energy against the reaction coordinate.

    Reactants, transition states (‡) and intermediates joined by a smooth curve,
    with each step's activation energy and the overall change as labelled arrows;
    names the rate-determining step. Optionally a catalyzed path next to the
    uncatalyzed one. Drawn on the server; read-only, writes no files.

    Give either `energies` (the stationary points in order, reactants first and
    products last, maxima and minima alternating; at most 9 points) or a
    `template` for a schematic textbook shape without numbers.

    Args:
        energies: Relative energy of each stationary point, in order.
        labels: One name per point (max 40 chars each); default Reactants, TS1, I1, …, Products.
        template: "exothermic", "endothermic", "sn1_e1", "sn2_e2" or "catalysis".
        catalyzed_energies: A catalyzed path with the same first and last value.
        quantity: "E" potential energy, "H" enthalpy or "G" Gibbs energy.
        unit: Energy unit of the values (max 40 chars).
        title: Display name (max 120 chars).
    """
    for values, what in ((energies, "energies"), (catalyzed_energies, "catalyzed_energies")):
        if values is not None and len(values) > MAX_ENERGY_POINTS:
            raise ValueError(f"{what}: at most {MAX_ENERGY_POINTS} points; got {len(values)}.")
    labels = _check_texts(labels, "Point label", MAX_SHORT_TEXT)
    if labels is not None and len(labels) > MAX_ENERGY_POINTS:
        raise ValueError(f"labels: at most {MAX_ENERGY_POINTS} names; got {len(labels)}.")
    unit = _check_text(unit, "unit", MAX_SHORT_TEXT)
    title = _check_text(title, "Title")
    payload, _ = _energy_profile_figure(energies, labels, template, catalyzed_energies, quantity, unit, title)
    return _remote(RemotePlotPayload, payload)


def remote_generate_titration_curve(
    substance: str,
    pka_values: list[float],
    c_acid: float,
    v_acid_ml: float,
    c_titrant: float,
    indicator: dict | None = None,
) -> RemoteCurvePayload:
    """Draw a titration curve: weak (or polyprotic) acid against a strong base.

    Computes pH against titrant volume from the exact charge balance on the server
    and marks the equivalence points, the buffer points (pH = pKa at
    half-equivalence) and optionally an indicator's transition range. Read-only:
    writes no files. The pKa values and concentrations are supplied by the caller.

    Args:
        substance: Display name, e.g. "Acetic acid with NaOH" (max 120 chars).
        pka_values: pKa per protolysis step, ascending (1-6 values).
        c_acid: Acid concentration in mol/L.
        v_acid_ml: Initial acid volume in mL.
        c_titrant: Titrant (strong base) concentration in mol/L.
        indicator: Optional {"name": "...", "ph_range": [low, high]} (name max 40 chars).
    """
    substance = _check_text(substance, "substance")
    _check_pka_count(pka_values)
    if indicator:
        name = _check_text(str(indicator.get("name") or ""), "Indicator name", MAX_SHORT_TEXT)
        if set(indicator) - {"name", "ph_range"}:
            raise ValueError('indicator takes only "name" and "ph_range".')
        if "name" in indicator:
            indicator = {**indicator, "name": name}
    payload, _ = _titration_figure(substance, pka_values, c_acid, v_acid_ml, c_titrant, indicator)
    return _remote(RemoteCurvePayload, payload)


def remote_generate_species_distribution(
    substance: str,
    pka_values: list[float],
    labels: list[str] | None = None,
) -> RemoteCurvePayload:
    """Draw the species distribution of an acid over pH (Henderson-Hasselbalch).

    Plots the fraction α of every protonation species against pH with the pKa
    values marked, computed on the server. Read-only: writes no files. The pKa
    values are supplied by the caller.

    Args:
        substance: Display name, e.g. "Phosphoric acid" (max 120 chars).
        pka_values: pKa per protolysis step, ascending (1-6 values).
        labels: Optional species labels, most protonated first
            (len = len(pka_values) + 1, max 40 chars each).
    """
    substance = _check_text(substance, "substance")
    _check_pka_count(pka_values)
    labels = _check_texts(labels, "Species label", MAX_SHORT_TEXT)
    if labels is not None and len(labels) > MAX_PKA_VALUES + 1:
        raise ValueError(f"At most {MAX_PKA_VALUES + 1} species labels; got {len(labels)}.")
    payload = _species_figure(substance, pka_values, labels)
    return _remote(RemoteCurvePayload, payload)


def remote_predict_spectrum(
    topic: SpectroTopic,
    structure: str = "",
    wavenumber: float = 0.0,
) -> CalculationPayload:
    """Say what an IR or ¹H NMR spectrum of a structure should show, or assign a measured IR band.

    - "ir_bands": expected IR bands for `structure`, with range, intensity and band
      shape, high wavenumber first.
    - "assign_wavenumber": which groups absorb at `wavenumber` (cm⁻¹), best match first.
    - "nmr_signals": number of ¹H signals of `structure` and their integral ratio.

    Deterministic and computed on the server: bands come from a curated table
    matched to the structure, signals from the topological equivalence of the
    protons. It does not predict chemical shifts in ppm.

    Args:
        topic: "ir_bands", "assign_wavenumber" or "nmr_signals".
        structure: English/IUPAC name or SMILES (max 500 chars, 200 heavy atoms).
        wavenumber: Measured band position in cm⁻¹ ("assign_wavenumber").
    """
    return _spectrum_prediction(
        topic, structure, wavenumber, resolve_fn=_limited_resolver(MAX_HEAVY_ATOMS)
    )


def remote_calculate_ph(
    topic: PhTopic,
    concentration: float = 0.0,
    pka: float | None = None,
    pkb: float | None = None,
    pka_values: list[float] | None = None,
    acid_concentration: float = 0.0,
    base_concentration: float = 0.0,
    target_ph: float | None = None,
    total_concentration: float = 0.0,
    volume_ml: float = 0.0,
    acid_molar_mass: float = 0.0,
    base_molar_mass: float = 0.0,
    drug_type: Literal["acid", "base"] = "acid",
) -> CalculationPayload:
    """Calculate pH, buffer composition and buffer recipes, with the working.

    Solves the exact charge balance on the server and puts the textbook
    approximation next to it; where the two disagree, the answer says so. The pKa
    values are supplied by the caller.

    Topics and their inputs:
    - "weak_acid": concentration and pka (or pka_values, up to 6, for a polyprotic acid).
    - "weak_base": concentration and pkb, or pka of the conjugate acid.
    - "strong_acid" / "strong_base": concentration (includes water autoprotolysis).
    - "buffer": acid_concentration, base_concentration, pka.
    - "buffer_recipe": target_ph, pka, total_concentration, volume_ml; molar masses
      turn moles into masses.
    - "ionisation": pka, target_ph, drug_type "acid" or "base".

    Args:
        topic: Which case to solve.
        concentration: Concentration in mol/L.
        pka: pKa of the acid, or of the conjugate acid of a base.
        pkb: pKb of the base.
        pka_values: All pKa values of a polyprotic acid, in order.
        acid_concentration: [HA] in mol/L.
        base_concentration: [A⁻] in mol/L.
        target_ph: Wanted pH ("buffer_recipe") or medium pH ("ionisation").
        total_concentration: [HA] + [A⁻] in mol/L.
        volume_ml: Buffer volume in mL.
        acid_molar_mass: Acid component, g/mol.
        base_molar_mass: Base component, g/mol.
        drug_type: "acid" or "base" ("ionisation").
    """
    _check_pka_count(pka_values)
    return calculate_ph(
        topic,
        concentration=concentration,
        pka=pka,
        pkb=pkb,
        pka_values=pka_values,
        acid_concentration=acid_concentration,
        base_concentration=base_concentration,
        target_ph=target_ph,
        total_concentration=total_concentration,
        volume_ml=volume_ml,
        acid_molar_mass=acid_molar_mass,
        base_molar_mass=base_molar_mass,
        drug_type=drug_type,
    )


# --- Laborgrafik und Rechnen (seit 12.12.2026): nur Zahlen und kurze Texte, kein Netz -----------
# Grenzen aus Messungen mit breiten, verschiedenen Glyphen (tests/test_remote_tools.py, GROESSTE):
# matplotlib zeichnet jede Glyphe einzeln, die Größe folgt also Zahl und Vielfalt der Zeichen.
# 20 Peaks mit 40 breiten Zeichen je Beschriftung: ¹³C-NMR 95.114 Zeichen; 25 Peaks: 111.167 (12.12.2026).
MAX_SPECTRUM_PEAKS = 20
MAX_TLC_LANES = 6
MAX_TLC_SPOTS = 12  # über alle Bahnen
MAX_TLC_LABEL = 20  # Bahn- und Fleckname: steht bis zu zwölfmal auf der Platte
MAX_CALIBRATION_POINTS = 20  # Standards und Proben je
MAX_SERIES = 20  # Einwaagen, Messwerte, Referenztitrationen
MAX_YIELD_REACTANTS = 6


def _check_series(values: list | None, what: str, limit: int = MAX_SERIES) -> None:
    if values is not None and len(values) > limit:
        raise ValueError(f"{what}: at most {limit} values; got {len(values)}.")


def remote_generate_spectrum(
    spectrum_type: str,
    peaks: list[SpectrumPeak],
    title: str = "",
) -> RemoteSpectrumPayload:
    """Draw a schematic spectrum from a peak list in the interactive panel.

    IR, NIR, Raman, UV/Vis, fluorescence, ORD, CD, ¹H/¹³C NMR or mass spectrum,
    drawn on the server from exactly the peaks it is given; it predicts nothing.
    Axis conventions follow the type (IR: inverted wavenumber axis with
    transmission dips; NMR: ppm right to left; MS: bars; ORD/CD: signed curve).
    Read-only: writes no files. The peak positions are supplied by the caller.

    Not this tool for: working out which bands a structure should show, or what
    a measured wavenumber belongs to — that answer is a list of bands, not a
    drawing; nor for the structure formula itself.

    At most 20 peaks, labels up to 40 characters.

    Args:
        spectrum_type: "ir", "nir", "raman", "uv_vis", "fluorescence", "ord",
            "cd", "nmr_1h", "nmr_13c" or "ms".
        peaks: position in the type's unit (cm⁻¹, nm, ppm or m/z), intensity
            (relative; negative only for ord/cd), optional width (half-width in
            x units) and label (e.g. "C=O").
        title: Display name (max 120 chars).
    """
    if len(peaks or []) > MAX_SPECTRUM_PEAKS:
        raise ValueError(f"At most {MAX_SPECTRUM_PEAKS} peaks; got {len(peaks)}.")
    # Die Fehlermeldung bei unbekanntem Typ zitiert die Eingabe: kurz halten.
    spectrum_type = _check_text(spectrum_type, "spectrum_type", 20)
    title = _check_text(title, "Title")
    checked = [SpectrumPeak.model_validate(p) for p in peaks or []]
    for peak in checked:
        peak.label = _check_text(peak.label, "Peak label", MAX_SHORT_TEXT)
    payload, _ = _spectrum_figure(spectrum_type, checked, title)
    return _remote(RemoteSpectrumPayload, payload)


def remote_generate_tlc(
    lanes: list[TlcLane],
    title: str = "",
    solvent: str = "",
    detection: str = "",
) -> RemoteTlcPayload:
    """Draw a thin-layer chromatography (TLC) plate sketch from Rf values.

    The plate reads from the bottom: start line at Rf 0, solvent front at Rf 1.
    One lane is one application point with its own caption; a co-spot lane
    simply carries two spots. Every spot is annotated with its Rf value.
    Drawn on the server from exactly the values given; read-only, writes no
    files.

    Not this tool for: the reaction scheme of the reaction being monitored, or a
    spectrum.

    At most 6 lanes and 12 spots in total; lane names and spot labels up to
    20 characters.

    Args:
        lanes: Lanes from left to right, e.g. [{"name": "Educt", "spots":
            [{"rf": 0.30, "label": "acid"}]}, {"name": "Co-spot", "spots":
            [{"rf": 0.30}, {"rf": 0.65}]}]. rf lies between 0 and 1;
            intensity (0-1, default 1) draws a faint spot fainter; color
            (optional) draws it in the color seen on the plate or after
            staining, e.g. "yellow", "blue-green", "purple".
        title: Display name (max 120 chars).
        solvent: Mobile phase, e.g. "Toluene/ethyl acetate 8:2" (max 40 chars).
        detection: How spots were made visible, e.g. "UV 254 nm" (max 40 chars).
    """
    checked = [TlcLane.model_validate(lane) for lane in lanes or []]
    if len(checked) > MAX_TLC_LANES:
        raise ValueError(f"At most {MAX_TLC_LANES} lanes; got {len(checked)}.")
    spots = sum(len(lane.spots) for lane in checked)
    if spots > MAX_TLC_SPOTS:
        raise ValueError(f"At most {MAX_TLC_SPOTS} spots in total; got {spots}.")
    for lane in checked:
        lane.name = _check_text(lane.name, "Lane name", MAX_TLC_LABEL)
        for spot in lane.spots:
            spot.label = _check_text(spot.label, "Spot label", MAX_TLC_LABEL)
    title = _check_text(title, "Title")
    solvent = _check_text(solvent, "solvent", MAX_SHORT_TEXT)
    detection = _check_text(detection, "detection", MAX_SHORT_TEXT)
    payload, _ = _tlc_figure(checked, title, solvent, detection)
    return _remote(RemoteTlcPayload, payload)


def remote_generate_calibration_curve(
    concentrations: list[float],
    signals: list[float],
    unknown_signals: list[float] | None = None,
    substance: str = "",
    x_label: str = "Concentration",
    y_label: str = "Signal",
    through_origin: bool = False,
    assay: CalibrationAssay | None = None,
    diagnostics: bool = False,
    blank_signal: float = 0,
    standard_addition: StandardAddition | None = None,
) -> RemotePlotPayload:
    """Draw a calibration line and read unknown samples off it.

    Least squares on the server for measured standards, including HPLC/GC areas.
    External or internal standard, blank correction, standard addition.
    Reports R², extrapolation and ICH Q2 LOD/LOQ estimates where applicable.
    A reading outside the range or below estimated LOQ blocks assay content.

    Not this tool for: known titration factor, specific absorbance,
    single-point methods, mean response factors or instrument-specific optical readouts.

    Args:
        concentrations: Analyte concentrations, at least three points.
        signals: Paired raw signals. Subtract blank_signal from all readings.
        unknown_signals: Separate samples without preparation. Omit for assay.
        assay: Standard unit and samples (20 readings total). Group repeats in
            readings. dilution_factors are final/aliquot ratios. stock_ml is
            original solution volume, sample_mg gives % and mg/g, tablets gives
            mg/tablet for whole tablets. For recovery give reference or both
            spike_added and unspiked in measured-solution units.
            For internal standard (IS) give assay.internal_standard concentrations,
            signals and optional IS blank, then is_concentration and paired
            is_readings per sample. Fits signal ratio vs concentration ratio.
        standard_addition: One sample, equal aliquots. concentrations are added
            levels at final volume including zero. Give unit, aliquot_ml, final_ml
            (one or per point) and optional prior dilution_factor. No assay,
            unknown_signals or through_origin.
        diagnostics: Residual plot and approximate 95% inverse intervals for
            ordinary samples (calibration only).
        through_origin: Only with a known zero intercept.
        x_label: Leave at default with assay or standard addition.
    """
    _check_series(concentrations, "concentrations", MAX_CALIBRATION_POINTS)
    _check_series(signals, "signals", MAX_CALIBRATION_POINTS)
    _check_series(unknown_signals, "unknown_signals", MAX_CALIBRATION_POINTS)
    if standard_addition is not None:
        addition = StandardAddition.model_validate(standard_addition)
        if isinstance(addition.final_ml, list):
            _check_series(addition.final_ml, "final_ml", MAX_CALIBRATION_POINTS)
    substance = _check_text(substance, "substance")
    x_label = _check_text(x_label, "x_label", MAX_SHORT_TEXT)
    y_label = _check_text(y_label, "y_label", MAX_SHORT_TEXT)
    payload, _ = _calibration_figure(
        concentrations, signals, unknown_signals, substance, x_label, y_label, through_origin, assay, diagnostics,
        blank_signal, standard_addition,
    )
    return _remote(RemotePlotPayload, payload)


def remote_generate_pk_curve(
    dose_mg: float,
    vd_l: float,
    ke_per_h: float | None = None,
    half_life_h: float | None = None,
    clearance_l_per_h: float | None = None,
    ka_per_h: float | None = None,
    bioavailability: float = 1.0,
    tau_h: float | None = None,
    mec_mg_per_l: float | None = None,
    mtc_mg_per_l: float | None = None,
    drug: str = "",
) -> RemoteCurvePayload:
    """Draw plasma concentration over time for a dose (one-compartment model).

    A single dose, or repeated doses every tau_h hours with the build-up to
    steady state; oral when ka_per_h is given, otherwise an i.v. bolus. Minimal
    effective and toxic concentrations draw as a therapeutic window. Computed
    and drawn on the server; read-only, writes no files. The parameters are
    supplied by the caller: Vd plus one of ke, half-life or clearance.

    Not this tool for: the numbers with their working (half-life, Cmax, steady
    state, loading dose); this one draws the curve.

    Args:
        dose_mg: Dose in mg.
        vd_l: Volume of distribution in L.
        ke_per_h: Elimination rate constant in 1/h.
        half_life_h: Elimination half-life in h.
        clearance_l_per_h: Clearance in L/h.
        ka_per_h: Absorption rate constant in 1/h; leave empty for i.v.
        bioavailability: Fraction F absorbed (0-1), oral only.
        tau_h: Dosing interval in h for repeated doses.
        mec_mg_per_l: Minimal effective concentration in mg/L.
        mtc_mg_per_l: Minimal toxic concentration in mg/L.
        drug: Display name (max 120 chars).
    """
    drug = _check_text(drug, "drug")
    payload, _, _ = _pk_figure(
        dose_mg, vd_l, ke_per_h, half_life_h, clearance_l_per_h, ka_per_h,
        bioavailability, tau_h, mec_mg_per_l, mtc_mg_per_l, drug,
    )
    return _remote(RemoteCurvePayload, payload)


def remote_generate_dose_response(
    ec50: float,
    unit: str = "nM",
    emax: float = 100.0,
    hill: float = 1.0,
    antagonist_concentration: float | None = None,
    antagonist_kb: float | None = None,
    drug: str = "",
) -> RemoteCurvePayload:
    """Draw a dose-response curve of an agonist, optionally with a competitive antagonist.

    Response against the logarithm of the concentration (Hill equation) with
    EC50 marked. With an antagonist concentration and its KB the curve shifts
    parallel to the right by the dose ratio r = 1 + [B]/KB while Emax stays.
    Drawn on the server; read-only, writes no files. EC50, [B] and KB are
    supplied by the caller.

    Not this tool for: fractions of protonation species over pH, or a
    titration — those sigmoids sit on a pH axis, this one on a concentration
    axis.

    Args:
        ec50: Agonist concentration for the half-maximal response.
        unit: Concentration unit of all values, e.g. "nM" (max 40 chars).
        emax: Maximal response (100 means percent).
        hill: Hill coefficient (slope), 1 by default.
        antagonist_concentration: Competitive antagonist [B], same unit.
        antagonist_kb: Antagonist dissociation constant KB, same unit.
        drug: Display name (max 120 chars).
    """
    unit = _check_text(unit, "unit", MAX_SHORT_TEXT)
    drug = _check_text(drug, "drug")
    payload, _ = _dose_response_figure(ec50, unit, emax, hill, antagonist_concentration, antagonist_kb, drug)
    return _remote(RemoteCurvePayload, payload)


def remote_calculate_solution(
    topic: SolutionTopic,
    substance: str = "",
    concentration: float = 0.0,
    volume_ml: float = 0.0,
    mass_g: float = 0.0,
    molar_mass_g: float = 0.0,
    target: float = 0.0,
    stock_concentration: float = 0.0,
    stock_volume_ml: float = 0.0,
    final_concentration: float = 0.0,
    final_volume_ml: float = 0.0,
    high: float = 0.0,
    low: float = 0.0,
    total: float = 0.0,
    reactants: list[str] | None = None,
    reactant_masses_g: list[float] | None = None,
    coefficients: list[int] | None = None,
) -> CalculationPayload:
    """Do the bench maths before an experiment, with the full working shown.

    Computed on the server; every step comes back with formula, substituted
    numbers and result. Pick the `topic`:

    - "weigh_in": substance, concentration (mol/L), volume_ml → mass to weigh.
    - "concentration": substance, mass_g, volume_ml; `target` adds the deviation.
    - "dilution": C₁V₁ = C₂V₂ — give exactly three of stock_concentration,
      stock_volume_ml, final_concentration, final_volume_ml.
    - "mixing": mixing cross; high, low and target in the same unit, `total`
      scales the parts. Diluting with water is low=0.
    - "molar_mass": molar mass with element breakdown; handles hydrates.
    - "yield": limiting reactant, theoretical and percent yield; reactants
      (formulas) with reactant_masses_g, the product formula as `substance`,
      mass_g = product obtained, coefficients if not all 1.

    `substance` takes a chemical formula ("NaOH", "CuSO4·5H2O"), not a trivial
    name; without a clean formula pass `molar_mass_g`.

    Not this tool for: a content determination from titration or photometry,
    or pH and buffers.

    Args:
        topic: Which calculation to run.
        substance: Formula (max 120 chars); the product for "yield".
        concentration: Wanted concentration, mol/L ("weigh_in").
        volume_ml: Volume being prepared, mL.
        mass_g: Mass weighed or obtained, g.
        molar_mass_g: Molar mass in g/mol if there is no usable formula.
        target: Target concentration or content.
        reactants: Reactant formulas ("yield", at most 6).
        reactant_masses_g: Reactant masses in g, same order.
        coefficients: Reactants in order, then the product ("yield").
    """
    substance = _check_text(substance, "substance")
    _check_series(reactants, "reactants", MAX_YIELD_REACTANTS)
    _check_series(reactant_masses_g, "reactant_masses_g", MAX_YIELD_REACTANTS)
    _check_series(coefficients, "coefficients", MAX_YIELD_REACTANTS + 1)
    reactants = _check_texts(reactants, "Reactant formula", MAX_TEXT_LENGTH)
    return calculate_solution(
        topic,
        substance=substance,
        concentration=concentration,
        volume_ml=volume_ml,
        mass_g=mass_g,
        molar_mass_g=molar_mass_g,
        target=target,
        stock_concentration=stock_concentration,
        stock_volume_ml=stock_volume_ml,
        final_concentration=final_concentration,
        final_volume_ml=final_volume_ml,
        high=high,
        low=low,
        total=total,
        reactants=reactants,
        reactant_masses_g=reactant_masses_g,
        coefficients=coefficients,
    )


def remote_calculate_lab(analysis: LabRequest) -> CalculationPayload:
    """Analyze quantitative lab measurements on the server with formulas and units.

    Select analysis.method. Enter measured values in the units of its fields.
    Stoichiometric direct or back titration, standardization, gravimetry,
    ash, drying loss, Kjeldahl, water hardness and alkalinity. UV/Vis molar
    absorptivity and mixtures, qNMR, polarimetry, Nernst, ion-selective
    electrodes, coulometry, conductivity. HPLC or GC peak integration,
    area normalization, single-point external or internal standards,
    resolution, plate count and tailing. No file uploads.

    Fluorimetry, AAS, flame photometry, quantitative IR, derivative
    spectroscopy, HPLC/GC mean response factors, retention indices
    (Kováts or programmed GC) and system suitability with supplied limits.

    Also supports titration endpoints (first or second derivative, intersection, Gran),
    kinetics and Arrhenius fits, partition and extraction, solubility product,
    gas volumetry, calorimetry, colligative properties, density, pycnometry,
    viscosity, mass-balance purity, replicate statistics, t-tests, two-sided F-tests, Grubbs, control limits and
    uncertainty propagation.

    Not this tool for: calibration plots, generic regression, standard addition, monograph
    titration factors, specific absorbance A(1%,1cm) or Karl Fischer.
    """
    return calculate_lab(analysis)


def remote_calculate_content(
    method: ContentMethod,
    weights_mg: list[float],
    measurements: list[float],
    factor_mg_per_ml: float = 0.0,
    titer: float = 1.0,
    blank_ml: float = 0.0,
    a1_1cm: float = 0.0,
    path_length_cm: float = 1.0,
    dilution_factor: float = 1.0,
    flask_volume_ml: float = 0.0,
    reference_weights_mg: list[float] | None = None,
    reference_volumes_ml: list[float] | None = None,
    declared_content: float = 100.0,
    titrant_concentration: float = 0.0,
    titer_mg_per_ml: float = 0.0,
    known_acid_value: float = 0.0,
) -> CalculationPayload:
    """Calculate content with monograph factors or specific absorbance.
    Excludes molar absorptivity and stoichiometric titration.

    Computed on the server in protocol order: content per measurement → Grubbs
    outlier check → mean and spread → t-test against the declared content,
    each step with formula, substituted numbers and result.

    Methods:
    - "titration": weights_mg, measurements (mL), factor_mg_per_ml; a
      reference titration determines the titer first.
    - "photometry": weights_mg, measurements (absorbance), a1_1cm,
      flask_volume_ml, dilution_factor.
    - "acid_value" (mg KOH/g), "saponification_value" (mg KOH/g),
      "iodine_value" (g I₂/100 g): need titrant_concentration; for the two
      back titrations blank_ml is the reference reading.
    - "water_kf" (Karl Fischer, %): needs titer_mg_per_ml; blank_ml is the
      drift.

    weights_mg is in mg for every method. At most 20 measurements.

    Not this tool for: preparing or diluting a solution, drawing a titration
    curve, or quantifying against a measured series of standards.

    Args:
        method: One of the methods above.
        weights_mg: Weighed portions, mg, one per measurement.
        measurements: mL titrant or absorbance, order of weights_mg.
        factor_mg_per_ml: Titration factor from the monograph.
        titer: Titer of the volumetric solution; 1.0 if exact.
        blank_ml: Blank, mL (reference reading for back titrations).
        a1_1cm: Specific absorbance A(1%,1cm).
        path_length_cm: Cuvette path length, normally 1.
        dilution_factor: Dilution of the measured solution.
        flask_volume_ml: Volumetric flask, mL.
        reference_weights_mg, reference_volumes_ml: Reference titration (at most 20).
        declared_content: Declared content, %; the t-test uses it.
        titrant_concentration: mol/L, for fat characteristics.
        titer_mg_per_ml: Karl Fischer titer, mg water/mL.
        known_acid_value: Adds the ester value to saponification.
    """
    _check_series(weights_mg, "weights_mg")
    _check_series(measurements, "measurements")
    _check_series(reference_weights_mg, "reference_weights_mg")
    _check_series(reference_volumes_ml, "reference_volumes_ml")
    return calculate_content(
        method,
        weights_mg,
        measurements,
        factor_mg_per_ml=factor_mg_per_ml,
        titer=titer,
        blank_ml=blank_ml,
        a1_1cm=a1_1cm,
        path_length_cm=path_length_cm,
        dilution_factor=dilution_factor,
        flask_volume_ml=flask_volume_ml,
        reference_weights_mg=reference_weights_mg,
        reference_volumes_ml=reference_volumes_ml,
        declared_content=declared_content,
        titrant_concentration=titrant_concentration,
        titer_mg_per_ml=titer_mg_per_ml,
        known_acid_value=known_acid_value,
    )


def remote_calculate_pharmacokinetics(
    topic: PkTopic,
    dose_mg: float | None = None,
    bioavailability: float = 1.0,
    vd_l: float | None = None,
    ke_per_h: float | None = None,
    half_life_h: float | None = None,
    clearance_l_per_h: float | None = None,
    ka_per_h: float | None = None,
    tau_h: float | None = None,
    time_h: float | None = None,
    target_mg_per_l: float | None = None,
) -> CalculationPayload:
    """Calculate pharmacokinetics in a one-compartment model, with the working.

    Half-life, concentration over time, AUC, peak after an oral dose, steady
    state and loading dose, computed on the server. Give Vd plus any one of
    ke, half-life or clearance; the others follow, and values that contradict
    each other are named. The parameters are supplied by the caller.

    Topics:
    - "half_life": Vd plus ke, half_life_h or clearance_l_per_h.
    - "iv_bolus": dose_mg plus the above; time_h adds the concentration then.
    - "oral": as iv_bolus plus ka_per_h; gives tmax, Cmax and AUC (set
      bioavailability F below 1 if not fully absorbed).
    - "steady_state": dose_mg, tau_h plus the above; accumulation, average
      level, time to 90 % of steady state.
    - "loading_dose": target_mg_per_l plus the above; loading dose and
      maintenance rate.

    Not this tool for: drawing the concentration-time curve, preparing a
    solution, or pH and ionisation.

    Args:
        topic: Which case to solve.
        dose_mg: Dose in mg.
        bioavailability: Fraction F that reaches the circulation (0-1).
        vd_l: Volume of distribution in L.
        ke_per_h: Elimination rate constant in 1/h.
        half_life_h: Elimination half-life in h.
        clearance_l_per_h: Clearance in L/h.
        ka_per_h: Absorption rate constant in 1/h ("oral").
        tau_h: Dosing interval in h ("steady_state").
        time_h: Time after the dose in h.
        target_mg_per_l: Target plasma concentration in mg/L ("loading_dose").
    """
    return calculate_pharmacokinetics(
        topic,
        dose_mg=dose_mg,
        bioavailability=bioavailability,
        vd_l=vd_l,
        ke_per_h=ke_per_h,
        half_life_h=half_life_h,
        clearance_l_per_h=clearance_l_per_h,
        ka_per_h=ka_per_h,
        tau_h=tau_h,
        time_h=time_h,
        target_mg_per_l=target_mg_per_l,
    )


def _hints(online: bool, title: str) -> ToolAnnotations:
    return ToolAnnotations(
        title=title,
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=online,
    )


# Name → (Funktion, Titel, ruft resolve() auf einen Namen auf, Panel-Werkzeug).
class _ProteinInput(ValueError):
    pass


def _hosted_errors(fn, active):
    if "generate_protein_or_antibody" not in active:
        return _user_facing_errors(fn)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except _ProteinInput as exc:
            raise ValueError("This is a protein or antibody. Use generate_protein_or_antibody with its name.") from exc

    return _user_facing_errors(wrapper)


class RemoteProteinPayload(BaseModel):
    """Rotatable backbone trace with source identifier."""

    type: str = "protein"
    remote: bool = True
    remoteTools: list[str] = []
    name: str
    subtitle: str
    message: str
    protein: ProteinView


_PROTEIN_SLOT = threading.Lock()


def _protein_memory_busy() -> bool:
    if sys.platform != "linux":
        return False

    available = []
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            match line.split():
                case ["MemAvailable:", kb, "kB"]:
                    available.append(int(kb) * 1024)
                    break
    except (OSError, ValueError):
        pass

    # Auf Fly fehlt die cgroup-Grenze. Im Container zählt der kleinere Spielraum.
    root = Path("/sys/fs/cgroup")
    try:
        limit = int((root / "memory.max").read_text())
    except (OSError, ValueError):  # Auch „max“ bedeutet keine zusätzliche Grenze.
        pass
    else:
        try:
            used = int((root / "memory.current").read_text())
        except (OSError, ValueError):
            return True
        inactive = 0
        try:
            for line in (root / "memory.stat").read_text().splitlines():
                match line.split():
                    case ["inactive_file", size]:
                        inactive = int(size)
                        break
        except (OSError, ValueError):
            pass
        available.append(limit - max(0, used - inactive))

    # Rund 40 MiB Mehrbedarf mit vollem Cache, dazu Platz für parallele 2D-Aufrufe.
    return min(available, default=0) < 80 * 1024**2


# Schnittmenge der primären menschlichen UniProtKB/Swiss-Prot-Gensymbole
# (28.12.2026, 2–6 Zeichen) mit lokal lesbaren SMILES. So bleibt z. B. CCO privat.
_GENE_SMILES = frozenset("""
    BCCIP BOC BPI BSN CBS CCIN CCNC CCNF CCNI CCNO CCNP CCS CIC CINP CIPC CNBP CNP CP CPO CS
    FIBIN FIBP FOS FOSB FSBP FSCB IBSP ICOS INIP INS INSC IPP NBN NIN NONO NOSIP NPB NPPB NPPC
    NPS NSF OBSCN OSBP PC PCCB PCNP PIP PNN PNOC PNP PNPO PPBP PPCS PPIB PPIC PPIF PSPN SBSN
    SBSPON SCIN SCOC SI SNCB SNN SOBP SON SPIB SPIC SPN SPOP SSB SSPN SSPOP
""".split())


def _protein_input(name):
    from chempane import protein_catalog as catalog
    from chempane.protein_structure import _THREE_TO_ONE

    error = "Give a protein name, without a sequence, structure or label. Try human insulin."
    if any(not ch.isprintable() or unicodedata.category(ch).startswith("M") for ch in name):
        raise ValueError(error)
    name = _check_text(name, "Protein name", 120)
    if not name or re.search(r'[>:"|=]|\b(?:sequence|fasta)\b', name, re.I):
        raise ValueError(error)
    symbol = re.sub(r"(?i)^(?:human|homo sapiens) +| +(?:human|homo sapiens)$", "", name)
    if (re.search(r"(?i:\bpeptide)\s+[A-Z]{2,}\b", symbol)
            or re.search(r"\bpeptide\s+[a-z]+$", symbol, re.I)):
        raise ValueError(error)
    gene = "TP53" if symbol.casefold() == "p53" else symbol
    if catalog.curated_choice(name):
        return name, None
    if gene in _GENE_SMILES or gene in {"ATP5F1A", "ATP5F1B"}:
        return name, gene
    if structure_notation(name) or parse_smiles_input(symbol) is not None:
        raise ValueError(error)
    if re.search(r"\b[A-Z]{14}-[A-Z]{10}-[A-Z]\b", name, re.I):
        raise ValueError(error)

    # Ohne Namenswort können Leerzeichen und Bindestriche eine Kette aufteilen.
    words = symbol.split()
    named = any(len(word) >= 4 and re.search(r"[a-z]{2}", word) for word in words)
    residue = r"(?:" + "|".join(_THREE_TO_ONE) + r")"
    if re.search(rf"\b{residue}(?:[ ._-]*{residue})+\b", symbol, re.I):
        raise ValueError(error)
    for part in words if named else [*words, symbol]:
        compact = re.sub(r"[ ._-]", "", part)
        # Beim Großschreiben würde selbst „transferrin“ zur Peptidsequenz.
        if (re.fullmatch(r"[ACGTU]{4,}", compact, re.I)
                or re.fullmatch(r"[ACDEFGHIKLMNPQRSTVWY]{8,}", compact)
                or (re.fullmatch(r"[ACDEFGHIKLMNPQRSTVWY]{20,}", part, re.I) and not part.endswith("ase"))
                or (not named and len(words) > 1 and re.fullmatch(r"[ACDEFGHIKLMNPQRSTVWY]{8,}", compact, re.I))):
            raise ValueError(error)

    # Kurze Peptide sind von Gensymbolen nicht sicher zu unterscheiden.
    if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", gene) and not re.fullmatch(r"[A-Z][0-9]{5}", gene):
        return name, gene
    for word in words:
        # In Namen bezeichnen Zahlen und römische Ziffern häufig Untereinheiten.
        if named and (re.fullmatch(r"[A-Z0-9]*[0-9][A-Z0-9]*", word) or re.fullmatch(r"[IVX]+", word)):
            continue
        if named and re.fullmatch(r"[A-Z]{3,5}", word) and parse_smiles_input(word) is None:
            continue
        if ((not word.isdigit() and re.fullmatch(r"(?:Ph|Me|Et|Bu|Pr|Cl|Br|[CHNOSPFI]|[0-9]){3,}", word))
                or re.search(r"[A-Z]{8,}", word)
                or (not named and re.fullmatch(r"[A-Z]{3,}", word))):
            raise ValueError(error)
    return name, None


def _protein_hints(choice):
    hints = []
    if choice.others:
        names = ", ".join(item["name"] for item in choice.others)
        hints.append(f"Also found in: {names}." if choice.kind == "gene"
                     else f"UniProt lists more proteins under this name: {names}.")
    if choice.alternatives:
        hints.append(f"Other common sources: {choice.alternatives}.")
    if choice.other_reading:
        hints.append(choice.other_reading + ".")
    if choice.by_name_for:
        hints.append(f"Matched by protein name, not by gene {choice.by_name_for}. Check the organism.")
    return " ".join(hints)


def remote_generate_protein_or_antibody(name: str) -> RemoteProteinPayload:
    """Show a protein or antibody as a rotatable Cα backbone trace, with its source.
    Give a protein or antibody name, gene symbol, UniProt accession or complete suggestion (up to 120 characters).
    Examples: insulin, hemoglobin, trastuzumab. A Fab is one arm, not an intact antibody.
    Uses curated entries or UniProt, PDB and predicted AlphaFold models. Processed on the server
    without writing files. Downloads up to 1 MiB each, at most 1,500 residues. No sequences or SMILES.
    """
    from chempane import protein_catalog, protein_render, resolver
    from chempane import protein_structure as ps
    from chempane.databases import (
        protein_accession,
        protein_by_accession,
        uniprot_pause,
    )
    from chempane.server import _load_protein_structure, _protein_panel

    acc = protein_accession(name)
    gene = None
    if acc:
        name = acc
    else:
        name, gene = _protein_input(name)
        if prompt := protein_catalog.human_family_prompt(name):
            raise ValueError(prompt)
    if _protein_memory_busy() or not _PROTEIN_SLOT.acquire(blocking=False):
        raise ToolError("The protein viewer is busy. Please retry in a few seconds.")
    token = ps.HOSTED.set(True)
    deadline = ps.HOSTED_DEADLINE.set(time.monotonic() + ps._HOSTED_SECONDS)
    cpu = ps.HOSTED_CPU.set(_EMBED_BUDGET.charge)
    retry = "Retry with one complete suggestion or its UniProt accession: "
    try:
        base, species = protein_catalog.organism_hint(name)
        human = not species or species == "Homo sapiens"
        if human and base.casefold() == "tau":
            gene = "MAPT"
        if acc:
            choice = protein_catalog.from_uniprot_record(protein_by_accession(acc), acc)
        elif human and base.casefold() == "ubiquitin":
            choice = protein_catalog.ProteinChoice(
                kind="curated", query=name, title="Ubiquitin", organism="Homo sapiens",
                accession=("P0CG48",), structure=protein_catalog.StructureRef(
                    "pdb", "1UBQ", ("A",), note="mature ubiquitin, one unit of polyubiquitin-C"))
        elif gene:
            from chempane.databases import human_gene

            record = human_gene(gene)
            if record and record.get("choices"):
                raise ValueError(retry + " / ".join(record["choices"]))
            choice = protein_catalog.from_gene_record(record, name) if record else None
        else:
            choice = resolver.protein_choice(name)
        if not choice:
            record = resolver._protein_lookup("human " + gene if gene else name)
            if record:
                options = record.get("choices")
                if not options and record.get("others"):
                    options = [record["name"], *(item["name"] for item in record["others"])]
                if options:
                    label = "Related UniProt entries only" if record.get("related") else "UniProt search results"
                    raise ValueError(f"Please specify the full protein name and species. {label}. "
                                     + retry + " / ".join(options[:4]))
            if not record and uniprot_pause():
                raise ps.StructureUnavailable("UniProt rate limit")
            if not record or record.get("family"):
                raise ValueError("Give a more specific full protein name and species or a primary gene symbol.")
            gene = None
            choice = protein_catalog.from_uniprot_record(record, name)
        protein_catalog.select_hosted_example(choice)
        backbone = _load_protein_structure(choice)
        with _EMBED_BUDGET.charge():
            view = protein_render.make_view(backbone, choice.structure.chain_labels)
            extent = f"{view.residues} residues"
            if (choice.kind in {"gene", "uniprot"} and len(choice.structure.chains) <= 1
                    and choice.length and view.residues < choice.length):
                extent = f"{view.residues} of {choice.length} residues in the UniProt entry"
            subtitle = f"{choice.source_label} · {extent}"
            if choice.kind in {"gene", "uniprot"} and len(choice.structure.chains) <= 1:
                if choice.length and view.residues > choice.length:
                    subtitle += f" · possible fusion construct or tag (UniProt length {choice.length})"
                elif choice.after_propeptide and view.residues > choice.after_propeptide:
                    subtitle += (f" · possible precursor or extension ({choice.after_propeptide} residues"
                                 " after N-terminal propeptide removal)")
                elif ps.small_fragment(view.residues, choice.length):
                    subtitle += " · short fragment, not a complete fold"
                if backbone.outside_mapping and (not choice.length or view.residues <= choice.length):
                    subtitle += " · residues outside the PDBe mapping (possible tag or fusion)"
            if note := protein_catalog.hosted_structure_note(choice):
                note = note.removesuffix(", with its four hemes")
                subtitle += f" · {note}"
            if backbone.ligands:
                subtitle += " · ligands not shown"
            protein = _protein_panel(choice, backbone, view, choice.figure_title, subtitle)
            protein.ligands = []
            message = f"{choice.headline}. {subtitle}. {protein.citation}."
            if acc:
                message += f" Read as UniProt accession {acc}."
            elif gene and choice.gene and choice.gene != gene:
                message += f" Read as a human gene synonym ({gene} for {choice.gene})."
            elif gene:
                message += " Read as a human gene symbol. For another protein give the full name and species."
            elif choice.kind == "uniprot":
                message += f" Matched by protein name or alias (UniProt {choice.accession[0]})."
            if hints := _protein_hints(choice):
                message += " " + hints
            if protein.scheme:
                message += " " + protein.scheme["caption"]
            if view.plddt_mean is not None:
                message += f" Predicted model, mean pLDDT {view.plddt_mean}."
            return RemoteProteinPayload(name=name, subtitle=subtitle, protein=protein, message=message)
    except ps.TooLarge as exc:
        raise ValueError(f"UniProt {acc}. {exc}" if acc else str(exc)) from exc
    except ps.NoStructure as exc:
        if acc:
            raise ValueError(f"UniProt {acc}. No structure found for this exact entry within the 1 MiB download limit.") from exc
        raise ValueError("No structure available. Try a different protein or species.") from exc
    except (ps.StructureUnavailable, LookupError, TypeError, AttributeError, ArithmeticError) as exc:
        if pause := uniprot_pause():
            minutes = math.ceil(pause / 60)
            raise ValueError(f"UniProt is limiting requests. Retry in about {minutes} minute{'s' * (minutes > 1)}.") from exc
        raise ValueError("Protein structure unavailable. Retry later or specify a different species.") from exc
    finally:
        ps.HOSTED_CPU.reset(cpu)
        ps.HOSTED_DEADLINE.reset(deadline)
        ps.HOSTED.reset(token)
        _PROTEIN_SLOT.release()


_EXTRA_TOOLS = {
    "generate_protein_or_antibody": (remote_generate_protein_or_antibody, "Show a protein or antibody", True, True),
    "compare_molecules": (remote_compare_molecules, "Compare two structures", True, True),
    "generate_mechanism": (remote_generate_mechanism, "Draw a reaction mechanism", True, True),
    "generate_3d": (remote_generate_3d, "Show a 3D structure", True, True),
    "generate_reaction": (remote_generate_reaction, "Draw a reaction scheme", True, True),
    "generate_energy_profile": (remote_generate_energy_profile, "Draw an energy profile", False, True),
    "generate_titration_curve": (remote_generate_titration_curve, "Plot a titration curve", False, True),
    "generate_species_distribution": (
        remote_generate_species_distribution,
        "Plot a species distribution",
        False,
        True,
    ),
    "predict_spectrum": (remote_predict_spectrum, "Predict IR bands and NMR signals", True, True),
    "calculate_ph": (remote_calculate_ph, "Calculate a pH", False, True),
    "generate_spectrum": (remote_generate_spectrum, "Draw a spectrum", False, True),
    "generate_tlc": (remote_generate_tlc, "Draw a TLC plate", False, True),
    "generate_calibration_curve": (remote_generate_calibration_curve, "Plot a calibration curve", False, True),
    "generate_pk_curve": (remote_generate_pk_curve, "Plot a concentration-time curve", False, True),
    "generate_dose_response": (remote_generate_dose_response, "Plot a dose-response curve", False, True),
    "calculate_solution": (remote_calculate_solution, "Calculate a solution", False, True),
    "calculate_lab": (remote_calculate_lab, "Analyze quantitative lab measurements", False, True),
    "calculate_content": (remote_calculate_content, "Calculate a content", False, True),
    "calculate_pharmacokinetics": (remote_calculate_pharmacokinetics, "Calculate pharmacokinetics", False, True),
}


def _compact_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def result_size(result: CallToolResult) -> int:
    """Länge eines Ergebnisses auf der Leitung, gemessen wie tests/test_result_size.py:
    das ganze CallToolResult als ASCII-maskiertes JSON (die längste Form, die ein Host wählen kann)."""
    return len(json.dumps(result.model_dump(mode="json", by_alias=True, exclude_none=True)))


def _drop_named_parts(data: dict) -> bool:
    """Benannte Punkte und Pfeile sind eine Zugabe: lieber die Zeichnung ohne Knöpfe als keine."""
    places = data["steps"] if data.get("type") == "mechanism" else [data]
    module = mechanism_arrows if data.get("type") == "mechanism" else plot_points
    found = [p for p in places if module.DESC_ID in (p.get("svg") or "")]
    for place in found:
        place["svg"] = module.strip(place["svg"])
    return bool(found)


def _panel_result(fn, tools: tuple[str, ...], cls=None, max_chars: int | None = None):
    """Panel-Ergebnis in einem Stück: kompaktes JSON, beide Kopien gleich, ohne Nachladen.

    Setzt die Werkzeugliste ins Payload (das Panel zeigt nur Knöpfe, deren Werkzeug hier
    registriert ist). `cls` wandelt das Payload vorher um und wird zur Rückgabe-Annotation —
    daraus leitet das SDK das Ausgabeschema ab.
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        payload = fn(*args, **kwargs)
        if isinstance(payload, CalculationPayload):
            return calculation_result(payload, defer=False)  # größter Fall rund die Hälfte der Grenze (tests/test_remote_tools.py)
        if cls is not None:
            payload = cls(**payload.model_dump())
        payload.remoteTools = list(tools)
        data = payload.model_dump(mode="json", by_alias=True)

        def packed() -> CallToolResult:
            return CallToolResult(
                content=[TextContent(type="text", text=_compact_json(data))],
                structured_content=data,
            )

        result = packed()
        if max_chars is not None:
            size = result_size(result)
            if size > max_chars and _drop_named_parts(data):
                result = packed()
                size = result_size(result)
            if size > max_chars:
                raise ToolError(
                    f"This drawing is too large to show here ({size:,} characters; the limit is "
                    f"{max_chars:,}). Use fewer or smaller structures, or shorter texts."
                )
        return result

    if cls is not None:
        wrapper.__signature__ = inspect.signature(fn, eval_str=True).replace(return_annotation=cls)
    return wrapper


def _molecule_result(fn, tools: tuple[str, ...] | None, cls=None):
    """generate_molecule in einem Stück unter MAX_RESULT_CHARS, in beiden Betriebsarten.

    Kompakter Textblock statt der eingerückten SDK-Fassung, dann die Stufen aus remote_budget
    (verlustfrei, Skelettformel per Klick, ohne Atomlisten, Skelettformel statt Ansicht,
    Ablehnung). Ohne Schalter (`tools=None`) trägt das Payload keine Werkzeugliste; die
    Rückgabe-Annotation und damit das Ausgabeschema bleiben die der Funktion.
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        payload = fn(*args, **kwargs)
        if cls is not None:
            payload = cls(**payload.model_dump())
        if tools is not None:
            payload.remoteTools = list(tools)
            if isinstance(payload, RemoteMoleculeMechanismsPayload) and payload.viewRequest:
                payload.followUpMechanisms = _hosted_follow_ups(payload.viewRequest["name_or_smiles"], tools)
        data = payload.model_dump(mode="json", by_alias=True)
        try:
            return remote_budget.to_result(remote_budget.fit_molecule(data, MAX_RESULT_CHARS))
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    if cls is not None:
        wrapper.__signature__ = inspect.signature(fn, eval_str=True).replace(return_annotation=cls)
    return wrapper


_AREA_LINES = (
    (
        ("generate_molecule", "generate_3d", "compare_molecules", "generate_protein_or_antibody"),
        "Structures: one compound as a 2D drawing{}.",
        {"generate_3d": "a rotatable 3D conformer", "compare_molecules": "a comparison of two structures",
         "generate_protein_or_antibody": "a rotatable protein or antibody backbone trace"},
    ),
    (
        ("generate_reaction", "generate_energy_profile", "generate_mechanism"),
        "Reactions: {}.",
        {
            "generate_mechanism": "step-by-step mechanisms with curved arrows",
            "generate_reaction": "reaction schemes with an atom balance",
            "generate_energy_profile": "energy profiles against the reaction coordinate",
        },
    ),
    (
        ("generate_titration_curve", "generate_species_distribution", "calculate_ph", "predict_spectrum",
         "generate_spectrum", "generate_tlc", "generate_calibration_curve"),
        "Lab work and spectra: {}.",
        {
            "generate_titration_curve": "titration curves",
            "generate_species_distribution": "species distributions over pH",
            "calculate_ph": "pH and buffer calculations with the working",
            "predict_spectrum": "expected IR bands and ¹H NMR signal counts",
            "generate_spectrum": "schematic spectra from peak lists",
            "generate_tlc": "TLC plate sketches from Rf values",
            "generate_calibration_curve": "calibration lines with samples read back",
        },
    ),
    (
        ("generate_pk_curve", "generate_dose_response", "calculate_pharmacokinetics"),
        "Pharmacology: {}.",
        {
            "generate_pk_curve": "concentration-time curves",
            "generate_dose_response": "dose-response curves",
            "calculate_pharmacokinetics": "pharmacokinetic calculations with the working",
        },
    ),
    (
        ("calculate_solution", "calculate_content", "calculate_lab"),
        "Bench calculations: {}.",
        {
            "calculate_solution": "weighing, dilution, mixing and yield with the working",
            "calculate_lab": "quantitative lab measurements and analytical statistics",
            "calculate_content": "content determinations with outlier test and statistics",
        },
    ),
)


def _remote_instructions(tools: tuple[str, ...]) -> str:
    """Bereichskarte für mehrere Werkzeuge: beschreibt, weist das Modell nicht an."""
    if tuple(tools) == _DEFAULT_TOOLS:
        return _REMOTE_INSTRUCTIONS
    lines = ["chempane draws chemical structures, reactions and lab graphics on the server and shows them in an "
             "interactive panel."]
    # Zuständigkeit als Tatsache, nur für Bereiche mit aktivem Werkzeug (Struktur ist immer dabei).
    areas = [template.split(":")[0].lower() for names, template, _ in _AREA_LINES if any(n in tools for n in names)]
    lines.append(
        f"It answers chemistry requests that name no tool: {', '.join(areas)}. A compound name on its own "
        '("caffeine") is drawn as a structure by generate_molecule.'
    )
    for names, template, parts in _AREA_LINES:
        present = [parts[n] for n in names if n in tools and n in parts]
        if names[0] == "generate_molecule":
            lines.append(template.format("".join(f"; {p}" for p in present)))
        elif present:
            lines.append(template.format("; ".join(present)))
    lines.append(
        "Compounds are given as English or IUPAC names or SMILES strings; for generate_molecule a name in another "
        "language goes in `label`."
    )
    return "\n".join(lines)


_ENGINE_OPEN = '<script type="text/plain" id="chem-cartoon-engine">'
_NOTICES_OPEN = '<script type="text/plain" id="chem-third-party-notices">'


def _build_revision() -> str:
    """Ausgelieferter Stand (volle Git-SHA) oder "" — alles andere gelangt nie nach außen."""
    revision = env("BUILD_SHA")
    return revision if len(revision) == 40 and all(c in "0123456789abcdef" for c in revision) else ""


def remote_app_ui() -> str:
    """Serve the MCP App UI (single-page React app)."""
    # Das Panel trägt die Mol*-Engine für Proteine als Textblock (rund 2,5 MB von 3 MB).
    # Das Claude-Verzeichnis verlangt Seiten unter 2 MB, gehostete Proteine zeichnet deshalb
    # ui/src/protein/ribbonEngine.js im Startteil. Vom Block bleibt nur der Kopfkommentar
    # mit den Lizenzhinweisen, unter anderer id. dist/ selbst bleibt unberührt.
    html = chem_app_ui()
    # Das Panel nennt seinen Stand in capture_view. Im Bundle selbst kann er nicht stehen:
    # der liegt im selben Commit, dessen SHA er nennen müsste.
    if revision := _build_revision():
        html = html.replace("<head>", f'<head><meta name="chempane-build" content="{revision}">', 1)
    start = html.find(_ENGINE_OPEN)
    if start < 0:
        return html
    code = start + len(_ENGINE_OPEN)
    end = html.find("</script>", code)
    notices_end = html.find("*/", code)
    if end < 0 or not html.startswith("/*!", code) or not 0 <= notices_end < end:
        return html
    return html[:start] + _NOTICES_OPEN + html[code : notices_end + 2] + html[end:]


def _tool_description(fn) -> str:
    """Docstring als Werkzeugbeschreibung, unabhängig von der Python-Version.

    Python 3.13 entfernt die Einrückung des Docstrings beim Kompilieren, 3.11 und
    3.12 nicht. Ohne Angleichung hinge die Beschreibung im öffentlichen Eintrag am
    Interpreter. Der abschließende Zeilenumbruch gehört zum ausgelieferten Stand
    (3.13 auf dem Host) und bleibt deshalb erhalten.
    """
    return inspect.cleandoc(fn.__doc__ or "") + "\n"


# Nur Gegenstücke nennen, die auf diesem Server tatsächlich verfügbar sind.
_DISTINCTIONS = {
    "compare_molecules": ("two structures side by side", ("generate_molecule", "generate_reaction")),
    "generate_mechanism": ("steps with curved arrows", ("generate_reaction", "generate_energy_profile")),
    "generate_molecule": ("a single compound", ("compare_molecules", "generate_protein_or_antibody")),
    "generate_3d": ("a small-molecule conformer", ("generate_protein_or_antibody",)),
    "generate_protein_or_antibody": ("proteins or antibodies", ("generate_molecule", "generate_3d")),
    "generate_reaction": ("the net equation", ("compare_molecules", "generate_mechanism")),
    "generate_energy_profile": ("an energy diagram", ("generate_mechanism",)),
}


def _active_description(name, fn, active):
    text = _tool_description(fn)
    if name in _DISTINCTIONS:
        for other in _DISTINCTIONS[name][1]:
            if other in active:
                text += f"Not this tool for: {_DISTINCTIONS[other][0]} — use {other}.\n"
    return text


def create_remote_server(tools: tuple[str, ...] | None = None, usage: _UsageCounter | None = None) -> MCPServer:
    """Build the read-only remote MCP server: generate_molecule plus the switched-on tools.

    `tools=None` reads CHEMPANE_REMOTE_TOOLS. Without the switch (or with only
    generate_molecule) the server is exactly the frozen one: one tool, its payload
    without a tool list, the short instructions. Starter prompts follow the active
    tools (chempane/remote_prompts.py).
    """
    active = active_remote_tools() if tools is None else active_remote_tools(",".join(tools))
    extended = active != _DEFAULT_TOOLS
    instance = BoundedErrorServer(
        "chempane",
        title="chempane: Chemistry Drawing",
        website_url="https://chempane.com",
        icons=[Icon(src=_ICON_URL, mime_type="image/png", sizes=["256x256"])],
        instructions=_remote_instructions(active),
        version=_pkg_version(PACKAGE),
    )
    tool_fn = _hosted_errors(remote_generate_molecule, active)
    if extended:
        cls = RemoteMoleculeMechanismsPayload if "generate_mechanism" in active else RemoteMoleculeToolsPayload
        tool_fn = _molecule_result(tool_fn, active, cls)
    else:
        tool_fn = _molecule_result(tool_fn, None)
    if usage is not None:
        tool_fn = _counted(tool_fn, "generate_molecule", usage)
    instance.tool(
        name="generate_molecule",
        title="Draw a structure",
        description=_active_description("generate_molecule", remote_generate_molecule, active),
        structured_output=True,
        meta=_UI_META,
        annotations=ToolAnnotations(
            title="Draw a structure",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=True,
        ),
    )(tool_fn)
    for name in active:
        if name not in _EXTRA_TOOLS:
            continue
        fn, title, online, panel = _EXTRA_TOOLS[name]
        registered = _hosted_errors(fn, active)
        if panel:
            limit = MAX_RESULT_CHARS - int(name in ("compare_molecules", "generate_mechanism", "generate_protein_or_antibody"))
            registered = _panel_result(registered, active, max_chars=limit)
        if usage is not None:
            registered = _counted(registered, name, usage)
        instance.tool(
            name=name,
            title=title,
            description=_active_description(name, fn, active),
            structured_output=True if panel else None,
            meta=_UI_META if panel else None,
            annotations=_hints(online, title),
        )(registered)
    instance.resource(
        _RESOURCE_URI,
        mime_type="text/html;profile=mcp-app",
        name="chem_app_ui",
        meta={"ui": {"permissions": {"clipboardWrite": {}}}},
    )(remote_app_ui)
    register_starter_prompts(instance, active)
    return instance


class _BodyTooLarge(Exception):
    pass


def _uses_heavy_slot(body: bytes) -> bool:
    # Nur zur Lastverteilung. Validierung und Ausführung bleiben beim SDK.
    try:
        rpc = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(rpc, dict) or rpc.get("method") != "tools/call":
        return False
    params = rpc.get("params")
    return isinstance(params, dict) and params.get("name") in (
        "compare_molecules", "generate_3d", "generate_mechanism",
    )


async def _read_body_capped(request: Request, cap: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > cap:
            raise _BodyTooLarge
        chunks.append(chunk)
    return b"".join(chunks)


class _UsageCounter:
    """Zählt je Stunde Werkzeugaufrufe nach Ausgang und abgewiesene Anfragen; eine Logzeile je Stunde.

    Fly sieht nur HTTP-Codes, und ein Werkzeugfehler kommt als HTTP 200. Gezählt wird ohne Eingabe:
    Werkzeugname (nur registrierte), Ausgang (ok, error, crash) und bei Auflösungsfehlern die feste
    Art (`kind`). Die Zeile einer Stunde erscheint mit dem ersten Ereignis danach oder per flush().
    """

    def __init__(self, clock=time.time):
        self.clock = clock
        self._lock = threading.Lock()
        self._hour: int | None = None
        self._tools: dict[str, dict[str, int]] = {}
        self._limited = 0

    def _roll(self, now: float) -> list[str]:
        hour = int(now // 3600)
        lines: list[str] = []
        if self._hour is not None and hour != self._hour:
            lines = self._lines()
            self._tools, self._limited = {}, 0
        self._hour = hour
        return lines

    def _lines(self) -> list[str]:
        stamp = time.strftime("%Y-%m-%dT%H", time.gmtime(self._hour * 3600))
        lines = []
        for tool, counts in sorted(self._tools.items()):
            kinds = ",".join(f"{k[6:]}:{v}" for k, v in sorted(counts.items()) if k.startswith("error."))
            lines.append(
                f"usage hour={stamp}Z tool={tool} ok={counts.get('ok', 0)} error={counts.get('error', 0)} "
                f"crash={counts.get('crash', 0)} limited={self._limited}" + (f" error_kinds={kinds}" if kinds else "")
            )
        if not lines and self._limited:
            lines.append(f"usage hour={stamp}Z tool=- ok=0 error=0 crash=0 limited={self._limited}")
        return lines

    def _emit(self, lines: list[str]) -> None:
        for line in lines:
            logging.getLogger(__name__).info(line)

    def record(self, tool: str, outcome: str, kind: str | None = None) -> None:
        with self._lock:
            lines = self._roll(self.clock())
            counts = self._tools.setdefault(tool, {})
            counts[outcome] = counts.get(outcome, 0) + 1
            if kind:
                counts[f"error.{kind}"] = counts.get(f"error.{kind}", 0) + 1
        self._emit(lines)

    def limited(self) -> None:
        with self._lock:
            lines = self._roll(self.clock())
            self._limited += 1
        self._emit(lines)

    def flush(self) -> None:
        """Schreibt die Zeile einer abgelaufenen Stunde, auch ohne neues Ereignis."""
        with self._lock:
            lines = self._roll(self.clock())
        self._emit(lines)


_KNOWN_KINDS = frozenset(
    {"not_found", "offline", "sources_down", "partial", "invalid_smiles", "ambiguous", "protein", "too_large"}
)


def _counted(fn, name: str, usage: _UsageCounter):
    """Zählt den Ausgang eines Werkzeugaufrufs; Signatur und Annotation bleiben (functools.wraps)."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            result = fn(*args, **kwargs)
        except ToolError as exc:
            kind = getattr(exc.__cause__, "kind", None)
            usage.record(name, "error", kind if kind in _KNOWN_KINDS else None)
            raise
        except Exception:
            usage.record(name, "crash")
            raise
        usage.record(name, "ok")
        return result

    return wrapper


@dataclass
class _SlidingWindowLimiter:
    limit: int
    window_seconds: float
    _hits: dict[str, deque[float]] = field(default_factory=dict)

    def allow(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        bucket = self._hits.get(key)
        if bucket is None:
            if len(self._hits) >= _MAX_TRACKED_CLIENTS:
                self._evict_stale(cutoff)
            bucket = deque()
            self._hits[key] = bucket
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            retry = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
            return False, retry
        bucket.append(ts)
        return True, 0

    def _evict_stale(self, cutoff: float) -> None:
        stale = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
        for k in stale:
            self._hits.pop(k, None)
        if len(self._hits) >= _MAX_TRACKED_CLIENTS:
            self._hits.clear()


_Networks = tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]


def _client_ip(request: Request, trust_proxy: bool, proxy_networks: _Networks = ()) -> str:
    if trust_proxy:
        # Fly.io setzt Fly-Client-IP aus der echten TCP-Verbindung (nicht vom Client fälschbar).
        fly_ip = request.headers.get("fly-client-ip", "").strip()
        if fly_ip:
            # Hinter Cloudflare ist das Cloudflares Adresse; die des Nutzers steht in CF-Connecting-IP.
            behind = request.headers.get("cf-connecting-ip", "").strip()
            if behind and _in_ranges(fly_ip, proxy_networks) and _is_ip(behind):
                return behind
            return fly_ip
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # Der vorgelagerte Reverse-Proxy hängt die Client-IP hinten an; der erste Eintrag
            # kann vom Client vorgeschaltet sein und darf nicht das Ratenlimit steuern.
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            if parts:
                return parts[-1]
    return request.client.host if request.client else "unknown"


def _peer_ip(request: Request, trust_proxy: bool) -> str:
    """Die Gegenstelle der Verbindung zum Host: hinter Fly steht sie in Fly-Client-IP."""
    if trust_proxy:
        fly_ip = request.headers.get("fly-client-ip", "").strip()
        if fly_ip:
            return fly_ip
    return request.client.host if request.client else "unknown"


def _limit_key(ip: str) -> str:
    """Zählschlüssel des Limits: IPv4 je Adresse, IPv6 je /64 (so viel bekommt ein Anschluss meist)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 6:
        if addr.ipv4_mapped:  # ::ffff:a.b.c.d ist eine IPv4-Adresse und zählt einzeln
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return ip


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


class _WithholdInput(logging.Filter):
    """Nimmt aus Log-Zeilen heraus, was eine Eingabe zitieren kann.

    Die Datenschutzseite sagt zu, dass das Log keine Stoffnamen oder Strukturen aufzeichnet. Die
    MCP-Bibliothek protokolliert aber den Fehlertext eines Tools ("Could not resolve '<Name>'"), der
    Resolver nennt Namen, und ein Traceback zitiert die Meldung der Exception. Übrig bleiben die
    Vorlage der Meldung, der Toolname und die Art des Fehlers.
    """

    def __init__(self, registered: tuple[str, ...] = _DEFAULT_TOOLS):
        super().__init__()
        # Nur diese Namen dürfen im Klartext ins Log: bei einem unbekannten Tool steht dort, was der
        # Client schickte. Folgt der aktiven Werkzeugmenge (CHEMPANE_REMOTE_TOOLS).
        self.registered = frozenset(registered)

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            # Uvicorn formatiert fünf Felder. Bei unbekanntem Format keine
            # ungeprüfte Zugriffszeile mit möglicher Clientadresse ausgeben.
            if not isinstance(record.args, tuple) or len(record.args) != 5:
                return False
            _, method, path, version, status = record.args
            record.args = ("[withheld]", method, str(path).partition("?")[0], version, status)
            return True
        if record.name == __name__ or not record.name.startswith(_INPUT_BEARING_LOGGERS):
            return True
        args = record.args if isinstance(record.args, tuple) else ((record.args,) if record.args else ())
        if args:
            # Bei den Tool-Meldungen der Bibliothek ist das erste Argument der Toolname aus der Anfrage.
            keep_first = (
                record.name.startswith("mcp")
                and str(record.msg).startswith("Tool %r")
                and args[0] in self.registered
            )
            record.args = tuple(
                a if (keep_first and i == 0) or isinstance(a, (int, float)) else "[withheld]"
                for i, a in enumerate(args)
            )
        if record.exc_info:
            exc_type = record.exc_info[0]
            record.msg = f"{record.msg} ({exc_type.__name__ if exc_type else 'error'}; details withheld)"
            record.exc_info = None
            record.exc_text = None
        return True


def install_log_privacy(tools: tuple[str, ...] | None = None):
    """Hängt den Filter an alle Handler des Root-Loggers; gibt eine Funktion zum Entfernen zurück."""
    log_filter = _WithholdInput(active_remote_tools() if tools is None else tools)
    # Uvicorn setzt beim Start eigene Handler und propagiert nicht zum Root.
    access = logging.getLogger("uvicorn.access")
    access.addFilter(log_filter)
    handlers = list(logging.getLogger().handlers)
    for handler in handlers:
        handler.addFilter(log_filter)

    def remove() -> None:
        access.removeFilter(log_filter)
        for handler in handlers:
            handler.removeFilter(log_filter)

    return remove


_PRIVACY_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Privacy policy: hosted chempane connector</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;max-width:44rem;margin:3rem auto;padding:0 1.2rem;color:#1c1c1c}}
h1{{font-size:1.5rem}}h2{{font-size:1.1rem;margin-top:1.8rem}}code{{background:#f1f1f1;padding:.1em .3em;border-radius:3px}}</style>
</head><body>
<h1>Privacy policy for the hosted chempane connector</h1>
<p>Applies to the hosted MCP server at <code>https://{host}/mcp</code>, the connector you add in Claude.
The local chempane server that runs on your own computer is covered by its own
<a href="https://github.com/chempane/chempane/blob/main/docs/privacy.md">privacy page</a>.</p>
<h2>Who runs it</h2>
<p>The hosted connector is run by {operator}, contact <!--email_off-->{contact}<!--/email_off-->. chempane is an unofficial open-source
project (Apache-2.0) and is not affiliated with Revvity (ChemDraw) or Anthropic.</p>
<h2>What the server receives</h2>
<p>Only the arguments of a tool call: {receives}. It does not receive your conversation, your files or your account
details. When used as a connector in claude.ai, tool calls travel through Anthropic's infrastructure, so
the server sees Anthropic's network address, not yours. When connected directly from your machine (for
example via Claude Code), the server sees your network address for the request and the in-memory rate
limit.</p>
<h2>What leaves the server</h2>
<p>If you enter only a valid SMILES or a standard InChI, the server reads and draws it in memory
and sends it to no other service. Anything else may be treated as a compound name, and the whole entry
can then be sent to the services below. We try to detect structures mixed with other text and refuse
them, but we do not catch every case. Entries that can be sent include a structure joined to a label
(CCCCNCCClbatch7), a shorthand formula (PhCCNMe) and a very small molecule next to text (CCO reference).
If a structure is confidential, enter only its SMILES or InChI, with nothing else in the same entry.
Use the separate label field for display text where available.</p>{elsewhere}
<p>A compound name is resolved to a structure. Systematic names are read on the server first. To look a
name up or to cross-check that reading, the name itself can be sent to PubChem (U.S. National Institutes
of Health) and to the NCI Chemical Identifier Resolver in the United States. To recognise the name of a
protein or an enzyme, the name can also be sent to UniProt (run by
EMBL-EBI, SIB and PIR). No user or account data is included.</p>{conformers}
<h2>What is stored</h2>
<p>Nothing about what you draw is kept in a database or a file. The server has no database and no user
accounts. To answer a repeated name faster, it keeps recently resolved names with their structures in
memory (up to {cache_max} entries, not linked to a network address) for at most {cache_hours} hours;
older entries are removed with the next request, and all of them when the server restarts. If the reader for systematic names has to fall back to its slower mode, it writes
the name to a temporary file on the server and deletes it right after reading it.{storage} The server's log records start-up, errors and one line per request (time, path, status code);
once an hour it adds how many calls each tool answered or failed and how many requests the rate limits refused, without their arguments.
The log does not contain compound names or structures. The server runs on Fly.io (a U.S.-based provider) in
Frankfurt, Germany; Fly.io keeps standard platform logs under its own
<a href="https://fly.io/legal/privacy-policy/">privacy policy</a>. Requests to
<code>{host}</code> reach the server through Cloudflare (a U.S.-based provider), which acts as a reverse
proxy: it terminates the encrypted connection, so it processes the request including the tool arguments and
the network address it comes from, and passes it on under its own
<a href="https://www.cloudflare.com/privacypolicy/">privacy policy</a>.</p>
<h2>No sign-in, no tracking</h2>
<p>The connector needs no account, sets no cookies and contains no analytics. A rate limit keeps the
times of recent requests per network address in memory only. They count for one minute and are gone when
the server restarts at the latest.</p>
<h2>Legal basis</h2>
<p>Handling a tool call to return the requested {legal_purpose} is based on Art. 6(1)(b) GDPR (providing the
service you requested). Technical request logs and in-memory rate limiting are based on Art. 6(1)(f) GDPR
(legitimate interest in keeping the server reliable and preventing abuse).</p>
<h2>Your rights</h2>
<p>Under the GDPR you have the right to access (Art. 15), rectify (Art. 16) or erase (Art. 17) your
personal data, to restrict its processing (Art. 18), to receive it in a portable format (Art. 20) and
to object to processing based on legitimate interests (Art. 21). Because this server stores no user
accounts or drawing history, it normally holds no personal data linked to you; to exercise any of these
rights, contact <!--email_off-->{contact}<!--/email_off-->.</p>
<p>You also have the right to lodge a complaint with a data protection supervisory authority (Art. 77 GDPR),
for example in the EU/EEA member state of your habitual residence, your place of work or the place of the
alleged infringement.</p>
<h2>Changes and contact</h2>
<p>This page changes when the data flow changes. Questions and requests: <!--email_off-->{contact}<!--/email_off-->.</p>
<p>Version {version}.</p>
</body></html>
"""


# Was ein Werkzeug an Eingaben bekommt, für die Datenschutzseite: (nimmt Stoffnamen/Strukturen,
# kurze Texte über Beschriftung und Titel hinaus, Zahlen). Fehlt ein Werkzeug, scheitert die Seite
# laut (KeyError) statt still zu wenig zu nennen.
_RECEIVES = {
    "generate_protein_or_antibody": (False, ("protein or antibody names, gene symbols, species and UniProt accessions",), ()),
    "compare_molecules": (True, ("comparison labels",), ()),
    "generate_mechanism": (True, ("mechanism family",), ("step number",)),
    "generate_molecule": (True, (), ()),
    "generate_3d": (True, (), ()),
    "generate_reaction": (True, ("reaction conditions",), ("stoichiometric coefficients",)),
    "generate_energy_profile": (False, (), ("energies",)),
    "generate_titration_curve": (False, ("indicator names",), ("pKa values", "concentrations and volumes")),
    "generate_species_distribution": (False, (), ("pKa values",)),
    "predict_spectrum": (True, (), ("a measured wavenumber",)),
    "calculate_ph": (False, (), ("pKa values", "concentrations and volumes", "molar masses")),
    "generate_spectrum": (False, ("peak labels",), ("peak positions and intensities",)),
    "generate_tlc": (False, ("lane and spot names, spot colors, mobile phase and detection method",), ("Rf values",)),
    "generate_calibration_curve": (False, ("axis labels",), ("concentrations and measured signals", "units, dilution factors, volumes, sample masses, tablet counts, blank signals, reference, spike and internal standard values")),
    "generate_pk_curve": (False, (), ("doses and pharmacokinetic parameters",)),
    "generate_dose_response": (False, ("concentration units",), ("EC50 values and antagonist constants",)),
    "calculate_solution": (False, ("chemical formulas",), ("masses, concentrations and volumes",)),
    "calculate_lab": (False, (), ("laboratory measurements, method settings and reference values",)),
    "calculate_content": (False, (), ("weighed amounts and measured values",)),
    "calculate_pharmacokinetics": (False, (), ("doses and pharmacokinetic parameters",)),
}
# Ohne Schalter: Wortlaut wie vor dem Schalter, Zeilenumbruch eingeschlossen.
_RECEIVES_DEFAULT = (
    "the compound name or structure string you asked Claude to draw, an\noptional label and display options"
)


def _unique(items) -> list[str]:
    return list(dict.fromkeys(items))


def _and_list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _privacy_fields(tools: tuple[str, ...]) -> dict[str, str]:
    """Die Absätze der Datenschutzseite, die von der aktiven Werkzeugmenge abhängen."""
    if tuple(tools) == _DEFAULT_TOOLS:
        return {"receives": _RECEIVES_DEFAULT, "elsewhere": "", "conformers": "", "storage": "",
                "legal_purpose": "structure"}
    kinds = [_RECEIVES[t] for t in tools]
    parts = []
    if any(names for names, _, _ in kinds):
        parts.append("the compound names or structure strings you asked Claude to draw")
    parts.append("optional labels and titles")
    parts += _unique(text for _, texts, _ in kinds for text in texts)
    parts.append("display options")
    numbers = _unique(n for _, _, nums in kinds for n in nums)
    if numbers:
        parts.append("the numbers a tool works with (" + _and_list(numbers) + ")")
    return {
        "receives": ", ".join(parts[:-1]) + ", and " + parts[-1],
        "elsewhere": (
            ("<p>For protein or antibody requests through generate_protein_or_antibody, only UniProt receives "
             "names, gene symbols, species or UniProt accessions for lookup. UniProt may also receive any other text in this field, "
             "including sequences that are not recognised. "
             "Unlabelled short peptides can look like gene symbols and may be sent to UniProt. "
             "PDBe and AlphaFold DB receive accession IDs, "
             "RCSB receives PDB IDs. No protein query from this tool goes to PubChem or NCI. "
             "UniProt results are cached in memory by hashed request for up to 24 hours. "
             "Up to two structures are cached in memory by ID until replacement or restart. "
             "Protein rendering shares the CPU credit for comparisons and 3D models. Credit is tracked "
             "in memory by hashed network address (IPv4 or IPv6 /64), without the protein name.</p>"
             if "generate_protein_or_antibody" in tools else "") +
            "\n<p>Everything else a tool receives (numbers, labels, titles, conditions, formulas) is used on "
            "the server only and sent to no other service.</p>"
        ),
        "storage": (
            f" For 3D models, the server keeps up to {_CONFORMER_LIMIT} recently calculated models "
            f"in memory for up to {_CONFORMER_TTL // 60} minutes, together with the structure each one "
            "belongs to. This includes structures you typed. They are stored without your label and "
            "without a network address. Expired models are removed at the next automatic health check "
            "(normally every 30 seconds) or when the next 3D model is built, and all of them when "
            "the server restarts. Separately, the server tracks 3D CPU credit in memory by a hash of "
            "the network address (IPv4 address or IPv6 /64), without the structure. Once credit is "
            "fully restored, the entry is removed on the next new embedding or idle 3D health check. "
            "These entries are never logged or written to disk and disappear on restart."
            if "generate_3d" in tools else ""
        ),
        "conformers": (
            "\n<p>To build a 3D model of a compound you named, the server may send PubChem the "
            "compound's InChIKey (a short code calculated from its structure) to fetch 3D coordinates. "
            "If you enter a structure on its own as SMILES or InChI, neither the structure nor its InChIKey is sent.</p>"
            if "generate_3d" in tools else ""
        ),
        "legal_purpose": "drawing or calculation",
    }


# Listing-Bilder und Icon für das Claude-Directory: das Portal verlangt Bilder von einer eigenen Domain.
_ASSET_DIR = Path(__file__).parent / "remote_assets"
_ASSET_NAMES = frozenset({"caffeine.png", "aspirin.png", "lactic-acid.png", "icon.png"})


def _in_ranges(ip: str, networks: _Networks) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr.version == net.version and addr in net for net in networks)


def create_remote_app(config: RemoteConfig | None = None) -> Starlette:
    """Create the ASGI app serving stateless Streamable HTTP on `/mcp` plus `/healthz`."""
    cfg = config or RemoteConfig.from_env()
    usage = _UsageCounter()
    server = create_remote_server(cfg.tools, usage=usage)
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(cfg.allowed_hosts),
        allowed_origins=list(cfg.allowed_origins),
    )
    app = server.streamable_http_app(
        streamable_http_path=cfg.path,
        json_response=True,
        stateless_http=True,
        max_request_body_size=cfg.max_request_body_bytes,
        transport_security=security,
        host=cfg.host,
    )

    revision = _build_revision()
    build = {"build": revision} if revision else {}

    async def healthz(_request: Request) -> Response:
        # Fly und der Wächter fragen regelmäßig: so erscheint die Zählzeile auch nach einer stillen Stunde.
        usage.flush()
        # Dieselbe Abfrage hält die Zusage „höchstens 24 Stunden“ ein, wenn kein Name mehr nachgeschlagen wird.
        purge_expired_routes()
        _purge_conformers()
        if _CPU_SLOT.acquire(blocking=False):
            try:
                _EMBED_BUDGET.purge(time.monotonic())
            finally:
                _CPU_SLOT.release()
        return JSONResponse(
            {
                "status": "ok",
                "service": "chempane-remote",
                "version": _pkg_version(PACKAGE),
                **build,
            }
        )

    app.routes.insert(0, Route("/healthz", endpoint=healthz, methods=["GET"]))

    async def privacy(request: Request) -> Response:
        # Ohne Betreiberangabe keine Seite: eine Erklärung ohne Verantwortlichen wäre falsch.
        if not (cfg.operator and cfg.contact):
            return JSONResponse({"error": "not_configured"}, status_code=404)
        return HTMLResponse(
            _PRIVACY_PAGE.format(
                host=html.escape(request.url.hostname or ""),
                operator=html.escape(cfg.operator),
                contact=html.escape(cfg.contact),
                version=html.escape(_pkg_version(PACKAGE)),
                cache_max=_ROUTE_CACHE_MAX,
                cache_hours=_ROUTE_CACHE_TTL_SECONDS // 3600,
                **_privacy_fields(active_remote_tools(",".join(cfg.tools))),
            )
        )

    app.routes.insert(0, Route("/privacy", endpoint=privacy, methods=["GET"]))

    async def asset(request: Request) -> Response:
        # Feste Namensliste statt Pfadzugriff: die Adresse kann nie aus dem Ordner herausführen.
        name = "icon.png" if request.url.path == "/favicon.ico" else request.path_params.get("name", "")
        if name not in _ASSET_NAMES:
            return JSONResponse({"error": "not_found"}, status_code=404)
        return Response(
            (_ASSET_DIR / name).read_bytes(),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    app.routes.insert(0, Route("/assets/{name}", endpoint=asset, methods=["GET"]))
    app.routes.insert(0, Route("/favicon.ico", endpoint=asset, methods=["GET"]))

    limiter = _SlidingWindowLimiter(cfg.rate_limit_requests, cfg.rate_limit_window_seconds)
    shared_limiter = _SlidingWindowLimiter(cfg.shared_rate_limit_requests, cfg.rate_limit_window_seconds)
    shared_networks = tuple(ipaddress.ip_network(r, strict=False) for r in cfg.shared_ranges)
    proxy_networks = tuple(ipaddress.ip_network(r, strict=False) for r in cfg.proxy_ranges)
    # OAuth-Erkundung beim Verbinden (/.well-known/…, /register): billige 404, kommen im Schwall von
    # ~11 je Sekunde. Eigener, größerer Deckel, damit sie weder das Werkzeuglimit noch das Tagesbudget
    # aufbrauchen; ohne Warteschlange, weil sie nichts rechnen.
    discovery_limiter = _SlidingWindowLimiter(
        cfg.rate_limit_requests * _DISCOVERY_FACTOR, cfg.rate_limit_window_seconds
    )
    shared_discovery_limiter = _SlidingWindowLimiter(
        cfg.shared_rate_limit_requests * _DISCOVERY_FACTOR, cfg.rate_limit_window_seconds
    )
    daily_limiter = _SlidingWindowLimiter(cfg.daily_limit_requests, 86_400.0)
    semaphore = asyncio.Semaphore(cfg.max_concurrent)
    waiting = [0]
    heavy_requests = 0

    transport_guard = TransportSecurityMiddleware(security)

    async def pilot_guards(request: Request, call_next):
        path = request.url.path
        if (
            cfg.require_proxy
            and path != "/healthz"
            and not _in_ranges(_peer_ip(request, cfg.trust_proxy), proxy_networks)
        ):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        if path in {"/healthz", "/privacy", "/favicon.ico"} or path.startswith("/assets/"):
            return await call_next(request)
        ip = _client_ip(request, cfg.trust_proxy, proxy_networks)
        shared = _in_ranges(ip, shared_networks)
        if path.startswith("/.well-known/") or path == "/register":
            if shared:
                allowed, retry_after = shared_discovery_limiter.allow(_SHARED_KEY)
            else:
                allowed, retry_after = discovery_limiter.allow(_limit_key(ip))
            if not allowed:
                return JSONResponse(
                    {"error": "rate_limit_exceeded", "retry_after_seconds": retry_after},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )
            return await call_next(request)
        if shared:
            allowed, retry_after = shared_limiter.allow(_SHARED_KEY)
        else:
            allowed, retry_after = limiter.allow(_limit_key(ip))
        if not allowed:
            usage.limited()
            return JSONResponse(
                {"error": "rate_limit_exceeded", "retry_after_seconds": retry_after},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        # Zustandslos, ohne eigenständigen Ereignisstrom. Wie beim SDK
        # zuerst Host und Origin prüfen, dann den GET ohne Rechenplatz beenden.
        if path == cfg.path and request.method == "GET":
            denied = await transport_guard.validate_request(request)
            if denied is not None:
                return denied
            return Response(status_code=405, headers={"Allow": "POST"})
        if request.method == "POST":
            # Erst den ganzen Body lesen, dann einen Rechenplatz nehmen: ein Client, der den Body
            # zurückhält, darf keinen der wenigen Plätze blockieren. Eigene Größengrenze, weil der
            # Body hier vor der Prüfung der MCP-Bibliothek ankommt (auch chunked, ohne Länge).
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > cfg.max_request_body_bytes:
                return JSONResponse({"error": "payload_too_large"}, status_code=413)
            try:
                body = await asyncio.wait_for(
                    _read_body_capped(request, cfg.max_request_body_bytes), cfg.body_timeout_seconds
                )
            except TimeoutError:
                return JSONResponse({"error": "request_timeout"}, status_code=408)
            except _BodyTooLarge:
                return JSONResponse({"error": "payload_too_large"}, status_code=413)
            except ClientDisconnect:
                return Response(status_code=400)
            request._body = body  # Starlette reicht den gelesenen Body an die App weiter
        # Das Tagesbudget deckelt die Kosten der Werkzeuge: es zählt nur Anfragen an den MCP-Pfad,
        # und Claudes gemeinsamer Ausgang hat ein eigenes, das Direktclients nicht leeren können.
        if path == cfg.path:
            allowed, retry_after = daily_limiter.allow(_SHARED_KEY if shared else "direct")
        else:
            allowed, retry_after = True, 0
        if not allowed:
            usage.limited()
            return JSONResponse(
                {"error": "daily_limit_reached", "retry_after_seconds": retry_after},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        busy = JSONResponse(
            {"error": "server_busy", "message": "Too many concurrent requests; retry shortly."},
            status_code=503,
            headers={"Retry-After": "2"},
        )
        # Nur die drei teuren Werkzeuge zählen. Eine 2D-Anfrage darf
        # weder deren Kontingent verbrauchen noch hinter 32 davon warten.
        nonlocal heavy_requests
        heavy = path == cfg.path and request.method == "POST" and _uses_heavy_slot(body)
        if heavy:
            if heavy_requests >= 2 * cfg.max_concurrent:
                return busy
            heavy_requests += 1
        try:
            return await run_limited(request, call_next, ip, busy)
        finally:
            if heavy:
                heavy_requests -= 1

    async def run_limited(request, call_next, ip, busy):
        if semaphore.locked():
            if cfg.queue_wait_seconds <= 0 or waiting[0] >= cfg.max_queued:
                return busy
            waiting[0] += 1
            try:
                await asyncio.wait_for(semaphore.acquire(), timeout=cfg.queue_wait_seconds)
            except TimeoutError:
                return busy
            finally:
                waiting[0] -= 1
        else:
            await semaphore.acquire()
        token = _EMBED_NETWORK.set(hash(_limit_key(ip)))
        try:
            return await call_next(request)
        finally:
            _EMBED_NETWORK.reset(token)
            semaphore.release()

    app.add_middleware(BaseHTTPMiddleware, dispatch=pilot_guards)

    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if response.headers.get("content-type", "").startswith("text/html"):
            # 'self' für Skripte: der Proxy ergänzt die Datenschutzseite um sein Skript für die Kontaktadresse.
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; base-uri 'none'; "
                "frame-ancestors 'none'",
            )
        return response

    # Zuletzt hinzugefügt = außen: auch die Abweisungen der Limits tragen die Köpfe.
    app.add_middleware(BaseHTTPMiddleware, dispatch=security_headers)

    async def server_error(request: Request, exc: Exception) -> Response:
        # Starlettes ServerErrorMiddleware liegt außerhalb jeder registrierten Middleware:
        # ohne diesen Handler ginge die 500-Antwort ohne die Köpfe hinaus.
        return PlainTextResponse(
            "Internal Server Error",
            status_code=500,
            headers={"Strict-Transport-Security": "max-age=31536000", "X-Content-Type-Options": "nosniff"},
        )

    app.add_exception_handler(Exception, server_error)
    app.state.usage = usage
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    cfg = RemoteConfig.from_env()
    install_log_privacy(cfg.tools)
    logging.getLogger(__name__).info(
        "Starting chempane remote MCP server on %s:%s%s (rate=%s/%ss, max_concurrent=%s, tools=%s)",
        cfg.host,
        cfg.port,
        cfg.path,
        cfg.rate_limit_requests,
        int(cfg.rate_limit_window_seconds),
        cfg.max_concurrent,
        ",".join(cfg.tools),
    )
    app = create_remote_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")


if __name__ == "__main__":
    main()
