# APK recovery and release integrity
- Treat APK as a compiled export, not the canonical source tree. Work only with the owner's authorized build.
- Record file SHA-256 and release tag. Inventory assets, scripts, packs, native libs and size without executing anything.
- Extract only into a new isolated directory. Reject path traversal, special entries, duplicate paths and size overruns.
- Restore editable resources only when format/version support is verified; record compiled/encrypted/missing assets as blockers.
- Never overwrite the original project, copy signing keys, bypass encryption, claim a reconstructed server, or publish a modified release.
- Test an isolated copy using the matching Godot version before integrating source changes.
