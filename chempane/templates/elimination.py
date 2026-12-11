"""Elimination templates: E2 and E1.

Die Schritte sind der Substratweg (mechanism_substrate) mit Lehrbuchbeispielen: E2 mit
2-Brom-2-methylpropan und Ethanolat (ein β-C-Typ, ein Alken), E1 mit 2-Chlor-2-methylpropan in
Wasser (OpenStax 11.10, Abb. 11.22).
"""

from chempane.mechanism import MechanismTemplate
from chempane.mechanism_substrate import build_steps
from chempane.templates import register

E2_TEMPLATE = MechanismTemplate(
    id="e2",
    name="Elimination (E2)",
    example="2-bromo-2-methylpropane + ethoxide",
    category="elimination",
    substrate_pattern="[CX4;!$(C[F])]([#6;!H0])[Cl,Br,I]",
    nucleophile_pattern="[OX1-]",
    steps=build_steps("e2", ["CC(C)(C)Br", "CC[O-]"]),
)

E1_TEMPLATE = MechanismTemplate(
    id="e1",
    name="Elimination (E1)",
    example="2-chloro-2-methylpropane + water",
    category="elimination",
    substrate_pattern="[CX4]([#6])([#6])([#6])[Cl,Br,I]",
    nucleophile_pattern="[OX2H]",
    steps=build_steps("e1", ["CC(C)(C)Cl", "O"]),
)

register(E2_TEMPLATE)
register(E1_TEMPLATE)
