# geosciml4china

**面向 MapGIS 图件的可审计地质语义解析、转换与语义可视化组件**

GeoSema is an independent project that provides visual-semantic support for
MapGIS-like geological data whose interpretation depends on expert visual reading.
`geosciml4china` builds on mapgis2shp and GeoSema for geological semantic parsing,
data conversion and semantic-rendering visualization. mapgis2shp provides native
vector parsing and native SLIB visualization. GeoSema currently contributes
reviewed knowledge, standard learning and evidence assets through curated,
versioned package data; its public Atlas is not a production runtime dependency.
GeoSciML conversion remains controlled by the frozen codebook, without creating
a parallel semantic channel.

## Project overview

Auditable conversion of legacy Chinese MapGIS geological maps to GeoSciML 4.1,
lightweight GeoJSON products, semantic cartography and verification evidence.

The package does more than change file formats. Native codes, graphics,
annotations and geological context can disagree, and visually associated
features may have no explicit data-level relation. geosciml4china separates
native-evidence parsing from geological interpretation, retains uncertainty and
counterevidence, and converts through a frozen, sheet-specific codebook without
modifying native MapGIS inputs.

## Core contract

**Native graphics are the first information source for semantic interpretation.**

`mapgis2shp` decodes native vectors and the original graphic libraries before
host, code or prior-knowledge rules are evaluated. A resolved native form can
support a direct `visual_semantics` decision. An unresolved form cannot acquire
a concrete product type merely from its host unit or a `code_prior` suggestion.
Review candidates remain available for audit, but their formal product is empty
unless an independent admissible ruling resolves them.

```text
Authorized MapGIS working copy + SLIB
  → native vector, style, annotation and relation decoding
  → evidence and consistency evaluation
  → immutable DecisionRecords
  → frozen codebook decision_products
  → GeoSciML 4.1 + nine Lite views
  → semantic rendering and verification
```

### GRG and GeoSema boundaries

The Geospatial Regex Grammar (GRG) is an evidence interface, not the conversion
hinge. It evaluates declarative descriptor constraints and returns candidates,
constraint results, grammar hashes and native references. Its current production
attachment is the attitude-only `graphic_grg` evidence envelope. The descriptor
comes from the established attitude classifier, so the result is not independent
geometric corroboration and does not enter DecisionRecord semantics, codebook,
GML or Lite.

**The codebook remains the sole geological conversion bridge.** Native visual
candidates, Atlas assets and draft/pending knowledge must pass their declared
review and promotion gates before they can influence a production rule.

Operational verification, pixel comparison, hash equality and dual-root replay
are engineering evidence. They are not independent proof of geological truth,
universal generalization or inter-rater reliability.

## What the package provides

- Python `>=3.10`, a `src`-layout package and the `g4c` command-line interface.
- Eleven-layer native MapGIS projects, plus optional `LDZOFBB098.WL`.
- Native-to-L0 conversion and semantically materialized L1 products.
- Native-first visual semantics for line styles, subgraph geometry, rotations,
  annotations and composite spatial relationships.
- Planar attitudes through `Foliation` and graphic-resolved linear attitudes,
  including fold-hinge measurements, through `Lineation` with `trend/plunge`.
- Immutable feature-level DecisionRecords for supported GZBD, GZEEB and GZBBGA
  domains, with explicit `resolved`, `review` and `unresolved` states.
- A sheet-specific codebook as the sole semantic conversion bridge.
- Deterministic inheritance for missing or conflicting evidence, while keeping
  inherited products outside MLE calibration and direct segment evidence.
- GeoSciML 4.1 GML and nine Lite GeoJSON views with product-basis, evidence-state,
  conflict and DecisionRecord-hash provenance.
- Role-aware geological-unit age resolution using native code, terminal era,
  unit name and layer role instead of unsafe code-prefix-only interpretation.
- DZ/T 0179 semantic styling, semantic rendering, readback and L1 mirror checks.
- Content-hash epochs linking inputs, calibration, codebooks, GML/Lite, styles
  and verification reports.
- Optional isolated MapGIS working-copy editing through PySide6 and MapLibre.
- Evaluation interfaces that keep operational accounting separate from
  independently labelled evaluation.

## Recent integrity hardening

The current source lane includes focused fixes for the full conversion chain:

- Strike-slip `movementSense` uses the same unique-evidence aggregation as
  calibration. Mixed or unknown directions and explicit feature negation fail
  closed; a valid independent slip component is not erased merely because the
  fault is reverse or oblique.
- Attitude rendering preserves interval, fractional and legal zero dips, and
  distinguishes them from missing or invalid measurements.
- GML controlled terms are checked against Lite by stable feature identifier;
  mirror C6 compares semantics per feature rather than only aggregate counts.
- Styling uses a two-phase sequence: current-WP bootstrap for the build's unit
  source, then final polygon/fault styles from the current Lite products.
- GRG envelopes expose native registry guard rejection explicitly.
- Direct build/verify entry points require the DecisionStore unless legacy
  absence is explicitly enabled. Conditional-inheritance caches are bound to
  side-evidence content, and the pending report contains the frozen review and
  inheritance-conflict queues.

These changes are accompanied by positive/negative regression cases, a public
synthetic replay and a fresh real-sheet dual-root replay. They do not constitute
an independent geological accuracy benchmark.

## GeoSema Atlas resources

Self-contained visual reference pages are available under `docs/atlas/`:

- [Atlas resource index](docs/atlas/README.md).
- [Lithology name–symbol mapping](docs/atlas/lithology-symbol-mapping/index.html):
  74 mappings in five categories, six cross-category duplicate-symbol groups,
  source-page PNG, JSON and CSV.
- [User-ruled semantic SVG collection](docs/atlas/user-ruled-semantic-svg/index.html):
  25 confirmed mappings and one separately retained pending candidate.

These are visual evidence and review assets, not a parallel semantic conversion
channel. Duplicate symbols, custom SVGs, draft mappings and pending candidates
retain their evidence status and are not automatically promoted to the codebook.
The source PDF, local paths and native survey data are not included. File hashes
and validation summaries are recorded in `docs/atlas/resource_manifest.json` and
each resource's `validation.json`.

## Install

From the source directory containing `pyproject.toml`:

```bash
python -m pip install .
g4c --version
g4c data
```

For development and testing:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

`g4c data` validates required packaged XSD, CGI, DZ/T, ICS and fingerprint
resources. A missing or unreadable required resource returns a nonzero status.
The separate `mapgis2shp` dependency is imported as `pymapgis`.

To install from a locally built wheel:

```bash
python -m pip install ./geosciml4china-VERSION-py3-none-any.whl
g4c --version
g4c data
```

## Quickstart without private data

The public example generates a synthetic 11-layer project at runtime:

```bash
python examples/public_smoke.py
```

To retain the generated project and products, provide a new empty directory:

```bash
python examples/public_smoke.py --output /new/empty/public-demo
```

The expected final engineering report is `PASS 32 / WARN 0 / FAIL 0`, with
unchanged native hashes. This is a smoke test, not an independent geological
benchmark.

Run the two-root public replay:

```bash
python tools/replay_public.py --output /new/empty/public-replay
```

The replay compares DecisionRecords, store hashes, codebook semantics and
products, GML, every Lite view, explicit core CSVs and native hashes. Timestamped
metadata and epoch identifiers are compared by their declared semantics rather
than assumed to be byte-identical.

See [the public quickstart](docs/public_quickstart.md) for the complete contract.

## Configure an authorized project

Never use the original native directory as an output workspace. Copy authorized
inputs into a new isolated root and register that root explicitly.

```text
G4C_ROOT_MYSHEET=/path/to/isolated/working/copy
```

The environment variable has highest priority. For persistent configuration,
use `geosciml4china.toml` in the project directory or `~/.geosciml4china.toml`:

```toml
[sheets.mysheet]
code = "YOUR-SHEET-CODE"
title = "Your authorized map sheet"
root = "./isolated-working-copy"
```

A relative root is resolved from the directory containing the TOML file. A
present but malformed or unreadable TOML file is an error. Python 3.10 uses the
declared `tomli` dependency; later versions use `tomllib`.

For a new sheet without a packaged `SheetProfile`, use the same-process
onboarding API so the native probe, runtime profile and verification portrait
remain registered when the pipeline starts:

```python
from geosciml4china import onboard
from geosciml4china.pipeline import run_pipeline

onboard(
    "/path/to/new/isolated/working/copy",
    "mysheet",
    title="Your authorized map sheet",
    code="YOUR-SHEET-CODE",
)
run_pipeline("mysheet")
```

`g4c probe --register` registers only its current process. It does not persist
`PROFILES`, sheet registration or `verify.EXPECT` for a later CLI process; use
`onboard()` as above, or provide an explicit persistent project configuration.
A TOML sheet entry alone does not create a geological profile.

### Native input contract

| File | Theme | Presence |
|---|---|---|
| `LDZOFBB001.WP` | Sedimentary units | CORE |
| `LDZOFBA002.WL` | Geological boundaries | CORE |
| `LDZOFBA003.WL` | Faults | CORE |
| `LDZOFBB099.WT` | Annotations and auxiliary points | CORE |
| `LDZOFBA016.WT` | Attitude observations | CORE |
| `LDZOFBB002.WP` | Volcanic units | CONDITIONAL |
| `LDZOFBB003.WP` | Intrusive units | CONDITIONAL |
| `LDZOFBB004.WP` | Metamorphic units | CONDITIONAL |
| `LDLYAAE002.WP` | Water polygons | CONDITIONAL |
| `LDLYAAE001.WL` | Water lines | CONDITIONAL |
| `LDZOFBA005.WL` | Fold axes | CONDITIONAL |

`LDZOFBB098.WL` is an optional semantic extension, not a twelfth mandatory base
layer. Conditional absence is declared explicitly and cannot silently activate
stale products. Native files, original graphic parameters and SLIB remain
read-only. Adjudications are versioned overlays, not edits to native inputs.

## Prepare, convert and render

```bash
g4c prepare --sheet mysheet
g4c convert --sheet mysheet
g4c render  --sheet mysheet
```

Or use the orchestrated form:

```bash
g4c pipeline --sheet mysheet
```

### Prepare

Performs preflight, native-to-L0 conversion, relation assembly, geological
interpretation, two-phase L1 materialization, gap reporting, codebook
calibration, DecisionStore creation and source-quality accounting.

The first portrait for a newly registered sheet must be reviewed explicitly.
`--accept-portrait` is an intentional acceptance action, not a way to hide
verification failures. Use `--skip-convert` only when reusing the current
native-to-L0 step is deliberate.

### Convert

Consumes the frozen codebook without refitting it. Conversion first creates a
current-WP style bootstrap required by the build's unit source, builds
GeoSciML/Lite, then regenerates final polygon and fault styles from the current
Lite products before verification and epoch sealing. It never uses the previous
run's Lite as the final styling source.

A present DecisionStore without its linked codebook fails closed. Conversion
also stops by default when the entire store is absent. Direct `g4c build` and
`g4c verify` entry points apply the same gate.

A deliberately legacy project can opt into whole-store absence with
`--allow-legacy-missing-decision-store`. This does not permit malformed,
mismatched or partially missing records, and the result is not a current
calibrated snapshot.

### Render

Ordinary rendering produces a scoped preview and performs available L1 mirror
checks. Formal GeoPDF output additionally requires an appropriate CRS, an
explicitly confirmed scale, hash integrity and certification eligibility:

```bash
g4c render --sheet mysheet --geopdf \
  --target-crs <APPROPRIATE-EPSG> \
  --scale-denominator <CONFIRMED-DENOMINATOR> --confirm-scale
```

A hash-valid epoch containing structural FAILs remains available for audit but
cannot be certified. Formal GeoPDF rendering consumes epoch-current GML, Lite
and styles read-only.

## DecisionRecord and codebook

Each evaluated feature in a supported domain has an immutable record containing
native identity, native/calibrated codes, candidates, evidence, semantic value
or suggestion, status, source, relations, conflict references and a decision
hash. Store identity and unique `(domain, feature_id)` keys are validated.

- `resolved`: the declared evidence supports a terminal interpretation.
- `review`: a suggestion may remain for adjudication, but it is not a reliable
  terminal prediction. For GZBD and GZBBGA, its formal product semantic is empty.
- `unresolved`: no reliable terminal semantic is assigned.

The codebook is the sole conversion bridge. It can contain code-level empirical
summaries and hash-linked feature products. Missing or conflicting evidence may
inherit a defined product with explicit `codebook_fallback`, product basis and
conflict metadata. Inherited products never become new MLE samples or direct
segment evidence. Confidence is evidence-graded, not a calibrated probability
of geological correctness.

Counterevidence remains visible even when a name, hard gate, human ruling or
codebook mapping controls the product. Inheritance conflict does not veto
conversion, but it must remain available for confidence and source-quality
review. Existing adjudications must not be reused as independent test truth
without a leakage-free protocol.

See [first visual semantics](docs/first_visual_semantics.md),
[double-tick rotation](docs/double_tick_rotation.md),
[line auxiliary rules](docs/line_auxiliary.md) and
[reproducibility boundaries](docs/reproducibility.md).

## Optional desktop application

```bash
python -m pip install -e ".[desktop]"
g4c-desktop --project /path/to/isolated/project --slib /path/to/SLIB
```

The application edits an isolated MapGIS working copy while keeping the
original source immutable. It provides project/layer/property editing, supported
geometry and vertex editing, undo/redo, working-copy readback, MapGIS export and
isolated prepare/convert jobs.

Feature creation, deletion and reordering are restricted while calibration
sidecars depend on native row numbers. Multi-part editing, polygons with holes,
text WT editing, shared topology, full SLIB-equivalent rendering and external
map upload are outside the current scope. The MapLibre preview is not a
certified GeoPDF.

See [the desktop guide](docs/desktop_app.md).

## Evaluation API

`geosciml4china.semantics.evaluation` separates operational accounting from
independently labelled evaluation:

```python
from geosciml4china.semantics.evaluation import (
    evaluate_selective_semantics,
    operational_metrics,
)

run_metrics = operational_metrics(decision_records)
result = evaluate_selective_semantics(decision_records, independent_gold)
```

The selective evaluator reports coverage, selective risk, resolved precision,
abstention, exact match, a confusion matrix and per-record outcomes. Empty gold,
duplicate decisions and missing decision keys fail closed. Review suggestions
and unresolved records are not reliable terminal predictions.

## Verification

```bash
python -m pytest -q
```

The current source lane reports **949 passed, 1 skipped, 0 failed**. The skip is
`tests/test_td_project_audit.py:20`, caused by its non-materialized private
integration fixture.

A fresh J44C004003 dual-root replay after the integrity repairs reports
`PASS 31 / WARN 1 / FAIL 0` in both roots, with rendering enabled. DecisionRecords,
codebook products, GML, all nine Lite views and rendered PNGs are byte-identical
to the pre-repair reference run; this demonstrates non-target stability, not
independent geological correctness.

The public required lane excludes that private integration module:

```bash
python -m pytest -q --ignore=tests/test_td_project_audit.py
```

Additional release checks cover clean wheel/sdist installation, `pip check`,
CLI and package-data validation, the public example and two-root replay. These
checks establish software and product-contract conformance only.

## Source layout

```text
src/geosciml4china/
  pipeline.py              prepare / convert / render orchestration
  preflight.py             native-input and sheet-identity gates
  calibrate/               native evidence, codebook and decisions
  grg/                     declarative candidate grammar and evidence models
  semantics/               L0/L1, orientation and evaluation
  convert/                 GeoSciML, Lite, verification and epochs
  render/                  semantic styling, rendering and mirror checks
  desktop/                 optional isolated working-copy editor
  testing/                 public synthetic fixture generation
tests/                     unit, integration and product-contract tests
examples/                  no-private-data public example
tools/                     public replay and archival-build tools
docs/                      public, desktop and reproducibility guides
frontend/                  pinned frontend package metadata and lockfile
.github/workflows/         public CI; no deployment step
```

Private survey projects, adjudication workspaces, expert workbooks, generated
artifacts, native vectors, virtual environments, caches, `node_modules` and old
build products are not part of the public source archive.

## License and notices

Original source code: [Apache License 2.0](LICENSE).

Bundled scientific resources and third-party assets retain their original
terms. See [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
before redistribution. Rows marked `review-required` remain public-distribution
blockers under the project's own release gate until their exact upstream terms
are checked and recorded. Software verification does not grant rights over
upstream schemas, vocabularies, standards-derived tables or regional data.

Release procedures: [docs/release.md](docs/release.md).
