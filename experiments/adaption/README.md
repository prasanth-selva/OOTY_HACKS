# Adaption AI experiment evidence

This directory holds evidence from real, authenticated Adaption AI operations only.

- Status: **blocked** until owner authentication and a verified run exist.
- Each completed run must be stored at `experiments/adaption/<run-id>/manifest.json`.
- Manifests must include real dataset/run identifiers, frozen seed artifact fingerprints,
  row counts, operation configuration, credit usage when available, terminal status,
  exported artifact paths with SHA-256 hashes, baseline versus assisted evaluation under
  identical splits, and confirmation that blind outcomes and future packets were excluded.
- Screenshots may supplement a manifest but do not replace it.
- Failed and neutral runs must be kept, not hidden.
- Never place API keys or secrets in this directory.

Check current state with:

```bash
.venv/bin/python scripts/adaption_preflight.py
.venv/bin/fireline adaption-status
```

See `docs/ADAPTION_AI_INTEGRATION.md` for the workflow, evidence schema, and completion gate.
