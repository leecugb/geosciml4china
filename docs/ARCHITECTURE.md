# geosciml4china 0.2.0 architecture

## Authority and evidence flow

1. **Native evidence** — MapGIS geometry, attributes, line styles, widths, Subgraph geometry and names.
2. **Visual interpretation** — structural visual families and explicit non-results; no native style rewriting.
3. **Self-supporting reasoning** — host units, ages, exact/near-shared topology, fault entities,
   auxiliary assembly, direction gates, hook-head/host-wall parsing and stratigraphic context.
4. **Feature DecisionRecord** — immutable, hash-verified semantic decision plus evidence provenance.
5. **Codebook fitting** — empirical label distributions by native code over eligible segment decisions only.
6. **Frozen conversion** — GML/Lite consume the same store; conversion does not refit semantics.
7. **Verification and portrayal** — XSD/business assertions, source-quality ledgers and GeoSciML-only rendering.

## Independent axes

- Visual family and candidates are not final product labels.
- Fault type, evidence reliability, movement sense, tectonic history and scale level require separate evidence.
- Segment-level semantic decisions are not codebook majority votes.
- `candidate`, `confirmed` and `unresolved` describe different MapGIS source-quality states.
- `review_required` is a review state, not an implicit product-semantic override.
- A product-level human override, if introduced later, must be explicit and must not delete visual evidence.

## Refusal and quality rules

- Unknown segments do not enter codebook frequencies or denominators.
- Isolated/unassembled auxiliary points do not fabricate normal/reverse movement.
- Missing hook-head/host-wall evidence does not fabricate strike-slip direction.
- Exact shared topology outranks proximity-only buffering.
- Broad-category compatibility cannot erase an explicit feature negation.
- Structural/assembly failures are FAIL; expert-portrait differences and legitimate unresolved evidence are not
  silently relabelled as pipeline failures.

## Package boundaries

`pymapgis` supplies native format and graphic-library parsing. `geosciml4china` owns calibration,
DecisionRecords, codebooks, GeoSciML assembly, verification and semantic portrayal. Frozen historical
`geosciml/` and `geosciml_render/` copies are not part of this clean release.

See `docs/audits/` for implementation audits and `docs/MIGRATION.md` for v1/v2 and path migration.
