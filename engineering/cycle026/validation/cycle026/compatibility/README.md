# Independent compatibility and Python regression — ENGINEERING 026

The 026 packet continues local cycle 025, commit
`6249cd77c277fbf94ea445ed7916b3871acaf595`. The observer is agent b09; this pass
made no source changes.

- 56 authoritative Python files (53 lab modules and 3 HTTP/demo adapters) are byte-identical from 025 to 026.
- 108 inherited mesh, texture, shader and scene files plus 6 asset catalogue JSON files are byte-identical.
- 63 Python test files are unchanged.
- The primary Markdown prompt retains SHA-256 `4791dd960fe1d8d0d8c12354b4eeae4e9c775a0ab4ba1dcaafc5c974931219cb`.
- The full Python command `python3 -m unittest discover -s tests -v` passed 883/883 tests.
- Unittest duration: 95.492 seconds; wrapper wall time: 96.189 seconds. These are regression-run timings, not game performance.
- 142 Python source/test files were hashed before and after; all match. The separately authored capture_hud.py tool is not imported by the Python suite and was excluded.
- Supported rulesets remain 1, 2, 3, 4, 5, 6, 8, 9 and 10; defaults remain 1; 7 and 11 are rejected.

`compatibility.json` contains the per-file comparisons. `full-python.json` and
`full-python.log` record the test outcome; `python-source-before.json` and
`python-source-after.json` identify tested source bytes. `ruleset-contract.json`
records direct version/default checks. `packet-delta-observation.json` is a
point-in-time observation while UI and capture work was still in progress, not
an immutable final package manifest. Root should create final provenance after
all implementation and harness edits stop.

The package hygiene check covers Git-visible candidate files for disposable
cache/database paths and private-key/GitHub-token/AWS-key patterns. It is not an
exhaustive security scan. No matched candidate was found. No secret text was
printed.

No new legacy trajectories were rerun just for unchanged authoritative code.
The unchanged source plus ordinary full regression establishes the stated scope;
this pass does not establish Godot rendered pixels, GPU, Android, FPS, original
production integration or a 100-client load.
