# chempane

chempane draws publication-style 2D chemical structures directly inside Claude. The plugin connects to the [hosted read-only chempane server](https://mcp.chempane.com/mcp), backed by RDKit, and renders interactive skeletal structures with highlighted functional groups, molecular formula, molar mass, projection views (all-H, Fischer, Haworth, chair) and a Study mode. The same server draws reaction schemes, energy profiles and lab graphics from your own numbers (titration curves, species distributions, schematic spectra, TLC plates, calibration lines, concentration-time and dose-response curves) and does lab calculations with the working shown (solutions, pH and buffers, content determinations, one-compartment pharmacokinetics).

## Use it

Ask Claude to draw a compound by its English or IUPAC name, or paste a SMILES string. The structure appears in the conversation as an interactive panel: select a functional group to see where it sits in the molecule, ask for a Fischer, Haworth or chair view where the compound has one, or open Study mode to test yourself on the name and the groups. For a reaction scheme, name the reactants and products. For a curve, a plate or a calculation, give the numbers you have (pKa values, Rf values, standards and signals, dose and half-life); the figure appears as a panel, a calculation as text with every step. The plugin needs no account, no sign-in and no key.

## Example prompts

1. *"Draw caffeine as a skeletal formula."*
2. *"Draw aspirin and highlight its ester group."*
3. *"Draw the molecule from this SMILES string, which I paste next."*
4. *"Show beta-D-glucose as a Haworth projection."*
5. *"Draw the esterification of acetic acid with ethanol as a reaction scheme."*
6. *"Plot the titration curve of acetic acid, pKa 4.76, titrated with sodium hydroxide."*
7. *"Draw a TLC plate with three lanes: acid at Rf 0.3, reaction mixture at Rf 0.65 and a co-spot."*
8. *"How much sodium hydroxide do I weigh out for 250 mL of a 0.1 molar solution? Show the working."*

## Data flow and privacy

- **Remote endpoint:** The plugin connects to the hosted chempane server (it runs at the provider Fly in Frankfurt, Germany, and reached through Cloudflare as a reverse proxy). It is read-only and writes no files on your computer.
- **What is sent:** Only the tool call arguments: the compound name or SMILES string with an optional label and display options, and for the other tools the numbers, labels, titles, conditions and formulas you give, including short texts such as a mobile phase or an indicator name. A reaction scheme and the spectrum prediction also receive compound names or SMILES strings. It never receives your conversation, your files or your account details.
- **Typed structures stay on the server:** A SMILES or InChI string you provide is parsed, laid out and rendered in memory on the server and sent to no external database.
- **Compound names:** Systematic names are read on the server first. To look a name up or to cross-check that reading, the name can be sent to [PubChem](https://pubchem.ncbi.nlm.nih.gov) (United States National Institutes of Health) and to the [NCI Chemical Identifier Resolver](https://cactus.nci.nih.gov). To recognise protein and enzyme names, which the server does not draw, the name can also be sent to [UniProt](https://rest.uniprot.org).
- **No storage, no tracking:** The server keeps no database, no user accounts, no cookies and no drawing history. Recently resolved names are kept in server memory (up to 512) for at most 24 hours; older entries are removed with the next request, and all of them when the server restarts. Full details: [privacy policy](https://mcp.chempane.com/privacy).

## License

Apache-2.0. Unofficial open-source project, not affiliated with Revvity (ChemDraw) or Anthropic.

## Support and service terms

The [connector guide](https://github.com/chempane/chempane/blob/main/docs/remote-connector.md) has more examples, the limits of the hosted service and what it does not draw. Report issues through [project support](https://github.com/chempane/chempane/issues). The [terms of use](https://github.com/chempane/chempane/blob/main/docs/remote-terms.md) apply to the hosted service.
