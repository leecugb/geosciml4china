# Geospatial Regex Grammar (GRG)

## Scope

`geosciml4china.grg` is the packaged, evidence-only implementation of the
Geospatial Regex Grammar. It evaluates declarative descriptor constraints and
returns every matching semantic candidate in declaration order. It does not
produce a final geological classification, satisfy evidence gates automatically,
or create GeoSciML products.

The module must remain independent of sheet configuration, calibration,
conversion, rendering, and MapGIS imports. Native decoders and standard-page
matchers supply descriptors through adapters.

## Runtime grammar identity

The runtime grammar is:

`src/geosciml4china/data/geospatial_expressions.json`

It is included through the existing `data/*.json` package-data rule and exposed
as `geosciml4china.data.GRG_EXPRESSIONS`. The file under
`artifacts/dzt0179_pages_archive_20261211/` is a frozen provenance snapshot, not
a runtime search path. New expressions belong in the packaged grammar and must
include tests, native references, ruling status, and evidence requirements.

Grammar identity is SHA-256 over canonical JSON with UTF-8, sorted keys,
unescaped non-ASCII text, and compact separators. Any grammar content change
changes `grammar_hash` and all derived evidence references.

## Public API

```python
from geosciml4china.grg import get_default_grammar

grammar = get_default_grammar()
matches = grammar.evaluate(descriptor)
for match in matches:
    print(match.expression_id, match.semantic, match.evidence_ref)
```

Each `ExpressionMatch` preserves:

- expression ID, semantic label, and tag;
- full grammar hash and expression evidence URI;
- all native library references, including fill-pattern references;
- ruling reference and evidence-gate text;
- `evidence_gate_status="not_evaluated"`;
- actual, expected, and matched values for every serialized constraint.

An empty result is explicit. The core evaluator has no legacy semantic fallback.
The SLIB driver's separate legacy branch remains outside GRG and must not be
reported as a GRG match.

`grg.ranking.composite_score()` reproduces the matcher-v11 arithmetic. Its
finite semantic adjustments are ranking penalties, not hard exclusions.

## Attitude evidence integration

The first production vertical slice is limited to GZBBGA attitude Subgraphs.
`calibrate.grg_adapter` translates established visual forms from the existing
attitude classifier into descriptors. Consequently, this attachment is not an
independent geometric validation of that classifier.

`GraphicSemanticResolver.attitude()` attaches a canonical
`geosciml4china/grg-evidence/v1` envelope to the existing `GraphicEvidence`.
The existing attitude calibration writer serializes it as `graphic_grg` in
`_attitude_calibration.csv`. Existing DecisionRecords already reference this
CSV by feature ID, so no additional product channel is needed.

The envelope records grammar identity, descriptor provenance, candidate
expressions, and per-constraint results. It does not enter `graphic_candidates`,
`semantic`, `status`, `visual_family`, Codebook semantics, GML, or Lite.
DecisionRecord arrays and decision hashes therefore remain unchanged when only
the evidence envelope is added.

Currently translated forms are `strike_dip`, `double_strike_dip`, and
`wavy_strike_dip`. Other forms return `not_applicable`. In particular, a fold
hinge receives no invented expression. Ambiguous bedding and gneissic matches
remain multiple candidates. Production-unreleased cleavage and fissure semantics
must remain unresolved regardless of any future candidate attachment.

GRG failures are isolated in an `error` envelope. They must not turn a valid
native Subgraph result into `decode_failed`.

## Strike-slip descriptor consistency

The strike-slip candidate requires exactly one above-rail and one below-rail
lateral marker, with directions forming exactly `{left, right}`. The raw pair
above-left/below-right derives `sinistral`; above-right/below-left derives
`dextral`. A supplied or cached `strike_slip_sense` cannot override contradictory
raw directions. Same-direction, missing, empty, unknown, duplicated-side, and
extra-marker inputs fail closed. A valid match still has `status=candidate` and
`evidence_gate_status=not_evaluated`; this consistency check is not semantic
promotion or independent geological validation.

## Native registry guard consistency

GRG expression matching is evaluated together with the native registry outcome.
When a symbol fingerprint or form guard rejects the native evidence, the envelope
uses `status=guard_rejected`; the raw expression outcome is retained separately
as `match_status`, with `native_evidence_status` and `native_guard` recorded.
Candidates remain visible for audit, but a rejected native symbol must not appear
to be an ordinary `matched` result. This does not change the established product
side guard or promote any candidate.

## Ablation and replay

`G4C_ABLATE=grg` disables only GRG evaluation and serialization. It does not
disable native decoding, established attitude classification, registry guards,
DecisionRecords, Codebook, GML, or Lite. Resolver cache keys include both the
ablation state and grammar hash.

With GRG enabled, the intended calibration difference is the added
`graphic_grg` evidence column and the hashes/epoch values derived from that CSV.
With GRG ablated, pre-GRG calibration columns and semantic products must remain
byte-identical. Any other semantic difference is an unexpected drift.

## Current limits

- The executable evaluator primarily compares flat descriptor fields. Documentary
  operators such as parallelism, exact offset, and attachment side are not all
  implemented as relational predicates.
- Some expressions overlap and return ambiguous candidates.
- Pattern matching retains partial primitive-set intersection and unevaluated
  color or evidence requirements.
- The attitude adapter depends on established visual-form classification and
  does not independently recover all native geometric relations.
- Engineering replay and candidate attachment do not establish independent
  geological accuracy or cross-sheet semantic generalization.

## Tests

- `tests/test_grg_core.py`: loading, validation, dynamic expressions, ambiguity,
  strike-slip raw-direction consistency and failure-closed negatives, native
  references, canonical hashes, and ranking arithmetic.
- `tests/test_grg_attitude_integration.py`: real SLIB attitude symbols, no
  semantic override, ablation/cache isolation, error isolation, CSV round-trip,
  and unchanged decision fusion.
- `tests/test_grg_guard_consistency.py`: registry mismatch changes the envelope
  to `guard_rejected` while preserving the raw match for audit.
- Existing attitude, graphic, DecisionStore, Codebook, and full-suite tests are
  mandatory regression evidence.
