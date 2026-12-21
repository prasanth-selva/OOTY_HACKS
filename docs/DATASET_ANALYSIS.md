# Dataset Analysis

The authoritative BLACKOUT ZIP contains ten CSV tables. Profiling was performed directly from the
archive before implementation and is reproduced by `fireline prepare`.

Key findings:

- Terrain contains 4,096 unique cells plus 90 exact duplicate rows. Cell IDs use
  `row * 64 + column`, where row is `y_m / 100` and column is `x_m / 100`.
- Elevation mixes metres and feet; weather wind speed mixes m/s and km/h; thermal packets mix
  fractions and percentages.
- `-999` is an invalid sentinel in terrain and packet measurements. Packet data also contains
  out-of-range artifacts and genuine missing values.
- Historical transitions contain 120 exact duplicates and 303 missing moisture values.
- Thermal/weather packet IDs contain 1,354/171 exact duplicates respectively, with no conflicting
  copies observed.
- CAL01 provides labels for all 4,096 cells at checkpoints 18, 30, 42, 54, and 66. BLIND01 and
  BLIND02 provide observations only; their outcomes are unavailable and are never used for fitting.
- Six firefighting units are supplied. Unit counts and constraints must always be data-driven.

Generated counts, missingness, normalization actions, fingerprints, and checkpoint coverage are in
`datasets/metadata/generated/` after preprocessing.

