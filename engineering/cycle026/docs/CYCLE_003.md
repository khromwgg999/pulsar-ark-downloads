# Cycle 003 — engineering outcomes

## Deliverables

Eight lab modules cover world generation, orbital motion, routes, AOI replication, resources, merge revisions, production and discoveries. The grid supports 100 synthetic observers over 10,000 synthetic objects; benchmark comparisons include index construction and all query outputs are equal to the full-scan reference. This is not a network stress test and does not prove a 100-human-player server capacity. All tested database operations occur in temporary local SQLite files.

Graphics: three new shader candidates (pulsar surface, planetary rings, texture-backed 2.5D nebula), two original procedural GLB ark prototypes, and a 512×512 generated RGBA mask. Visual preview and map preview use separate scenes, preserve original project settings, and do not replace game assets. The star map catalog uses 256 synthetic objects; it is not the final galaxy layout. GLB structures and links were checked outside Godot. Missing authored geometry, rigs, UV atlas, materials, animation, collision setup and device visual tests are tracked, not passed off as production assets.

## Integration sequence

P0: get the editable Godot project + current server source, verify Godot version, build baseline, inspect save formats/API and deployed infrastructure. P0: adapt existing backend to enforce authenticated identity, per-command authority, transaction boundaries, epochs, and state migration policies. P0: validate backup/restore and simulate merge of all actual game records, not only seats. P1: import new visuals in a separate branch, inspect on real Android devices; compare with existing artwork and retain old visual fallback. P1: align seed, coordinate and orbital conventions to actual world design; keep worlds versioned. P1: integrate recipes and discoveries only after reviewing game balance and existing mechanics. P1: test 1/10/25/50/75/100 real or synthetic network clients in dedicated server builds, including reconnect, bandwidth, frame times and stress. No production merge or released APK changes.

## Engineering decisions

Lab uses Python/SQLite to enable real executable tests with no new infrastructure. This is not a decision to change the game language/database. Generated ship art is an original proxy; title and existing ark style remain untouched. Map coordinates, sample recipes, system distribution and LOD thresholds are provisional. All server functions are internal and require integration with the existing auth and permissions layer. No native Godot or APK tooling is available in this runtime.
