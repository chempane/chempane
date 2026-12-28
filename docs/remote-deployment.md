# Remote MCP Connector (Pilot)

`chempane.remote` is a standalone, stateless **Streamable HTTP** entrypoint for hosting
chempane as a remote MCP connector (for example behind a reverse proxy for the Claude
Connectors Directory).

It is deliberately separate from the local `chempane` stdio server (`chempane.server`):

- Exposes `generate_molecule` (marked `readOnlyHint: true`) and the embedded panel resource
  `ui://chem-app/index.html` by default. More tools can be switched on by the operator, see
  [Additional tools](#additional-tools-chempane_remote_tools); without the switch nothing changes.
- Writes **no output files**, exposes no local paths, and never registers the local-only actions
  (`save_png`, `load_panel_part`, `export_anki_deck`, `lookup_molecule_data`). `generate_3d` is
  off by default and can be switched on.
- Runs stateless HTTP (`stateless_http=True`) with shared in-memory caches for resolved names and their
  structures (up to 24 hours) and, with `generate_3d`, conformers (up to five minutes).
  Neither cache is tied to a client (see [data flow](#data-flow-privacy-summary)).

## Local start

```bash
uv run python -m chempane.remote
# Health check: http://127.0.0.1:8792/healthz
# MCP endpoint: http://127.0.0.1:8792/mcp
```

## Container start (provider-agnostic)

Build and run the included `Dockerfile` on any container host (Hetzner VPS, Fly.io,
Railway, Render, Azure Container Apps):

```bash
docker build -t chempane-remote .
docker run --rm -p 8080:8080 \
  -e CHEMPANE_REMOTE_ALLOWED_HOSTS="mcp.example.com,127.0.0.1:8080" \
  -e CHEMPANE_REMOTE_TRUST_PROXY=1 \
  chempane-remote
```

For a clean, reviewed checkout, pass `--build-arg CHEMPANE_BUILD_SHA="$(git rev-parse HEAD)"`
when building the container. Compare the optional `build` field on `/healthz` with that full
commit ID after deployment. It records the revision supplied by the builder. The MCP version
continues to identify the installed package.

## Configuration (environment variables)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `CHEMPANE_REMOTE_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Bind address |
| `CHEMPANE_REMOTE_PORT` / `PORT` | `8792` (`8080` in Docker) | Listen port |
| `CHEMPANE_REMOTE_ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*,[::1]:*` | Allowed `Host` headers (DNS-rebinding protection) |
| `CHEMPANE_REMOTE_ALLOWED_ORIGINS` | *(empty)* | Optional allowed `Origin` headers |
| `CHEMPANE_REMOTE_RATE_LIMIT` | `30` | Max requests per client IP per window (outside the shared networks) |
| `CHEMPANE_REMOTE_RATE_WINDOW` | `60` | Rate-limit window in seconds |
| `CHEMPANE_REMOTE_SHARED_RANGES` | `160.79.104.0/21,153.61.216.0/21` | Networks that many users share (Claude proxies tool calls through Anthropic's published egress ranges); counted as one client |
| `CHEMPANE_REMOTE_SHARED_RATE_LIMIT` | `600` | Max requests per window for the shared networks together |
| `CHEMPANE_REMOTE_DAILY_LIMIT` | `50000` | Max requests to the MCP path per 24 hours, once for the shared networks and once for all other clients; a cost ceiling for hosts without a spending limit (`429 daily_limit_reached`) |
| `CHEMPANE_REMOTE_MAX_CONCURRENT` | `4` | Max concurrent requests; further ones wait for a free slot |
| `CHEMPANE_REMOTE_QUEUE_WAIT` | `10` | Seconds a request waits for a free slot before it gets `503` |
| `CHEMPANE_REMOTE_MAX_QUEUED` | `32` | Requests that may wait at once; beyond that `503` at once |
| `CHEMPANE_REMOTE_PROXY_RANGES` | Cloudflare's published ranges | Networks of the proxy in front of Fly; only from these is `CF-Connecting-IP` read as the client address |
| `CHEMPANE_REMOTE_MAX_BODY_BYTES` | `65536` | Max HTTP request body size (64 KB) |
| `CHEMPANE_REMOTE_BODY_TIMEOUT` | `5` | Seconds a client may take to send its request body (`408` after that) |
| `CHEMPANE_REMOTE_REQUIRE_PROXY` | `0` | Set to `1` to answer only requests that arrive from `CHEMPANE_REMOTE_PROXY_RANGES` (`403` otherwise, `/healthz` excepted). Closes the host's own address (`<app>.fly.dev`), which bypasses the proxy. Keep the ranges current: a proxy network missing from the list is locked out |
| `CHEMPANE_REMOTE_TRUST_PROXY` | `0` | Set to `1` only behind a trusted reverse proxy (`X-Forwarded-For`) |
| `CHEMPANE_REMOTE_TOOLS` | *(empty)* | Additional tools, see below. Empty means `generate_molecule` only |
| `CHEMPANE_REMOTE_OPERATOR` / `CHEMPANE_REMOTE_CONTACT` | *(empty)* | Operator name and contact shown on `/privacy`. Set them on the host (for example as secrets), not in the repository; without both the page returns 404 |

The OAuth discovery requests a client sends while connecting (`/.well-known/…`, `/register`, all answered
with 404) have their own window of four times the rate limits above and count against neither the
per-IP limit nor the daily limit. Clients send them in bursts of about 11 per second, and before
this change they used up the per-IP limit before the first tool call.

Rate limits count IPv6 clients per /64 network (IPv4 per address). The daily limit counts only requests to
the MCP path, with separate budgets for the shared networks and for everyone else, so direct clients cannot
use up the budget of users who come through Claude. A POST body must arrive completely within
`CHEMPANE_REMOTE_BODY_TIMEOUT` seconds (default 5, else `408`) and within the body size limit (else `413`)
before the request takes one of the concurrent slots.

When enabled, `generate_3d` runs one request at a time per process, including name resolution.
3D, comparison and mechanism requests together occupy at most three of the four default
request slots. At most two calls can wait for a tool or the shared CPU slot. The wait
deadline from tool entry is 1.5 seconds for 3D and 3 seconds for comparisons and
mechanisms. Excess calls receive a retry message. CPU credit is checked after admission
to the CPU slot and excludes waiting time.
The HTTP queue and rate limits above still apply to every request. Together, these three
tools may have at most twice the configured number of HTTP slots in flight, including
queued calls. Further calls to them receive HTTP 503 with Retry-After before reaching
the tool. This limits delays for other tools during bursts.

Comparisons and 3D calls each have one slot for name resolution. They share one CPU slot
after resolution. A comparison can proceed while 3D looks up a name, and vice versa.

Together, scaffold comparisons and new RDKit embeddings get one CPU second of credit per minute per network per process,
starting with one second. The key uses the same trusted proxy rules as the HTTP limiter
(IPv4 address or IPv6 /64), even for clients in shared egress ranges. Users behind the
same egress address can therefore share a balance. Up to 4,096 balances are held in memory
under hashed keys, separate from structures. Full balances expire on the next embedding
or health check with the CPU slot free. If the table fills, new networks must retry later.

A separate process-wide emergency reserve starts at 16 CPU seconds and recovers at two
CPU seconds per minute. Each comparison or new embedding needs positive credit in both balances to start.
Both are charged for the calling thread's CPU time and measured search worker CPU, including
startup. A hard deadline charges the search budget. Early worker exit triggers one retry
within the remaining search time, with no flat timeout charge.
A running job can overdraw both balances. A refusal identifies the depleted balance and
estimates when it will be positive again. The estimate assumes no further use.
Cache hits and matching PubChem models bypass both balances but still need the free 3D slot.
HTTP processing, name resolution and PubChem retrieval do not spend embedding credit.

Usage: once an hour the server logs one line per tool, for example
`usage hour=2026-12-11T19Z tool=generate_molecule ok=12 error=1 crash=0 limited=0 error_kinds=not_found:1`.
`error` counts tool errors the user sees, `crash` unexpected exceptions, `limited` the requests refused with 429.
Arguments are never logged. A quiet hour's line is written by the next request or by the next `/healthz` call.
Read it with `fly logs -a chempane | grep usage`.

Hard input limits: max 500 characters for `name_or_smiles`, max 120 characters for `label`,
and max 200 heavy atoms per structure.

## Additional tools (`CHEMPANE_REMOTE_TOOLS`)

Empty or unset: the server is exactly the one-tool server above (frozen in
`tests/__snapshots__/remote/tools.json`). Otherwise a comma-separated list of tool names, or `all`.
`generate_molecule` is always included; an unknown name stops the server at startup. The list is
set in `fly.toml` for the public server (the rollout list below); for your own deployment setting it is a deliberate operator step.

The rollout list in this checkout contains 20 tools and is frozen in
`tests/__snapshots__/remote/tools-live.json`. Verify the live deployment separately.

```text
generate_molecule,generate_reaction,generate_energy_profile,generate_titration_curve,generate_species_distribution,predict_spectrum,calculate_ph,generate_spectrum,generate_tlc,generate_calibration_curve,generate_pk_curve,generate_dose_response,calculate_solution,calculate_content,calculate_pharmacokinetics,calculate_lab,generate_3d,compare_molecules,generate_mechanism,generate_protein_or_antibody
```

Remove the last entry for 19 tools or the last three for 17 tools. Remove `generate_3d` as well
for the 16-tool fallback frozen in `tests/__snapshots__/remote/tools-ohne-3d.json`.
The explicit list keeps future additions disabled until reviewed. The `all` setting enables
every supported tool, currently 20 including the optional protein viewer, frozen separately in `tests/__snapshots__/remote/tools-all.json`.

| Tool | Limits per call (on top of the 500/120-character input limits) |
|---|---|
| `generate_molecule` | 200 heavy atoms; one result of at most 110,000 characters in both modes, see [Result size](#result-size-of-generate_molecule) |
| `generate_protein_or_antibody` | Name up to 120 characters, one request at a time, 1 MiB decoded per download, 1,500 residues, two structures cached by ID. Rotatable ribbons drawn by a small WebGL2 renderer (`ui/src/protein/ribbonEngine.js`), without Mol* or ligands; the directory requires panel pages under 2 MB. Linux requires 80 MiB available (minimum of MemAvailable and cgroup v2 headroom excluding inactive file cache). Missing both readings returns a retry message. Parsing and rendering share the comparison and 3D slot and CPU credit. Downloads share a 19.5 s deadline and never hold the CPU slot. Recognizable sequence and structure inputs are rejected locally. Any other text entered as a protein name may reach UniProt, including unrecognised sequences. Primary human gene symbols that also parse as SMILES (such as CBS) are treated as genes in this field. Partial structures show the number of residues displayed against the UniProt length when available. A UniProt accession or a full suggestion selects an entry by accession alone. On its own, an entry that is also a valid SMILES (C1CCC1) is rejected locally, and human gene symbols shaped like accessions (B4GAT1, P2RY12) are treated as genes. The returned primary accession must match. The server caches up to 128 UniProt responses of at most 64 KiB each by hashed request for up to 24 hours in memory. HTTP 429 pauses uncached UniProt queries for the Retry-After interval (default 60 seconds, at most 15 minutes). Empty result lists are cached for 5 minutes. After curated names and input checks, short uppercase symbols (2–6 letters or digits), ATP5F1A, ATP5F1B and p53 use an exact human gene lookup. A unique human gene synonym identifies the primary symbol. Name lookup checks exact Swiss-Prot short names as well as full names. Unless a species is given, it searches reviewed human entries before the worldwide search. A suffix alone never selects a variant outside the curated examples. Competing recommended names take precedence over a synonym. Ambiguous names return up to four suggestions from reviewed records or a curated family prompt. Searches check up to 25 records per query. Search suggestions can include related proteins and precursors. For a dynamic PDB choice the server tries up to three distinct entries under the same deadline. It flags a displayed chain below 30 residues or 15% of the UniProt length as a short fragment and a longer chain as a possible fusion or tag. It also flags residues outside the mapped interval and possible N-terminal precursors when annotated cleavage lengths allow the comparison. Unlabelled short peptides can resemble symbols and reach UniProt. |
| `generate_3d` | 80 heavy atoms; embedding stops after 10 s plus a 5 s fallback |
| `compare_molecules` | Exactly two structures, at most 60 explicit atoms each, two optional labels of up to 40 characters each, title 120. Common scaffold search timeout 1 s. If both structures have rings, ring bonds only match other ring bonds |
| `generate_mechanism` | Exactly two substrates, at most 30 heavy atoms total and 30 explicit atoms per structure. Step 0 shows the overview |
| `generate_reaction` | 6 species, 60 heavy atoms in total, conditions 200 characters each, no file formats |
| `generate_energy_profile` | 9 points (also for the catalyzed path), labels and unit 40 characters, title 120 |
| `generate_titration_curve` | 6 pKa values, indicator name 40 characters; number ranges as locally |
| `generate_species_distribution` | 6 pKa values, labels 40 characters; number ranges as locally |
| `predict_spectrum` | 200 heavy atoms; text answer |
| `calculate_ph` | 6 pKa values; number ranges as locally; text answer |
| `generate_spectrum` | 20 peaks, peak labels 40 characters, title 120 |
| `generate_tlc` | 6 lanes, 12 spots in total, lane and spot names 20 characters, mobile phase and detection 40, title 120 |
| `generate_calibration_curve` | 20 standards, 20 unknown signals, axis labels 40 characters, substance 120 |
| `generate_pk_curve` | drug name 120 characters; the plot itself stops at 40 doses as locally |
| `generate_dose_response` | unit 40 characters, drug name 120 |
| `calculate_solution` | formula 120 characters, 6 reactants with their masses; text answer |
| `calculate_lab` | One method per call, up to 500 points for peak integration, 200 for reaction and titration series. See [method examples](tools.md#quantitative-laboratory-methods) for units. Text only. |
| `calculate_content` | 20 measurements, 20 reference titrations; text answer |
| `calculate_pharmacokinetics` | number ranges as locally; text answer |

What changes with the switch:

- Every panel result is one compact JSON block under 110,000 characters, measured like
  `tests/test_result_size.py`. A result above that is refused with a message, never shortened;
  `load_panel_part` does not exist here. `generate_molecule` first shrinks its result step by step
  (see below).
- Panel results carry `remote: true` and `remoteTools` (the active list). The panel shows a button
  that calls a tool only when that tool is in the list (3D, Apply coefficients, follow-up buttons);
  the data tab, Anki and "save as file" stay off. Without the switch the field does not exist.
- Export PNG copies to the clipboard; if the host blocks it, the panel asks the host for a download
  (`ui/download-file`, only when the host reports the `downloadFile` capability). Without either it
  reports an error: the sandboxed panel cannot download a file on its own.
- `generate_3d`, `generate_reaction`, `compare_molecules`, `generate_mechanism` and `predict_spectrum` resolve names
  like `generate_molecule` (same recipients, see below); the other tools take numbers, short texts
  (labels, titles, conditions) and, for `calculate_solution`, chemical formulas, which are read on
  the server and sent nowhere. `tests/test_smiles_privacy.py` checks every hosted tool.
  A protein name is refused instead of being looked up.
- The server instructions describe the areas of the active tools; the log filter keeps the names of
  the active tools only.
- The privacy page (`/privacy`) lists what the active tools receive (numbers, labels, conditions,
  formulas) and that these stay on the server; without the switch its text is unchanged.
- The server accepts one comparison and one mechanism request at a time per process.
  The shared waiting limits above apply. The comparison skips
  the local scaffold cache. A canceled search returns an error. Mechanisms use the seven
  local families, keep the supplied titles without looking up structure identifiers and
  refuse unsupported pairs or failed drawings. Both tools compact SVG and require the
  full response to fit below 110,000 characters. Mechanism follow-ups on structures
  check the actual partner and drawing size before offering a button. This automatic
  check runs only for structures of up to 11 explicit atoms. After 50 ms it starts no
  further drawings. A drawing already in progress can finish. Larger structures can
  still be submitted directly to the mechanism tool.

A new hosted tool needs its own description in `chempane/remote.py` (references to other
tools are added only when active), per-call limits, a file-free builder in `chempane/server.py`,
an entry in `_RECEIVES` for the privacy page and a case in `tests/test_smiles_privacy.py`.
Review the `all` snapshot diff before updating it with
`UPDATE_REMOTESNAP_ALL=1 uv run pytest tests/test_remote_tools.py -k mit_allen_werkzeugen_ist_eingefroren`.
The rollout and fallback snapshots remain separate.

## Starter prompts

The server lists MCP prompts as one-click examples, each a fixed user message that names one panel tool:
`draw_caffeine` (`generate_molecule`), `plot_acetic_acid_titration` (`generate_titration_curve`),
`draw_esterification` (`generate_reaction`) and `plot_phosphoric_acid_species` (`generate_species_distribution`).
The two other examples in the rollout list are `compare_alcohols` (`compare_molecules`) and `show_sn2` (`generate_mechanism`).
A prompt is listed only when its tool is active, so without `CHEMPANE_REMOTE_TOOLS` only `draw_caffeine` remains.
Prompts take no arguments: `prompts/get` carries no user input, and the privacy page stays complete.

## Result size of `generate_molecule`

Claude Desktop shows no panel once a tool result passes about 150,000 characters, and the result
travels twice (`structuredContent` plus the same JSON in the text block, which stays as a fallback
for hosts that drop `structuredContent`). With or without the switch, every `generate_molecule`
result is one piece of at most 110,000 characters, measured like `tests/test_result_size.py`
(`chempane/remote_budget.py`, `tests/test_remote_size.py`). The server takes the first step that fits:

1. **Full, in fewer characters.** The text block is compact JSON. The SVG drops line breaks and the
   unused `bond-N atom-N` classes and writes shorter path data: a step is relative only where the
   browser, which reads path numbers in single precision, lands on exactly the same point as with
   the absolute value; otherwise it stays absolute. Consecutive paths share their style through
   groups (common width on an outer group, common colour on an inner group or the path), in the
   same form as before — a `style` stays a `style`, a `fill` attribute stays an attribute — because
   the panel's dark mode recolours by that form. Atom coordinates are rounded to 0.1, the precision
   of the drawing. `chempane/ui/src/utils/darkMode.e2e.mjs` renders raw and compact drawings in
   Chromium with the panel CSS, light and dark, and expects 0 differing pixels.
2. **Skeletal formula on click.** If a view was requested (`view="all_h"` …), the skeletal drawing
   behind it is left out; the panel's 2D button fetches it through `viewRequest`.
3. **Without atom lists.** The picture is complete, but hovering atoms and marking functional groups
   in it are off; `message` says so to the panel and the model.
4. **Skeletal formula instead of the view.** A view that does not fit even without its atom list is
   replaced by the skeletal formula, with the reason in `message` (then again without atom list).
5. **Refusal** with the size and what helps: a smaller molecule, another view, or the local server.

Stereo and isomer pick lists keep their preview pictures when all of them fit, otherwise none
(the isomers themselves always go out). Measured on 11.12.2026 (HTTP body, server without switch):
aspirin 23,581 → 10,106 characters, atorvastatin with All H 157,172 → 57,994, vancomycin
206,184 → 77,560 (all full), the eight previews of an aldopentose 97,210; a 200-atom alkane with
All H shows the skeletal formula instead; 200 heavy atoms with a heteroatom at every other position
is refused (210,186 characters even when compact), and so are the two 495-character test inputs
with charges and isotope labels.

## Data flow (privacy summary)

1. **Client → Remote server (`POST /mcp`):** Receives only the tool arguments
   (`name_or_smiles`, optional display/view flags; with `CHEMPANE_REMOTE_TOOLS` also the
   numbers, labels, conditions and formulas of the switched-on tools). The server never reads
   chat history or host files. Only the name lookups and 3D requests described below contact other services.
2. **SMILES or InChI entered alone:** Parsed, laid out, analysed for functional groups and rendered to SVG
   entirely in-memory with RDKit inside the container. No outbound network call is made for these inputs.
   Keep display text in `label`. In mixed input, a letters-only SMILES of five or more heavy
   atoms is refused, and one of any size is refused next to a label word such as `batch`. An underscore
   separates tokens. Unrecognised input such as `CCO reference`, `PhCCNMe` or
   `CCCCNCCClbatch7` can be sent in full as a name.
3. **Compound names:** Resolved first offline via OPSIN (if Java is available in the image);
   to look a name up or to cross-check that reading, only the compound name is sent to PubChem and
   the NCI Chemical Identifier Resolver, and to UniProt to recognise proteins and enzymes.
   With `generate_3d` enabled, the server may also send the InChIKey derived from a compound
   name to PubChem for 3D coordinates. This does not apply to a structure entered on its own.
4. **Storage & logs:** No user profiles and no drawing history. Up to 512 resolved compound names
   and their structures stay in memory for up to 24 hours; expired entries are removed with the next
   request, the host's health check included. With `generate_3d`, up to 64 conformers (including
   structures from typed inputs) are cached in memory without labels or client addresses for up to five
   minutes. The next 3D request or health check removes expired entries. If OPSIN has to fall back to its slower mode, the name is
   written to a temporary file and deleted right after reading. Logs go to stderr at `INFO`
   level without logging molecule inputs.

## Verification

```bash
uv run pytest tests/test_remote_server.py tests/test_remote_freeze.py tests/test_remote_tools.py
npm --prefix chempane/ui run test:remote        # without the switch
npm --prefix chempane/ui run test:remote:tools  # `all`, rollout and fallback without 3D, every tool once in the panel
```

## Monitoring

`.github/workflows/server-waechter.yml` checks the hosted server every 15 minutes with
`scripts/server_waechter.py`: `GET /healthz` must return 200, an MCP `initialize` on `POST /mcp` must
return 200 with a `serverInfo.name`, and `tools/list` must contain `generate_molecule`. `/healthz` alone
is not enough, because it stays at 200 while `/mcp` refuses requests with `429 daily_limit_reached`.
Each check is retried twice before it counts as failed; `429 daily_limit_reached` and
`429 rate_limit_exceeded` are reported as separate states. A failure opens one GitHub issue with the
label `server-waechter` (state, failed check, HTTP status, time in UTC, no response bodies). The issue gets
a comment only when the state changes and closes itself after the next successful check. The check runs
from a GitHub IP, so it does not see whether the shared limit for Claude's egress network is full.
Run it by hand with `python3 scripts/server_waechter.py https://mcp.chempane.com`.
