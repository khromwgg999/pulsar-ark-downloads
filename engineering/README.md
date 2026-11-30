# PulsarArk engineering / cycle 002

Experimental add-on code, **not the original Godot game source**. This branch is separate from the distribution main branch. Do not merge it into the download repository without a dedicated decision.

- `tools/apk_inspect.py`: read-only inventory of an authorized APK (SHA-256, scripts, packs, resource extensions, largest assets). Rejects unsafe paths, special ZIP entries, duplicate paths and size overruns. No decompilation or APK editing.
- `godot/planet_surface.gdshader`: candidate procedural ocean/land/ice shader.
- `godot/atmosphere_rim.gdshader`: candidate day-side additive atmosphere approximation.

Run `python engineering/tools/apk_inspect.py /path/to/pulsar-ark-1.6.3.apk` (Python 3.10+).
Inspect shader candidates in the original Godot project, on a separate integration branch; use a unit sphere and a slightly larger sphere for atmosphere. Godot is unavailable in the current environment: compilation, import, rendering and mobile performance are NOT verified.
Actual APK is unavailable to the runtime. No released APK or main-branch file is changed.

Release baseline: v1.6.3 / Android version code 51 / 228822976 bytes, from GitHub release metadata. No trusted SHA-256 supplied in its release notes. Do not infer checksum equality from file size.
