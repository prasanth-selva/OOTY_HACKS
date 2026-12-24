# Adaption AI Integration

## Status

**Authenticated with one locally validated experiment.** On 23 December 2026 the ignored local
credential authenticated successfully through the official Python SDK `adaption==0.21.0`.
Dataset listing, free Invent estimation, Invent execution, artifact download, local validation,
and evidence verification are proven. The account reported 1,000 credits before the pilots and
996 afterward.

Two bounded Invent pilots were retained rather than hidden. Dataset
`892c8d67-9d4b-465b-89fb-d27a5826bb2f` generated 10 rows for 1 credit; only 4 passed strict local
validation, so it remains failed validation evidence. Dataset
`0008ecbc-4c46-446e-8388-dbdb68b510fb` generated 30 rows for 3 credits; 25 passed and 5 were
rejected. The assisted model failed the all-target promotion gate, so the Phase 2 Extra Trees
model remains deployed and the blind export was not regenerated.

## Current FIRELINE Tooling and Observed State

- Backend: `GET /api/adaption/status` reads environment/SDK presence and any manifests under
  `experiments/adaption/*/manifest.json`; it never contacts Adaption and never invents a run.
- CLI: `fireline adaption-status` prints the same state.
- Preflight script: `.venv/bin/python scripts/adaption_preflight.py` (add
  `--require-completed` to exit non-zero until validated evidence exists). It validates the
  required manifest fields: `run_id`, `operation`, `status`, `created_at_utc`, `dataset_id`,
  `authorized_scenarios`, `rows_in`, `rows_out`, `artifact_sha256`, `blind_outcomes_excluded`,
  `future_packets_excluded`.
- Frontend: Adaption AI Lab page displays blocked/completed status, the completion gate, recorded
  runs (none currently), and the supported workflow.
- Observed on 23 December 2026: `authentication: authenticated`, SDK `0.21.0`, two recorded
  manifests, one completed/validated experiment, status `completed`; core offline pipeline
  unaffected.
- Read-only diagnostic: `.venv/bin/python scripts/check_adaption_connection.py`. It writes only
  sanitized connection evidence and never writes the credential.

## Verified Official Capabilities

The following capabilities are documented by Adaption as of 23 December 2026. Account status is
explicit: dataset listing, Invent estimation, and Invent execution are verified; Adaptive Data,
AutoScientist, and MCP OAuth remain documented but unexercised for this account.

- Adaptive Data and AutoScientist are available through the Adaption API and
  Python SDK.
- The official Python package is installed with `pip install adaption` and
  reads `ADAPTION_API_KEY` from the environment.
- Adaptive Data accepts local CSV, JSON, JSONL, and Parquet uploads, runs
  asynchronously, supports a cost estimate before an adaptation run, and can
  export processed data.
- AutoScientist trains on instruction prompt/completion data or preference
  pairs, exposes run status and best win rate, and can stream the best model
  checkpoint as an archive.
- The official hosted MCP server provides tools for datasets, synthetic data
  generation, and AutoScientist workflows. Its documented workflow skills are
  `adaption-dataset`, `adaption-invent`, and `adaption-training`.
- The official ChatGPT/Codex plugin can authenticate interactively through the
  user's Adaption account. A headless MCP connection can instead use an API
  key supplied by an environment variable.

Official references:

- <https://docs.adaptionlabs.ai/introduction/getting-started/>
- <https://docs.adaptionlabs.ai/adaptive-data-quickstart/>
- <https://docs.adaptionlabs.ai/autoscientist/overview/>
- <https://docs.adaptionlabs.ai/autoscientist-quickstart/>
- <https://docs.adaptionlabs.ai/autoscientist/download-the-model/>
- <https://docs.adaptionlabs.ai/tools/mcp/>
- <https://docs.adaptionlabs.ai/tools/codex-plugin/>

The official documentation describes language-model instruction and preference
training. It does not establish a native scikit-learn, XGBoost, or tabular
wildfire-classification workflow. FIRELINE will not describe AutoScientist as
training its local tabular predictor unless Adaption later documents and the
team verifies such support.

## Proposed FIRELINE Workflow

The initial integration will use Adaption for an isolated, auditable synthetic
scenario and evaluation-data workflow. It will not replace the local physics
engine or CAL01-trained probability model.

1. Construct a versioned seed dataset only from authorized core reference data
   and CAL01 observations available at their respective checkpoints.
2. Convert selected cases into instruction-style examples describing sensor
   outages, delayed packets, conflicting observations, and wind shifts.
3. Upload the seed artifact as a private dataset and request a credit estimate
   before any paid adaptation or generation operation.
4. Generate or adapt additional scenario/evaluation examples with an explicit
   provenance field marking every generated row as synthetic.
5. Download the result into a quarantined `datasets/synthetic/adaption/`
   location; never merge it into official raw data.
6. Validate schema, duplication, physical plausibility, temporal availability,
   and scenario isolation locally. Reject any example that references a packet
   with `available_step` later than its checkpoint.
7. Compare the same local pipeline with and without accepted synthetic cases
   under identical group-aware validation splits. Promote nothing unless the
   measured result is reproducible and does not degrade calibration or leakage
   checks.

BLIND01 and BLIND02 outcomes, predictions, or post-checkpoint packets are
prohibited as input to generation, adaptation, training, prompt construction,
or evaluation. Blind scenario identifiers may be used only for final inference
and export after the workflow is frozen.

## Required Evidence

For every real Adaption operation, save a redacted, machine-readable manifest
under `experiments/adaption/<run-id>/manifest.json` containing:

- dataset and run identifiers;
- UTC creation timestamp and account organization name (no secrets);
- source dataset fingerprint and authorized scenario list;
- input and output row counts;
- exact column mapping, operation, and non-secret configuration;
- SDK/plugin version and documented method used;
- estimate and actual credit consumption, when available;
- terminal status and error details for failed runs;
- exported artifact paths and SHA-256 fingerprints;
- local validation split, random seed, baseline metrics, assisted metrics, and
  the comparison command;
- confirmation that blind outcomes and future packets were excluded.

Screenshots may supplement this manifest, but they do not replace exported
artifacts, identifiers, configuration, and reproducible local evaluation.
Failed and neutral experiments must be retained rather than hidden.

## Owner Authentication Options

### Option A: official Codex plugin

In Codex CLI, run `/plugins`, install **Adaption**, and sign in when prompted.
If the prompt does not appear, run:

```bash
codex mcp login adaption
codex mcp list
```

Continue only after `adaption` is shown as logged in. Browser authorization is
an owner action because it grants access to the selected organization.

### Option B: headless API key

Create an API key in Adaption Settings and expose it only in the current shell
or a local ignored `.env` file:

```bash
export ADAPTION_API_KEY="<owner-provided-key>"
```

The official SDK may then be installed in the project environment with a
pinned lockfile. `adaption>=0.9.0` is required for the binary-safe download
behavior documented by the current Adaptive Data quickstart. Do not paste a
key into source, configuration, logs, screenshots, test fixtures, or chat.

The official headless MCP configuration uses the URL
`https://api.prod.adaptionlabs.ai/api/v1/mcp` and reads its bearer token from
`ADAPTION_API_KEY`. The URL must not be modified or replaced with an invented
endpoint.

## Completion Gate

The Adaption integration may be marked complete only when all of the following
are true:

- authentication succeeds;
- a legitimate authorized operation completes;
- its dataset/run identifiers and credit data are recorded;
- exported artifacts are locally fingerprinted and validated;
- baseline and assisted workflows are evaluated under identical conditions;
- the frontend reads the stored evidence and truthfully reports success,
  failure, or no measurable improvement;
- the core FIRELINE pipeline remains executable offline without Adaption.

