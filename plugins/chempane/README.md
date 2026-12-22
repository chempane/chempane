# chempane

chempane draws publication-style 2D chemical structures directly inside Claude. The plugin connects to the [hosted read-only chempane server](https://mcp.chempane.com/mcp), backed by RDKit, and renders interactive skeletal structures with highlighted functional groups, molecular formula, molar mass, projection views (all-H, Fischer, Haworth, chair) and a Study mode. The same server also draws reaction schemes and lab graphics and does lab calculations.

## Use it

Ask Claude to draw a compound by its English or IUPAC name, or paste a SMILES string. The structure appears in the conversation as an interactive panel: select a functional group to see where it sits in the molecule, ask for a Fischer, Haworth or chair view where the compound has one, or open Study mode to test yourself on the name and the groups. The plugin needs no account, no sign-in and no key.

## Example prompts

1. *"Draw caffeine as a skeletal formula."*
2. *"Draw aspirin and show me its functional groups."*
3. *"Draw the molecule from this SMILES string: c1ccccc1O"*
4. *"Show beta-D-glucose as a Haworth projection."*

## Data flow and privacy

- **Remote endpoint:** The plugin connects to the hosted chempane server (run by the provider Fly in Frankfurt, Germany, and reached through Cloudflare as a reverse proxy). It is read-only and writes no files on your computer.
- **What is sent:** Only the tool call arguments: compound names, SMILES strings, numbers, formulas, short texts such as labels, titles and conditions, and display options. It never receives your conversation, your files or your account details.
- **Typed structures stay on the server:** A SMILES or InChI string you provide is parsed, laid out and rendered in memory on the server and sent to no external database.
- **Compound names:** Systematic names are read on the server first. To look a name up or to cross-check that reading, the name can be sent to [PubChem](https://pubchem.ncbi.nlm.nih.gov) (United States National Institutes of Health) and to the [NCI Chemical Identifier Resolver](https://cactus.nci.nih.gov). To recognise protein and enzyme names, which the server does not draw, the name can also be sent to [UniProt](https://rest.uniprot.org).
- **No storage, no tracking:** The server keeps no database, no user accounts, no cookies and no drawing history. Recently resolved names are kept in server memory (up to 512) for at most 24 hours; older entries are removed with the next request, and all of them when the server restarts. Full details: [privacy policy](https://mcp.chempane.com/privacy).

## License

Apache-2.0. Unofficial open-source project, not affiliated with Revvity (ChemDraw) or Anthropic.

## Support and service terms

The [connector guide](https://github.com/chempane/chempane/blob/main/docs/remote-connector.md) has more examples, the limits of the hosted service and what it does not draw. Report issues through [project support](https://github.com/chempane/chempane/issues). The [terms of use](https://github.com/chempane/chempane/blob/main/docs/remote-terms.md) apply to the hosted service.
