# Migration to geosciml4china 0.2.0

## DecisionStore v1 → v2

0.2.0 writes `geosciml4china/decision-store/v2`. Existing v1 stores remain readable through the
legacy loader; no source-vector or old-product rewrite is required.

V2 makes already-computed evidence explicit and hash-protected:

- native width / visual level / attribute level / level relation;
- pre-inheritance segment semantics;
- structured evidence votes;
- auxiliary verdict, vote weight, strength, group count and weak-member references;
- fault-name semantic validation;
- explicit feature-negation conflict references.

A v1 store can still drive compatibility conversion. Running `prepare` in a new isolated project root
creates v2; do not overwrite a frozen v1 epoch merely to change its schema label. Hash verification
covers both record payloads and the complete store.

## Portable sheet roots

Previous development defaults contained machine-specific `D:` paths. Clean 0.2.0 defaults are:

```text
<CURRENT_WORKING_DIRECTORY>/.geosciml4china/<sheet-key>
```

They are placeholders, not bundled data locations. Override with:

- `G4C_ROOT_<KEY>`;
- `~/.geosciml4china.toml`;
- explicit `Sheet` registration in Python;
- `g4c probe --root ... --key ... --register` for onboarding.

Update development/diagnostic scripts separately; they are intentionally not included in the clean archive.

## A25 exact relation rulings

Count-only portrait changes are insufficient. An accepted A25 update uses
`data/a25_relation_adjudications_<key>.json` with:

- `geosciml4china/a25-relation-adjudications/v1` schema;
- exact sheet key;
- prior relation-count and sorted-relation-ID SHA-256;
- exact accepted/rejected relation IDs and evidence.

When preparing a new isolated JWD root, copy the accepted ruling before final verification and epoch signing.
Do not change `EXPECT` merely to suppress a warning.

## Reproducing verification

Use this release's `src`, not the former working package, in PYTHONPATH. Run the test suite and any
production verification in a new output root. Preserve existing GML/Lite, DecisionStore and GeoPDF products.
Formal GeoPDF is a separate, scale-confirmed delivery step.
