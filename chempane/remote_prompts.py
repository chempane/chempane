"""Startbeispiele des gehosteten Servers als MCP-Prompts — ein Klick, ein Panel.

Anlass (15.12.2026): Viele Installationen, kaum Aufrufe. Ein Startbeispiel schreibt die
Nutzernachricht vor, die ein Panel-Werkzeug mit einem Lehrbuchfall auslöst.

Regeln (tests/test_remote_tools.py, Abschnitt Startbeispiele):
- Registriert wird ein Beispiel nur, wenn sein Werkzeug in der aktiven Liste steht; ohne
  Schalter bleibt also nur das Strukturbeispiel.
- Der Text nennt genau dieses eine Werkzeug beim Namen. Claude Desktop entscheidet vor der
  Werkzeugsuche allein an Namen, ob es sucht; der Name in der Nachricht ist der Hebel, der
  dort greifen kann (ungemessen).
- Keine Argumente: Ein Argument ginge mit prompts/get an den Server, und /privacy nennt
  diese Eingabe nicht. Die Werte des Beispiels stehen fest im Text.
- Beschreiben statt werben, wie bei den Werkzeugbeschreibungen.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

# (Name, Werkzeug, Titel, Beschreibung, Text) in Anzeigereihenfolge.
STARTER_PROMPTS = (
    (
        "draw_caffeine",
        "generate_molecule",
        "Draw caffeine",
        "Draw the structure of caffeine in the panel, with its functional groups.",
        "Draw the structure of caffeine with generate_molecule.",
    ),
    (
        "plot_acetic_acid_titration",
        "generate_titration_curve",
        "Titrate acetic acid with NaOH",
        "Plot the titration curve of 25 mL 0.1 M acetic acid with 0.1 M NaOH.",
        "Plot the titration curve of 25 mL of 0.1 M acetic acid (pKa 4.76) with 0.1 M NaOH "
        "with generate_titration_curve.",
    ),
    (
        "draw_esterification",
        "generate_reaction",
        "Draw an esterification",
        "Draw the Fischer esterification of acetic acid with ethanol as a reaction scheme.",
        "Draw the reaction scheme of acetic acid and ethanol to ethyl acetate and water, "
        "with H2SO4 as catalyst, with generate_reaction.",
    ),
    (
        "plot_phosphoric_acid_species",
        "generate_species_distribution",
        "Phosphoric acid species over pH",
        "Plot which protonation species of phosphoric acid are present at each pH.",
        "Plot the species distribution of phosphoric acid (pKa 2.15, 7.20, 12.35) over pH "
        "with generate_species_distribution.",
    ),
    (
        "compare_alcohols", "compare_molecules", "Compare two alcohols",
        "Highlight the differences between ethanol and propan-1-ol.",
        "Compare ethanol and propan-1-ol with compare_molecules.",
    ),
    (
        "show_sn2", "generate_mechanism", "Show an SN2 mechanism",
        "Show hydroxide reacting with bromoethane in one concerted step.",
        "Show the concerted SN2 mechanism with generate_mechanism using the two SMILES `CCBr` and `[OH-]`.",
    ),
)


def _prompt_fn(name: str, text: str):
    def render() -> str:
        return text

    render.__name__ = name
    return render


def register_starter_prompts(instance: MCPServer, tools: tuple[str, ...]) -> None:
    """Die Startbeispiele registrieren, deren Werkzeug in `tools` steht."""
    for name, tool, title, description, text in STARTER_PROMPTS:
        if tool in tools:
            instance.prompt(name=name, title=title, description=description)(_prompt_fn(name, text))
