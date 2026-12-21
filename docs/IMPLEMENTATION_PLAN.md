# FIRELINE Implementation Plan

## Primary goal

Deliver a reproducible, offline-capable wildfire intelligence platform that processes the supplied official datasets without temporal leakage, generates calibrated cell-level forecasts, simulates and optimizes containment with the supplied resources, and exposes real evidence through a tested API and premium 2D command interface.

## Phase 0 — Authoritative discovery

**How this serves the primary goal:** It prevents invented schemas, capabilities, and scientific claims from entering the system.

- Read `PS1_1.pdf`, `PS1_THE_BLACKOUT_Participant_Release.pdf`, and all ten ZIP members.
- Record exact schemas, units, anomalies, scenario/checkpoint coverage, labels, and resource constraints.
- Verify Adaption AI only from official documentation; keep integration pending if authentication or export evidence is unavailable.
- Allowed local interfaces: Python standard `zipfile` safe member validation, Pandas CSV ingestion, scikit-learn estimators/calibration, FastAPI typed routes, React/TypeScript browser APIs.
- Verification: source inventory, dataset profile, file fingerprints, and requirements traceability exist.
- Guard: never infer portal schema, future packet availability, hidden truth, or Adaption endpoints.

## Phase 1 — Reproducible data foundation

**How this serves the primary goal:** It turns inconsistent source files into validated, provenance-preserving inputs shared by training, inference, simulation, and the UI.

- Create the requested repository structure and safe extraction/preprocessing CLI.
- Normalize feet to metres, km/h to m/s, percentages to fractions, wind angles modulo 360, sentinels to missing values, and exact duplicates deterministically.
- Preserve raw sources, produce processed tables and JSON/Markdown quality reports, validate 4,096-cell coverage, and enforce scenario isolation.
- Verification: data tests cover schemas, duplicates, coordinates, units, missingness, fingerprints, and temporal availability.
- Guard: raw archive remains immutable; no synthetic values are presented as observed measurements.

## Phase 2 — Blackout reconstruction and predictive baselines

**How this serves the primary goal:** It provides honest probability estimates for all required targets under partial observability.

- Build arrival-time filtered packet views, reliability-weighted latest-observation reconstruction, weather interpolation, and observation-age/coverage/uncertainty features.
- Train persistence/historical/logistic/tree baselines on CAL01 and supplementary historical transitions with group/checkpoint-aware evaluation.
- Calibrate probabilities when validation supports it; persist metadata, feature schema, seed, fingerprint, and metrics.
- Generate provisional BLIND01/BLIND02 exports through a configurable adapter and validate logical constraints.
- Verification: leakage sentinels, all 61,440 blind rows, bounds, monotonic horizons, no NaNs/duplicates, deterministic output.
- Guard: no blind outcomes, random correlated row split, or fabricated model evidence.

## Phase 3 — Physics simulation, agents, and optimization

**How this serves the primary goal:** It models dynamic spread and turns forecasts into constraint-respecting containment decisions.

- Implement seeded cellular propagation with separate active/cumulative/suppressed state, wind-vector alignment, slope, fuel, moisture, extinction, and interventions.
- Load all units from `resources.csv`; implement movement, assignment, suppression, capacity, and cooldown state transitions.
- Compare no-intervention, conventional greedy, and uncertainty-aware adaptive assignment using common random numbers and bounded execution.
- Verification: state invariants, wind behavior, deterministic seeds, route timing, capacity/cooldown constraints, fallback assignment, measured multi-seed reports.
- Guard: no teleportation, hardcoded resource count, or global-optimality claim.

## Phase 4 — Typed backend and standalone workflows

**How this serves the primary goal:** It makes every scientific capability usable from both evaluation scripts and the application without cloud dependencies.

- Provide CLI entry points for prepare, train, infer, simulate, benchmark, export, and verify.
- Add FastAPI routes for inventory, scenarios, reconstruction, forecasts, simulations, units, strategy evidence, evaluation, reports, and Adaption status.
- Bound request sizes/workloads, validate file paths, cache immutable results, bind localhost, and return structured errors.
- Verification: API contract tests, CLI smoke tests, cancellation/progress behavior, and offline startup.
- Guard: no unsafe model loading, arbitrary paths, fake live endpoints, or secrets in responses.

## Phase 5 — Scientific command interface

**How this serves the primary goal:** It lets judges inspect real mission state, uncertainty, predictions, containment decisions, and evidence clearly on modest hardware.

- Build a responsive React/TypeScript interface with Mission Control, Blackout, Predictive Intelligence, Containment, Simulation Lab, Strategy Comparison, Adaption Lab, Evaluation, and Reports views.
- Use one Canvas 2D 64×64 renderer with selectable layers, zoom/pan/cell inspection, accessible palette, reduced motion, and real API states.
- Implement working controls, timeline, seed/strategy/scenario selection, exports, loading/empty/error/offline states, and evidence charts.
- Verification: strict TypeScript build, navigation/API/control tests, keyboard access, reduced motion, and responsive browser checks.
- Guard: defer 3D unless measured headroom exists; no decorative fake metrics or dead controls.

## Phase 6 — Verification, hardening, and delivery

**How this serves the primary goal:** It produces defensible evidence that the complete local system works and clearly identifies anything blocked.

- Execute unit/integration/e2e tests, Ruff/ESLint/type checks, Bandit/dependency audit, performance benchmarks, and offline verification.
- Generate traceability, methodology, results, limitations, demo, submission, Adaption, and execution documentation from actual artifacts.
- Inspect every visible claim against generated evidence and record failures honestly in `docs/DEVELOPMENT_PROGRESS.md`.
- Verification: clean reproducible commands, artifact manifest, security/performance results, final git status.
- Guard: do not push, deploy, submit, or claim unavailable Adaption evidence without owner approval.

## Explicit deferrals

- Optional 3D terrain until the CPU-first vertical slice and browser performance budget pass.
- OR-Tools CP-SAT until greedy assignment correctness and benchmark evidence justify the dependency.
- Adaption AI completion until official capabilities and account authorization/export evidence are verified.
- Final portal-specific schema until official submission instructions exist.
