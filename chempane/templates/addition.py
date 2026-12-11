"""Addition template: HX to an alkene (Markovnikov).

Die Schritte sind der Substratweg (mechanism_substrate) mit dem Beispiel aus OpenStax 7.7 (Abb. 7.8):
2-Methylpropen + HBr über das tertiäre Kation zu 2-Brom-2-methylpropan.
"""

from chempane.mechanism import MechanismTemplate
from chempane.mechanism_substrate import build_steps
from chempane.templates import register

ADDITION_HX_TEMPLATE = MechanismTemplate(
    id="addition_hx",
    name="Electrophilic addition of HX",
    example="2-methylpropene + hydrogen bromide",
    category="addition",
    substrate_pattern="[CX3]=[CX3]",
    nucleophile_pattern="[Cl,Br,I;H1]",
    steps=build_steps("addition_hx", ["CC(C)=C", "Br"]),
)

register(ADDITION_HX_TEMPLATE)
