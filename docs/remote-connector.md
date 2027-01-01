# chempane as a connector in Claude

The hosted chempane connector draws chemical structures, compares pairs of molecules and shows reaction
schemes and mechanisms inside a Claude conversation. It also draws lab graphics and shows the steps in lab calculations. It needs no
installation, no account and no API key. For the local server with all tools, see the
[README](../README.md).

## Add it

In Claude, open the [Connectors directory](https://claude.ai/customize/connectors) (sidebar: **Customize**, or
**Plugins** if the sidebar shows that instead), select **Add → Add custom connector** and enter

```text
https://mcp.chempane.com/mcp
```

No sign-in is required. chempane is also listed as a plugin in the Claude directory: search for
"chempane" there and add it instead of entering the address.

## Use it

Ask for a structure in your own words:

- `Draw caffeine.`
- `Draw aspirin.`
- `Draw lactic acid from this SMILES string: C[C@@H](O)C(=O)O`
- `Show beta-D-glucose as a Haworth projection.`

Claude calls the tool **Draw a structure** and shows a panel with the 2D structure, molecular formula
and molar mass. Select a functional-group chip to highlight the group in the drawing. The **Study** tab
hides the name so you can quiz yourself, and the buttons under the structure continue the conversation.

The other tools work from what you give them:

- `Compare ethanol and propan-1-ol side by side and highlight the differences.`
- `Show the SN2 mechanism of bromoethane and hydroxide with curved arrows.`
- `Show menthol as a rotatable 3D model.`
- `Draw the esterification of acetic acid with ethanol as a reaction scheme.`
- `Draw an energy profile: reactants 0, transition state 85, products -40 kJ/mol.`
- `Plot the titration curve of 25 mL 0.1 mol/L acetic acid (pKa 4.76) with 0.1 mol/L NaOH.`
- `Draw a TLC plate with three lanes: acid at Rf 0.3, reaction mixture at Rf 0.65 and a co-spot.`
- `Which IR bands should aspirin show?`
- `How much NaOH do I weigh out for 250 mL of a 0.1 mol/L solution? Show the working.`
- `Loss on drying: the empty vessel weighs 20.000 g, with sample 22.000 g and after drying 21.750 g.`

## Tools

| Area | Tools |
|---|---|
| Draw | Draw a structure · Show a 3D structure · Compare two structures · Draw a reaction scheme · Draw a reaction mechanism · Show a protein or antibody |
| Lab graphics | Draw an energy profile · Plot a titration curve · Plot a species distribution · Draw a spectrum · Draw a TLC plate · Plot a calibration curve · Plot a concentration-time curve · Plot a dose-response curve |
| Look up | Predict IR bands and NMR signals |
| Calculate | Calculate a pH · Calculate a solution · Calculate a content · Calculate pharmacokinetics · Analyze quantitative lab measurements (60 methods) |

Figures, predictions and calculations appear as a panel in the conversation. A calculation shows its result,
any warning and every step; pick a step to ask Claude about it. Claude also gets the full working as text.
In computed curves, **Change values** redraws the curve with a different concentration, pKa, dose or interval.

## What it does and does not do

- Twenty tools, all read-only: the server writes nothing to your computer. **Export PNG** in the panel
  copies the picture to the clipboard or, where Claude allows it, offers a download.
- Compound names should be English or IUPAC; Claude translates other languages before calling.
- Structures above 200 heavy atoms are refused. The other tools have limits per call as well
  (for example 6 species in a reaction, 6 lanes on a TLC plate, 20 peaks in a spectrum); a request
  above a limit is refused with a message, never cut.
- Spectra, plates and curves are drawn from the numbers you give (an energy profile also from a
  schematic template without numbers). The server measures nothing and looks up no spectra.
- A 3D model is built for structures of up to 80 heavy atoms. The server builds one model at a time;
  other 3D requests that arrive while it is busy get a message to retry shortly.
  New calculations have a separate allowance per network (IPv4 address or IPv6 /64).
  People using the same outgoing address, including through a shared service, share that allowance.
  A large calculation can use several minutes of credit. If that happens the message gives
  an estimated wait. A separate server-wide limit protects other tools during sustained load.
  Reusing a cached model or fetching a matching PubChem model costs no calculation credit.
- A comparison takes two structures with up to 60 explicit atoms each. The search for a common
  scaffold stops after one second. When possible, the drawings align on that scaffold.
  Highlights show changes in connectivity and bond order. Check stereochemistry separately.
- A mechanism takes two substrates with at most 30 heavy atoms in total and 30 explicit atoms each.
  Supported families are SN1, SN2, E1, E2, HX addition to an alkene, Fischer esterification and
  basic ester hydrolysis. Both comparisons and mechanisms must fit in a result under 110,000 characters.
- A protein or antibody appears as a rotatable 3D ribbon model, up to 1,500 residues, from the PDB
  or, if no experimental structure is available, as a predicted AlphaFold model. Give a name with the species,
  such as "human insulin", or a human gene symbol. Family names such as "actin" may need a more specific
  name. The result names the entry and, where the full length is known, how much of the protein is shown.
  Without WebGL2 the panel shows a flat backbone trace. Bound groups such as heme are shown only by the local
  server, which also writes image files.
- The hosted connector has no separate database lookup tool, SVG or CDXML files or Anki export. Those are in the local server.

## Limits

The server is a free community service. It limits requests per minute and per day; when a limit is
reached it answers with an error and Claude tells you to try again later.

## Privacy

What the server receives, sends on and stores is described at
<https://mcp.chempane.com/privacy>. A structure entered on its own as SMILES or InChI is sent to no other service.
Keep labels separate. Comparison labels, the mechanism family and the selected step stay on the server. Mixed input may be sent in full as a compound name to PubChem,
the NCI Chemical Identifier Resolver and UniProt. The server keeps no drawings in a database or file.

## Unofficial

chempane is an open-source project (Apache-2.0). It is not affiliated with Revvity, the maker of
ChemDraw, or with Anthropic.

## Support and service terms

Report issues through [project support](https://github.com/chempane/chempane/issues). The [terms of use](https://github.com/chempane/chempane/blob/main/docs/remote-terms.md) apply to the hosted service.
