# Synthetic motion-helper CPU measurement

These are the exact sources used for the recorded comparison. They are validation
fixtures, not an original game project or additional runtime addon modules.

To reproduce, copy this directory to a fresh scratch directory, create an empty
Godot4 `project.godot` with `config_version=5`, then run:

```bash
godot --headless --path /path/to/scratch --script res://bench.gd
```

The recorded `skip_motion.gd` hash matches the accepted runtime unit_motion.gd.
Five samples contain1000 settled calls each at128 and512 Node3D. Read results.json
for machine, exact source hashes and raw sample medians. No rendered FPS, Android
or full-game simulation is measured.
