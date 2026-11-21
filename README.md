# geosciml4china 0.2.0 — clean semantic-calibration release

`geosciml4china` calibrates legacy MapGIS geological maps into auditable GeoSciML 4.1 products.
This clean source snapshot contains the current graphic-library, self-supporting-reasoning,
immutable-decision and empirical-codebook pipeline without development logs, caches, diagnostic
scripts, raw JWD/NGAC vectors or isolated output directories.

## Current semantic pipeline

```text
MapGIS native graphics / attributes / topology
→ graphic-library evidence (line form, width, Subgraph identity)
→ self-supporting geological reasoning
   (flanking units, ages, topology, fault entities, a–b–a assemblies,
    hook-head direction and host wall, fault-name semantics)
→ immutable feature DecisionRecord
→ empirical MLE codebook over non-empty segment semantics only
→ frozen DecisionRecord + codebook
→ GeoSciML GML + Lite → verification / semantics-driven rendering
```

Segment decisions outrank code-level majority labels. Unknown features remain explicit non-results,
do not enter `N(k,z)` or its denominator, and are never backfilled from a codebook majority class.
Native vectors and native codes are not rewritten.

## Main 0.2.0 contracts

- DecisionStore **v2** for newly prepared projects; v1 stores remain read-compatible.
- Fault/contact visual families, width levels and auxiliary evidence remain separate axes.
- Weak auxiliary assemblies have real vote weights and frozen strength provenance.
- Explicit feature negation cannot be swallowed by broad-category compatibility.
- Reactivated/active fault verification branches are explicitly reachable.
- A25 expert relation rulings bind exact relation IDs and the previous relation-set hash.
- Conversion consumes the frozen store without refitting semantics.
- Default sheet roots are portable and remain overridable by environment or user TOML.

## Installation

Python 3.10+ is required. The full MapGIS→L0/L1 pipeline also needs the full `pymapgis` working tree
(`semantics` and `rendering` subpackages), not only the minimal PyPI reader distribution.

```bash
python -m pip install -e /path/to/mapgis2shp
python -m pip install -e /path/to/geosciml4china-0.2.0
```

For a source checkout without installation:

```bash
PYTHONPATH="/path/to/geosciml4china-0.2.0/src;/path/to/mapgis2shp/src" \
python -m pytest -q /path/to/geosciml4china-0.2.0/tests
```

On Windows, use `;` between PYTHONPATH entries; on POSIX, use `:`.

## Sheet registration and use

No developer-machine absolute path is required. Register a sheet with `g4c probe --register`,
`G4C_ROOT_<KEY>`, or `~/.geosciml4china.toml`. Portable defaults live under
`.geosciml4china/<sheet>` below the current working directory and normally contain no data until configured.

```bash
g4c prepare --sheet mykey
g4c convert --sheet mykey
g4c verify --sheet mykey
g4c epoch --sheet mykey
```

Rendering requires an explicitly confirmed output scale. Formal delivery uses strict, all-vector GeoPDF:

```bash
g4c render --sheet mykey --scale-denominator 250000 --confirm-scale --geopdf
```

PNG and ordinary PDF are previews, not scale-certified products.

## JWD verification scope

The clean snapshot is verified independently from its own `src` directory. The accompanying
`VERIFICATION.json` records the actual test count, production root, DecisionStore hash and epoch.
The JWD acceptance baseline is 32 PASS / 0 WARN / 0 FAIL after exact acceptance of nine A25 relations.
This is single-sheet product verification, not a claim of universal cross-sheet geological accuracy.

## Release contents

- `src/geosciml4china/` — formal package and bundled schemas/vocabularies/style resources;
- `tests/` — unit, contract, negative and package-boundary tests;
- `docs/ARCHITECTURE.md` — current concise architecture;
- `docs/MIGRATION.md` — v1/v2 and path migration;
- `docs/audits/` — selected semantic and production audits;
- `VERIFICATION.json` and `MANIFEST.sha256.json` — release evidence and file integrity.

No original JWD/NGAC vectors, formal GeoPDF, raw session transcript or unrelated manuscript products
are distributed in this archive.

## Known limits

Cross-sheet blind validation, probability calibration/full EM, 27 isolated-b specific refusal
explanations and formal GeoPDF re-signing for the latest epoch remain follow-up work. Category
empirical MLE must not be misrepresented as a fully calibrated probabilistic model.
