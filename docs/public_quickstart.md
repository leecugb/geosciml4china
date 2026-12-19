# Public quickstart

This path uses only a generated synthetic MapGIS project. It does not open or
modify any survey sheet.

## Install and inspect

```bash
python -m pip install .
g4c --version
g4c data
```

For a local wheel, build from the current reviewed source and replace the
placeholder with the actual generated version; do not assume an older release
candidate contains the current GRG or integrity fixes:

```bash
python -m pip install build
python -m build
python -m pip install dist/geosciml4china-VERSION-py3-none-any.whl
g4c --version
g4c data
```

`g4c data` validates the packaged XSD, CGI, DZ/T, ICS and fingerprint resources.
A missing required resource is an error, not a warning.

For a source checkout, install the test dependencies and run the example:

```bash
python -m pip install -e ".[test]"
python examples/public_smoke.py
```

To keep the generated project and products:

```bash
python examples/public_smoke.py --output /new/empty/public-demo
```

The example generates all 11 base layers with the public mapgis2shp Writer,
runs prepare and conversion, accepts the synthetic first portrait, then runs a
second strict verification. It proves native-input hash preservation and
GeoSciML/Lite production. It does not establish independent geological accuracy.

## Public replay

```bash
python tools/replay_public.py --output /new/empty/public-replay
```

One generated native template is copied into two clean roots. Each root runs
independently. DecisionRecords, store hashes, codebook semantics, GML, every
Lite view, explicit core CSVs and native hashes are compared. Timestamped
metadata and epoch IDs are not treated as cross-root byte-identical products.

## Real authorized projects

Use an isolated working root and never run the pipeline in the original native
source directory. The environment root override remains authoritative over
TOML configuration:

```text
G4C_ROOT_<SHEET_KEY>=/path/to/isolated/working/copy
```

Conversion requires a current DecisionStore and linked codebook. Legacy
projects with the entire DecisionStore absent require an explicit compatibility
option; this mode must not be represented as a current calibrated snapshot.
