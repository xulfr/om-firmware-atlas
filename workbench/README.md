# Firmware research workbench

For developers and agents studying OM / Olympus firmware. It is not part of the camera-owner website and
the Atlas itself never needs it. It turns the Atlas's firmware inventory into a working research
environment:

- the official update files, verified against the Atlas digests;
- a Ghidra project per firmware, analysed with one generic, pinned recipe;
- exports of every function: address, extent, name, Ghidra Function ID hashes, callers, callees, strings,
  data references and pseudocode;
- a private SQLite index over those exports, and a separate public index over the Atlas and every research
  repository it cites, with each firmware address those files mention;
- a Gortex graph of the Atlas and research repositories (code, docs sections and text, searchable across all
  of them), optionally a private Gortex graph of the pseudocode, and MCP servers for agents.

Restoring from a private cache and generating from scratch produce the same layout. The cache only saves
time.

## Start without firmware

The public research alone answers a lot, and takes about a minute and 2 GB of disk. It needs only Python and git,
on any system:

```sh
pip install -r requirements.txt
python workbench/workbench.py setup --research-only
python workbench/workbench.py query search "boot loop" --scope research --fw om3-1100
python workbench/workbench.py query map 0x6005ce6b --fw em5-iii-1700    # the same routine in other bodies
```

`python workbench/workbench.py doctor` checks what this computer has and says what is missing.

## Set up

Needs Python 3.10+ with PyYAML (`pip install -r requirements.txt`), git, curl, tar, unzip, about 10 GB of
disk per three firmware, and 4 GB of RAM per parallel analysis. On Linux x86-64 the toolchain installs
itself (Ghidra 11.4.2, Temurin JDK 21, the MN103 module, Gortex, all pinned in
[config/toolchain.json](config/toolchain.json)). On Windows use WSL2; analysis does not run on Windows itself. On
macOS or ARM install Ghidra 11.4.2, a JDK 21 and Gortex
yourself, set `GHIDRA_HOME`, `JAVA_HOME` and `GORTEX`, then run `python workbench/workbench.py toolchain`:
it adds the pinned MN103 module to that Ghidra (git clone, copy into `Ghidra/Processors`, compile with
`support/sleigh`) and records it. `JAVA_HOME` must be the directory that holds `bin/java`; on macOS that
is the bundle's `Contents/Home` (`/usr/libexec/java_home -v 21` prints it for an installed JDK). A JDK unpacked
at `<workspace>/runtime/jdk-21.0.9+10` takes precedence over `JAVA_HOME`, and its macOS `Contents/Home` is
found automatically.

```sh
python workbench/workbench.py setup --camera "OM-5 Mark II" --camera OM-3
python workbench/workbench.py status
```

`setup` does this for each selected firmware, skipping any step that is already done:

1. If a private cache is configured and holds a compatible snapshot, restore it (seconds to a minute).
2. Otherwise find the update file (private stock folder, `--stock-dir`, `$OMFW_STOCK_DIR`, `~/Downloads`)
   or download it from OM's update server, which serves only each body's current release. The SHA-256
   must match the Atlas record, or the workbench's labelled observation where the record has none; a firmware
   with neither is marked `unverified` in its state.
3. Decode the container, expand the main program, import it at its runtime base and run full analysis
   (15-40 minutes per firmware), then export (2-5 minutes).
4. Load the exports into the private index; clone or update the research repositories for those cameras
   and index them, including their Gortex graph (`--no-gortex` skips it). `--firmware-graph` also builds a
   private Gortex graph of the pseudocode. With a private cache, both graphs and the research index are
   restored from it first and then brought up to date.

Selection: `--camera` takes a camera name, Atlas id or model code (`"OM-5 Mark II"`, `om5-ii`, `E148`);
`--firmware` takes an Atlas firmware id (`om5-ii-1100`). Without either, everything the Atlas lists. One
firmware failing never stops the others; `setup` then lists it as `incomplete` and exits with code 1. Run
several analyses at once with `--jobs 2` or `3` if memory allows. Interrupted runs resume: rerun the same
command.

## Where things are

The workspace is `~/.cache/om-firmware-workbench` (override with `OMFW_WORKBENCH`). It must be outside
every git repository; the workbench refuses otherwise.

| Path | Content | Distribution |
|---|---|---|
| `private/stock/` | OM's update files | never |
| `private/analysis/<firmware>/projects/` | Ghidra project | never; private cache only |
| `private/analysis/<firmware>/export/` | functions, calls, strings, pseudocode, `meta.json` | never; private cache only |
| `private/analysis/<firmware>/inventory.json`, `state.json` | components, hashes, base, step state | private |
| `private/index/workbench.sqlite` | firmware-derived index | never |
| `private/gortex-home/` | Gortex graph of pseudocode | never |
| `public/repos/` | research repositories (shallow clones) | already public upstream |
| `public/index/research.sqlite` | public research index | only for licensed repositories |
| `public/gortex-home/` | Gortex graph of public research | as above |
| `runtime/` | public toolchain | public software |

## Ask questions

```sh
W="python workbench/workbench.py"
$W query function 0x60631f63 --fw em5-iii-1700    # Ghidra facts, Atlas records, research, cross-body candidates
$W query code atlas_fopen --fw em5-iii-1700       # pseudocode (names from Atlas records start with atlas_)
$W query equivalents atlas_malloc --fw om3-1100   # the same routine in other bodies (candidates)
$W query map 0x6005ce6b --fw em5-iii-1700         # the same thing in other bodies, from public address tables
$W query refs 0x62ce5864 --fw om3-1100 --span 16  # functions that use a variable, string or table
$W query path 0x60518573 --to 0x60518381 --fw om3-1100    # shortest direct-call path
$W query research 0x60518615 --fw om3-1100        # public files mentioning addresses in this function
$W query patches 0x60518615 --fw om3-1100         # the same, limited to patch, hook and release files
$W query search '"LOOKS.BIN"' --scope research    # FTS5 over research | decomp | strings
```

An address argument means the function that contains it. Answers are JSON and label every relation:

| Label | Meaning | Treat as |
|---|---|---|
| `ghidra` | Ghidra's reference manager in the analysed project | evidence about the binary, incomplete (indirect calls, unreached code) |
| `atlas` | a reviewed Atlas record names this address for this firmware | sourced research |
| `fid-exact` | equal Ghidra Function ID full and specific hashes | strong candidate, verify |
| `fid-full` | same instruction shape, different constants | candidate, verify |
| `string-anchor` | each function is the only user of the same string in its firmware | candidate, verify |
| `address-map` | a public cross-model table (om-emu) pairs an address in each function | candidate, verify |
| `text-mention` | an address string in a public file of a project for this camera | lead: check the file's firmware version, and its `scope` |
| Gortex `calls`, `similar_to`, `semantically_related` | re-parsed or inferred from pseudocode | navigation only |

A mention's `scope` says how it was tied to the camera. `camera`: the project covers one camera, or the
file's path or a per-model table (`E147: { ... }`) names it. `project`: the project covers several cameras and
nothing says which one the address belongs to, so it may be another's. `camera` mentions come first.

`query search` returns the best matches first. With `--scope research`, `--fw` keeps only the repositories
that cover that camera, the general tools and the Atlas.

`query map` reads om-emu's port tables: 2,000 to 3,900 addresses per body, for one firmware file each, 18 bodies and
the OM-1 they are written against. It needs no firmware. om-emu writes main-program addresses from `0x50000000`; the
workbench converts them to the runtime addresses the Atlas uses, for `map` and for `research`. When an address is not
in the tables, the answer gives the nearest ones that are. `query refs` sees direct references only, not access through
a computed pointer.

Empty results mean "not in the current analysis", never "absent from the firmware".

### When to go deeper than the index

The exports answer "where, who calls, what is similar, who wrote about it". Open Ghidra (or GNU
`objdump -m am33-2`) when a result will become a patch, a hook or a claim: exact instruction bytes and
operands, call-frame setup, indirect call targets, data-table extents, whether an address is padding, or
anything the pseudocode marks with `unaff_`, `extraout_` or a failed decompile. The project is at
`private/analysis/<firmware>/projects/` and opens read-only with
`analyzeHeadless <dir> <firmware> -process main.bin -readOnly -noanalysis`; caduceus-om5's
`tools/ghidra/query.py` scripts work on it unchanged.

### Searching the research repositories

Two indexes cover the same public files and answer different questions:

- **Gortex** (`om-research-graph` below): "where is this implemented" and "which document discusses this".
  `search_symbols` finds definitions in code across all repositories; with `corpus: "docs"` it ranks
  Markdown *sections* for a natural-language question ("Live ND boot loop" returns the Live ND and boot
  sections of three projects); `search_text` greps every file and reports the enclosing symbol.
- **The workbench FTS index** (`query search --scope research`, `query research`, `query patches`):
  every mention, every firmware address each file mentions, scoped to the projects of the camera whose
  firmware you are studying, and linked to the function that contains it.

## Agents and MCP

Any agent can use the CLI. For MCP clients, the workbench server and Gortex (one instance per scope):

```json
{"mcpServers": {
  "om-workbench": {"command": "python", "args": ["workbench/workbench.py", "mcp"]},
  "om-research-graph": {"command": "python", "args": ["workbench/workbench.py", "mcp", "--server", "gortex", "--scope", "public"]},
  "om-firmware-graph": {"command": "python", "args": ["workbench/workbench.py", "mcp", "--server", "gortex", "--scope", "private"]}
}}
```

Do not commit such a file into a public repository with private paths in it, and never expose the
private servers over a network.

## The private cache (optional)

```sh
$W cache configure https://github.com/OWNER/PRIVATE-REPO   # stored in the workspace, never in a repository
$W cache status
$W setup --camera OM-3 --save                              # generate if needed, then save
$W cache save --firmware om3-1100
$W cache save-bundle research                              # research index + research Gortex graph
$W cache save-bundle firmware-graph                        # the private pseudocode Gortex graph
```

`OMFW_PRIVATE_CACHE` overrides the configured remote. Saving checks GitHub's view of the repository and
refuses a public one; when visibility cannot be checked it needs `--confirmed-private`. Snapshots are
branches `workbench/<firmware>/<compat-key>/g<NNNN>` with a `.tar.gz` split into 95 MB parts and
`manifest.json` pushed last; restore checks every part, the stock and program SHA-256 and the function
count. The compat key covers the recipe and toolchain, so a recipe change makes old snapshots
incompatible rather than silently stale. In Claude Code cloud sessions the cache repository must be
attached to the session.

## Keeping up to date

```sh
$W update                         # new Atlas firmware records, new OM releases, changed research repositories
$W update --apply                 # refresh links to Atlas records, re-sync and re-index only the repositories that changed
                                  # and list the firmware addresses they newly mention, with the
                                  # analysed function each falls in
$W update --apply --analyse-new   # also set up firmware records that are new to this workspace
$W status --remote                # coverage, failures, cache contents and upstream freshness (--json for programs)
$W clean                          # leftovers of restores and installs; --apply deletes them
```

Repositories that have not changed are not indexed again.

`setup` and `index` also refresh the links to Atlas records, so pull the Atlas and rerun either to see new
records. Seeds and `atlas_` names change only with a new analysis. An analysis exported before December 2026 records
only the outer extent of a function in several parts and at most 64 data references per function; `analyse --firmware
ID` exports it again, after a new analysis if its seeds changed.

Automation: run `update` on a schedule only where the workspace is private. Never run firmware steps in
public CI: CI logs, caches and artefacts are public. The Atlas's own scheduled freshness job stays
firmware-free.

## Contributing findings

Findings go back to the Atlas through its normal routes ([AGENTS.md](../AGENTS.md)): publish the work
in your own project, then add a source and, for an address, a reference record scoped to camera,
firmware and address space. Reference records are what the workbench links to functions and uses as
analysis seeds, so a merged record improves every later analysis. Cite a Ghidra observation as
`method: static-analysis` and say which recipe and toolchain produced it. Never put pseudocode, firmware
bytes or decompiled listings in a record, issue or PR; addresses, names and your own explanation are fine.

## Known limits

- `flat-main/1` maps the whole expanded main image: padding between sections is mapped and overlays are not separated.
  A body-specific recipe (caduceus-om5's E148 native sections) is more precise for placement work.
- Validated on ten firmware in November 2026. The E-M10 Mark IV, E-M1X, E-PL3 and OM-1 Mark II have not been analysed
  yet. The E-PL3's processor lacks the AM33 instructions the recipe assumes, so check its results with care.
- E-PM2: the container stops parsing after the main component.
- The same pins on Linux reproduce an analysis exactly; Windows and Linux differed for E148. Compare `meta.json` counts
  when mixing analyses.
- Gortex graphs record absolute paths, so a cached graph is reused only in a workspace at the same path.
- Cloud sessions cannot delete branches: old cache generations stay until pruned from a local clone.

## Files

- [workbench.py](workbench.py): CLI. [wb/](wb/): catalogue, acquisition, container decoding, analysis,
  indexes, queries, address tables, cache, Gortex, health checks, MCP.
- [ghidra/](ghidra/): `WbSeed.java` (seeds from Atlas records) and `WbExport.java` (one-pass export).
- [config/](config/): toolchain pins, labelled observations, analysis overrides and where public address tables are.
- [VALIDATION.md](VALIDATION.md): dated measurements. [Decision 0010](../maintenance/decisions/0010-research-workbench.md):
  why the workbench is separate and what may be published.
- Tests: `tests/test_workbench.py` in the Atlas suite (no firmware or Ghidra needed), and
  `tests/test_workbench_pipeline.py`, which runs everything from decoding to a cache round trip on made-up
  firmware: `OMFW_PIPELINE_TEST=1 python -m unittest tests.test_workbench_pipeline`. It installs the toolchain on
  first use, then takes under a minute. The Workbench workflow runs it when a pull request touches the workbench.
