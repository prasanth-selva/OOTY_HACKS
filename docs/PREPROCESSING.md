# Preprocessing

Run:

```bash
uv run fireline prepare --archive PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip
```

The pipeline first validates the exact archive member set, rejects absolute/traversal/symlink paths,
and applies uncompressed size limits. It then copies validated members into `datasets/raw/`, leaving
the source ZIP unchanged.

Processing is deterministic: exact duplicates retain their first archive occurrence; `-999` becomes
null; feet become metres; km/h becomes m/s; percentage thermal values become fractions; wind angles
are wrapped modulo 360; and physically invalid measurements become null with rejection counts in the
quality report. Missing values are deliberately not imputed in this phase.

Checkpoint views must be created with `available_at_checkpoint`. It filters scenario and
`available_step <= cutoff_step` before aggregation. `event_step` is measurement time and must never
be used to admit a packet that had not yet arrived.

