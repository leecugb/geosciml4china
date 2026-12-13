# Changelog

## 0.3.1rc4 — 2026-12-13

Local submission-validation candidate. No public release or archive DOI is implied.
Current full source regression: 875 passed and one skipped.

### Cross-era native age codes

- Preserve complete intervals and explicit era-rank coverage for juxtaposed
  cross-era units such as `P3T1g` and `E3N1t`, and for native `+` age composites.
- Keep genetic suffixes such as `(Qp3-Qh)eol+pl`, formation suffixes such as
  `Pt1K`, same-system composite stages and role-aware `QλP1` resolution distinct
  from cross-era age evidence.
- Use complete era-rank coverage in the GZBD whole-missing-stage predicate,
  removing ten false `gap=99` discontinuity proposals in K45C001004 while
  retaining seven cases with explicit qualifying predicates.
- Add the default-off `G4C_ABLATE=cross_era` control for same-version comparison
  against the frozen prefix-only parser. This is a development-visible parser
  repair, not an independent blind accuracy evaluation.

## 0.3.1rc3 — 2026-12-12

### Native-first attitude semantics

- Decode native Subgraph geometry before host and code-prior rules. Unresolved
  graphic forms no longer acquire concrete GZBD/GZBBGA products from review
  candidates.
- Add rotation-independent fold-hinge geometry recognition and emit linear
  attitudes as GeoSciML `Lineation` with `trend/plunge`. The east-initial native
  CCW convention is shared by calibration, Lite and semantic rendering.
- Keep pending attitude proposals `unassessed` instead of treating the words
  “待裁定/未裁定” as adjudicated confidence.
- Preserve exact linear trend through Lite and rendering adapters; integer
  `symbolRotation` is display-only and is not used to recover exact measurements.

### Public package

- Refresh installation, public replay, configuration and verification guidance.
- Remove named author and collaborator metadata from package-facing files.
- Current full source regression: 827 passed and one skipped.

### Native double-tick rotation evidence

- Derive missing double-tick rotation bases from decoded SLIB geometry instead of applying one implicit north-directed default to every variant. Horizontal and vertical variants now retain their actual native initial axes.
- Preserve explicit registered, geometry-earned and glyph-registry conventions above SLIB-derived defaults.
- Record `rotation_convention`, `rotation_base` and `rotation_source` in fault-auxiliary products for auditable direction evidence.
- Generalize the same rule to any number of straight parallel SLIB strokes, including three-line complex glyphs, without assigning a geological role from geometry alone.
- Record `slib_axis_status` and `slib_initial_azimuths`; non-parallel, curved, closed and undecodable shapes remain explicitly unresolved rather than receiving invented directions.
- Add sheet-scoped 098 `categories`/`category_aliases` declarations with fail-closed validation, allowing native `断层辅助` lines to reach shape evaluation without changing the default `断层性质` contract.
- Preserve `_line_aux_slip` and native `LDZOFBB098.WL` hook references in strike-slip DecisionRecords; malformed hook tables fail closed instead of producing untraceable resolved labels.
- Require an explicit dashed family for 推测断层 at both direct and codebook-inheritance gates. Quaternary cover, signatures and code frequency cannot substitute for line style, and dot-short pulsating-contact lines do not qualify as inferred-fault evidence.
- Allow explicitly declared `code_level_parent_only` semantics for product inheritance while excluding parent rulings from MLE and preserving segment-level direction refinements.
- Add validated `direction_policy` contracts for directional and parent-only strike-slip models, rejecting contradictory direction semantics instead of silently changing code meaning.
- Add WT auxiliary-category and 098 category census outputs without changing the legacy first-compatible profile selection.
- Stop rejected activity candidates from generating new codebook or inheritance conflicts while retaining gate history and all other independent contradictions.
- Make decisive native visual semantics the first authority for inferred, normal, reverse, thrust and strike-slip fault products; names and codebook priors become validation rather than overrides.
- Allow guarded pure-dashed visual evidence to enter MLE as `visual_semantics`, while code-level signatures remain validation-only and are excluded from independent samples.
- K44C001003 isolated replay corrected 31 false near-parallel flags to 23 perpendicular and eight high-angle relations, increased valid attitude combinations from six to 24, preserved GZBD/GZBBGA DecisionRecords and passed dual-root replay with PASS 31 / WARN 1 / FAIL 0.
- Full regression after the repair and geometry generalization: 827 passed, one skipped.

## 0.3.1rc2 — 2026-12-07

Archival release candidate. Native MapGIS inputs and historical products remain read-only.

### Semantic conversion and evidence provenance

- Added unified codebook product inheritance for missing and conflicting evidence, with `product_basis`, `evidence_status`, `segment_semantic`, `codebook_semantic`, sample counts and inheritance-conflict reasons.
- Prevented inherited products from re-entering MLE samples and added typed projection validation for status, source, fallback type, conflicts, sample size and decision hash.
- Added role-aware geological-unit resolution using native code, terminal era, unit name and layer role. QλP1 now resolves through compatible P1 evidence instead of a false Quaternary reading.
- Preserved strict temporal intervals, depositional-gap counter-evidence and MapGIS structure-quality exclusions.
- Prevented failed or mismatched graphic atoms from being resurrected through retained visual status or family.

### Products and verification

- Added GML/Lite product-basis and conflict provenance fields, A31 accounting and explicit `codebook_product_exclusions.json` ledgers.
- Updated public synthetic replay to PASS 32 / WARN 0 / FAIL 0 and added exclusion-hash comparison.
- Added regression coverage for unified inheritance, conflict preservation, provenance tampering and robust unit-age resolution.
- Kept automatic ductile-fault recognition as an application module rather than the core conversion contribution.

### Packaging

- Versioned this archival candidate as 0.3.1rc2 and updated quickstart install and verification instructions.
- Third-party scientific-resource redistribution terms remain a separate public-release gate; a successful build does not grant redistribution rights.

## 0.3.1rc1 — 2026-12-03

Archival release candidate. No geological evidence threshold, valid
DecisionRecord payload, codebook semantic or native input was intentionally
changed.

### Safety and fail-closed behavior

- Confined desktop manifest layer paths to validated WT/WL/WP basenames inside
  the project, including save recovery, document loading, saving and export.
- Prevented desktop export into the original native source or project tree.
- Sanitized inherited `G4C_ROOT_*` values for desktop jobs and pinned execution
  to the validated project root.
- Separated epoch hash integrity from GeoPDF certification eligibility.
  Hash-valid FAIL epochs remain auditable but cannot produce certified GeoPDF.
- Made certified GeoPDF rendering read-only with respect to epoch GML, Lite and
  style products; ordinary preview style regeneration remains available.
- Made malformed or unreadable TOML configuration fail with an actionable path.
  Relative roots now resolve from the configuration file. Environment root
  overrides remain highest priority.
- Required an explicit compatibility option when public conversion is asked to
  run with a wholly missing DecisionStore.
- Rejected DecisionStore sheet mismatches and duplicate feature identities.
- Treated present but unreadable or structurally invalid conflict CSVs as errors
  instead of an empty conflict set.
- Required profile-declared entity tables before final calibrated
  materialization, without changing initial two-phase materialization.

### Packaging and public API

- Added a lightweight single version source and `g4c --version`.
- Added strict `g4c sheets`/`g4c data` argument handling and complete required
  scientific-resource validation.
- Declared Python 3.10 `tomli`, direct Pillow, test and release extras.
- Made desktop help independent of PySide6 and added an actionable missing-extra
  error for actual GUI launch.
- Removed import-time forced Matplotlib Agg selection and made heavy render
  exports lazy; actual rendering retains the established headless/font setup.
- Added Apache-2.0 license text, citation, notices, explicit sdist inputs and a
  clean archival-build verification path.

### Verification boundary

Public synthetic tests, private native-sheet regression and independent
geological accuracy are separate evidence classes. A successful package build,
replay or render is not independent geological validation.
