# Judge Demo Guide

A 7-minute walkthrough that shows the full FIRELINE platform with honest evidence.

## Before the demo (5 minutes)

```bash
scripts/setup.sh          # only if dependencies are not installed
scripts/train_all.sh      # rebuild artifacts (about 1 minute on CPU)
scripts/run_backend.sh &  # http://127.0.0.1:8000
scripts/run_frontend.sh & # http://127.0.0.1:5173
```

Open `http://127.0.0.1:5173`. Confirm the sidebar shows "Local backend connected".

Talking point: everything shown is generated locally from the official archive; there is no
internet dependency, no hidden cloud service, and no fabricated data.

## 1. Mission Control (`/`) — 1 min

- Header selectors: scenario (`CAL01`, `BLIND01`, `BLIND02`) and checkpoint
  (`18, 30, 42, 54, 66`).
- Cards: active burning, cumulative affected, resources available (6/6, 59 cells capacity),
  60-minute risk. At CAL01 step 42 reconstruction: ~2,802 of 4,096 cells observed, 1,294 blackout
  cells, sensor network alarm list (conflicts, delays, coverage gap, strong winds).
- Click any cell on the forest map to inspect its reconstructed probability, observation age,
  reliability, and weather.
- Switch scenario to `BLIND01`: the map and statistics update from observations only (no truth
  exists for blind scenarios).

## 2. Terrain Intelligence (`/terrain`) — 30 s

- Switch layers: elevation, slope, fuel density, fuel moisture, land cover, travel cost.
- Show that rock cells (206) are unburnable and that slope and fuel are used by both the spread
  kernel and unit routing. Toggle the optional 3D terrain view if graphics quality allows.

## 3. Predictive Intelligence (`/predictive`) — 1 min

- Four probability layers: burning now, cumulative affected, 30-minute and 60-minute new spread.
- Model metadata panel shows validation-selected predictors and physics fusion weights (1.0).
- State the honest result: `affected_now` has ROC-AUC 0.90 and F1 0.88 at holdout checkpoint 66;
  the other three targets are weak (ROC-AUC 0.35–0.43, F1 0 at 0.5). Physics fusion improves
  Brier score by 12.7–14.1% for new spread but not discrimination. Do not oversell.

## 4. BLACKOUT Command (`/blackout`) — 1 min

- Reconstruction at BLIND01 checkpoint 18: probability layers, blackout mask, conflicts,
  observation age, sensor coverage.
- Sensor health table: packets available, delayed packets, conflicts, reliability by source
  (DRONE_A/B, SAT_A, GROUND_A) and weather station delays/missing components.
- Explain the arrival-time gate: only packets with `available_step <= T` and `event_step <= T`
  enter the state; a test injects future packets and confirms identical output.

## 5. Containment Ops (`/containment`) — 1 min

- Unit roster loaded from the supplied CSV (U1–U6 with speed, capacity, cooldown, step budget).
- Set Strategy = "AI-optimised adaptive", Horizon = 6 steps, click **Run simulation**.
- Watch the job progress, then play the timeline: units move along terrain-weighted paths, treat
  sectors, enter cooldown; maps show active, burned, and suppression layers.
- Point out constraint counters: 0 violations.

## 6. Simulation Lab (`/simulation`) — 1 min

- Run experiments with wind shift, sensor blackout sources, or a blackout window.
- Show that window the checkpoint horizon and seed are recorded with results for reproducibility.
- Emphasise: this is a synthetic benchmark; results are not real-world predictions.

## 7. Strategy Comparison (`/strategies`) — 1 min

- Nominal and wind-shift benchmarks: table of means ± std across seeds 2026–2030.
- Measured results: no intervention 2971 ± 52 → optimized 2868 ± 58 (−3.47%) nominal;
  3378 ± 41 → 3268 ± 56 (−3.24%) wind shift; conventional baseline ≈0%. Zero violations.
- Optimized travel 28.2 km vs conventional 53.9 km; containment not reached; coordination
  efficiency 0.21 — read these aloud as honest limitations.
- Paired seed table shows every seed improves by 70–126 cells (nominal).
- Toggle "Wind-shift perturbation" and replay synchronized baseline vs optimized maps.

## 8. Adaption AI Lab (`/adaption`) — 30 s

- Shows "Adaption AI integration is blocked" with the completion gate checklist.
- Explain: Adaption AI integration is mandatory for the brief, but no API key, SDK, or
  authenticated experiment exists in this environment, so FIRELINE reports blocked everywhere
  and claims no Adaption results. The core platform runs offline without it. Owner
  authentication steps and the required evidence manifest are in
  `docs/ADAPTION_AI_INTEGRATION.md`.

## 9. Evaluation Center (`/evaluation`) and Technical Reports (`/reports`) — 30 s

- Verification checks (all 8 required pass; Adaption non-blocking blocked), model validation
  table, blind export status (40,960 rows), submission schema provisional.
- Click **Build submission package**; show the resulting manifest summary and download links.
- Open **Technical Reports** → Judge Demo Guide / Limitations / Requirements Traceability.

## Likely judge questions

- **Why is the reduction only ~3.4%?** Total suppression capacity is 59 cells per deployment
  versus fires of ~3,000 cells at the horizon; with 30 steps and cooldowns, containment is not
  reachable. The planner still consistently beats no action and the conventional baseline.
- **Are the predictive models accurate?** Only cumulative affected has strong skill. New-spread
  and burning-now models are poor; we report Brier, PR-AUC, ROC-AUC, F1, and calibration and
  label them as research signals. See `docs/LIMITATIONS.md`.
- **Where is Adaption AI?** Blocked, honestly. We did not invent runs or metrics. Evidence
  schema and owner authentication are documented; the UI shows a blocked gate.
- **How do you prevent leakage?** Only CAL01 labels train models; blind packets are filtered by
  `available_step <= T`; tests inject future packets and assert unchanged output; fusion
  validation uses a temporal holdout (checkpoint 66).
- **Does it work offline?** `scripts/offline_check.sh` runs verify, simulate, and inference inside
  a network namespace with no external connectivity, and offline inference reproduces the exact
  blind export SHA-256.
- **Is this the official submission format?** No — the portal schema is not released. We use a
  documented provisional schema and a configurable adapter and do not upload automatically.
