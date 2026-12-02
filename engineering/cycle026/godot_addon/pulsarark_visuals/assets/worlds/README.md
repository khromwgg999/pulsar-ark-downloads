# RTS surface and faction assets — cycle024

These files are original procedural development assets for PulsarArk. They do
not contain models, textures or code extracted from the games used as references.
The geometry and material artwork are generated for this project; this package
has no imported third-party art dependency or external art attribution.

## Rebuild

From the engineering packet root:

```bash
python3 -m tools.build_surface_assets
python3 -m unittest discover -s tests -p test_surface_assets024.py -v
```

The source requires numpy and Pillow. It writes its own deterministic GLB 2.0
buffers and synthesizes all texture pixels mathematically. Blender is not needed
to rebuild. `surface_assets.json` records source and output SHA256, bounds,
triangle counts, materials and role/faction identity.

## Roster and geometry

Each of five factions has eight structurally different models: `hq`, `generator`,
`refinery`, `factory`, `scout`, `rover`, `harvester`, `warden`.

| Faction | Development visual grammar |
|---|---|
| `ark` | Ivory/navy utility shells, chamfered cabins, wheels, paired tanks, sensor masts |
| `meridian` | Graphite/burgundy fortifications, wedges, segmented track armour, brass fittings |
| `concord` | Porcelain/violet symmetric cores, separate support pods, circular structures and rings |
| `frontier` | Ochre/teal industrial frames, modular cabins, exposed pipes, multiple wheels and gantries |
| `mycel` | Obsidian/olive modified machinery, asymmetric cores, ribs and coral signal details |

Faction names and their narrative status are governed by the project documents.
The assets themselves add no combat bonuses or automatic affiliation.

Coordinates: +Y up, −Z forward, X/Z centred, lowest point Y=0. One model unit is
one battlefield cell. Use model scale 1. Buildings fit their server footprints:
HQ/refinery 2×2, generator 1×1, factory 3×2. Vehicles fit one cell. Props have
a maximum width/depth of 0.8 cells, so the map's maximum scale 1.2 remains within
one cell. Decorative props do not create collision or visibility rules by themselves.

Each GLB has one mesh with a primitive per used material and explicit position,
normal and UV buffers. Foliage materials are named `foliage_leaf` and
`foliage_shadow`; `bark_trunk` remains rigid. These names allow selective wind.

## PBR texture convention

Ten surface families: grass, soil, sand, basalt, ice, concrete, metal, regolith,
water and lava. Each has three RGB PNG files at 512×512:

- `_albedo.png`: surface colour; sample as colour/sRGB.
- `_normal.png`: tangent-space normal; sample as linear data.
- `_orm.png`: R = ambient occlusion, G = roughness, B = metallic; sample as linear data.

Opposite pixel rows and columns are identical for all maps. Water and lava are
material inputs; moving water, lava emission and atmosphere are renderer features,
not properties implemented by a PNG.

## Limits

This is LOD0 development geometry: 800–1744 triangles for faction-role models,
100–248 for props. No LOD1, rig, animated wheel/bone hierarchy or damage meshes
are included. Surface detail, shapes and materials are real assets, but this
package alone does not establish C&C3 visual parity or mobile performance.
