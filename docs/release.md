# Release preparation

The release target is an archival candidate, not an automatic publication.

## Local build

Use a new empty staging and output directory. Never reuse `build/`, egg-info or
old wheels as release evidence.

```bash
python -m pip install -e ".[test,release]"
python tools/prepare_release.py --output /new/empty/release-output
```

The release tool uses an allowlisted clean source copy, builds fresh sdist and
wheel archives, checks required and forbidden members, and records source and
artifact hashes. It does not upload anything.

## Two acceptance decisions

- `artifact_verification`: source tests, clean build, archive content, isolated
  installation and public replay.
- `public_distribution_clearance`: author/citation metadata and redistribution
  terms for every required scientific resource.

A successful build does not resolve copyright or redistribution rights. Rows
marked `review-required` in `THIRD_PARTY_NOTICES.md` keep public distribution
blocked until their exact terms are verified.

## Independent installation and replay

After `prepare_release.py` succeeds, install both archive types and verify the
installed package, not the source tree:

```bash
python tools/audit_release_install.py \
  --dist /path/to/release-output/dist \
  --staging /path/to/release-output/staging \
  --output /new/empty/install-audit
```

The audit uses `venv --system-site-packages` to reuse preinstalled dependencies
and `pip install --no-deps` to avoid network access. It checks `pip check`,
version and resource imports, required tests, public smoke and dual-root replay
for both wheel and sdist. Independent installation is not a PyPI upload.

Current 0.3.1rc2 results: build and public archive inspection pass; wheel and
sdist independent installs pass; 740 public tests pass with zero unexpected
skips; five desktop JavaScript tests pass. Public distribution remains blocked
only by the scientific-resource terms marked `review-required`.

No command in the release path pushes a repository, uploads PyPI, creates a
GitHub release or mints a DOI.
