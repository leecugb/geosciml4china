# 0.2.0 clean-release notes

This is a clean engineering snapshot of the current JWD-validated semantic-calibration pipeline.
It is not a claim that all map sheets or all geological interpretations are universally solved.

## Cleanliness criteria

- Formal `src` and `tests` only, plus curated release documentation.
- No `__pycache__`, `.pyc`, logs, diagnostic one-off scripts or `.pytest_cache`.
- No `.wl/.wt/.wp`, PDF, PNG, manuscript or existing production output directory.
- No developer-machine absolute source path in formal package Python files.
- File-level SHA-256 manifest and deterministic ZIP entry ordering/timestamps.
- Tests and JWD production verification run against the release directory itself.

## Statistical and geological scope

Segment-level weighted evidence assembly is not a fully probabilistic likelihood model. Code-level
category frequencies are empirical MLE over eligible, non-empty segment decisions. Unknown and
weak evidence remain visible. Small-sample codebooks and mixed semantic axes still need external
calibration and multi-axis refinement.

## Delivery scope

The archive is source software and documentation. It does not redistribute original JWD/NGAC vectors,
their formal maps, a new formal GeoPDF or the raw interactive session log. Source data licenses and
sheet-specific adjudications must be supplied independently.
