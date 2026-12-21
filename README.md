# FIRELINE

Adaptive Wildfire Intelligence & Autonomous Containment Platform for OOTY HACKS 2026.

The current foundation safely ingests the authoritative BLACKOUT archive, validates its exact
schemas, normalizes heterogeneous units, removes exact duplicates deterministically, preserves
provenance, and produces Parquet tables plus JSON/Markdown evidence.

```bash
uv sync --extra dev
uv run fireline prepare --archive PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip
uv run pytest
```

Python is pinned to 3.12 for competition reproducibility. Raw archive members are copied only to
`datasets/raw/`; the source ZIP is never modified. Generated files are intentionally gitignored.

