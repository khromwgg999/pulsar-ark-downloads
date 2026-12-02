# Delta 022 from confirmed cycle020

Base: `3301d3fe9e9cdec3996f4ae4a23764b538b5624d`. Missing cycle021 is not included.

Scope: persistent reconnaissance, investigate orders, observer-safe AI, Godot markers, integration evidence.

Hashes below describe the files before this manifest; the manifest is intentionally not self-hashed.

| Path | Change | SHA-256 |
|---|---|---|
| `AGENTS.md` | changed | `0875f062b3d05934be96304dd5a92211278efab3bb0d731088d5caaf8318cc0c` |
| `README.md` | changed | `f290bcd07cbd08b3bb81e7133b3d3dd501eb4df023590b8a0f4646b8a7483a86` |
| `docs/CYCLE_022.md` | new | `7fb52736aab145e078fdda3962df4ce3a86ef3f4241a1f193861d3150400157c` |
| `docs/RTS_TARGET_016.md` | changed | `4b76613b156a1148c5671720b9896e8cefa53b015a60ea3ba07e4c7afff88815` |
| `godot_addon/pulsarark_visuals/operation_preview.gd` | changed | `b26aa029c8ea3aa26039103ffb963a1d9c8b237cd111ceffbc8ecfb68359000d` |
| `godot_addon/pulsarark_visuals/tactical_view.gd` | changed | `20f70d648be492b47a7edfd7058001ae3a5fa42f01318860d94a744e3cc4c29a` |
| `pulsarark_lab/battle_state.py` | changed | `0303b538b4c937d15e880c0f39f8a02686e45f69f996849f906f0e51da594a52` |
| `pulsarark_lab/frontier.py` | changed | `577bea37dfd665f33089f38802e2a0b5b48f2d4dd427827365ff9b879d3d5442` |
| `pulsarark_lab/planetary_autopilot.py` | changed | `fc267007141552f9b0924917d9d673910dc66afef537d75882eda991e4eba32c` |
| `pulsarark_lab/planetary_combat.py` | changed | `312795f641aaa347eff0c6735b79242254f7dcef90f17c76542259b97b83f072` |
| `pulsarark_lab/planetary_movement.py` | changed | `9adbc04d99597d121b39fd8590e1d1b5f1566e5dac58c4713e68093b48d8c2b8` |
| `pulsarark_lab/planetary_operations.py` | changed | `a4c9226001499e3601236223b360b2258387aa7405a433b318c30c6cf8a4bc38` |
| `pulsarark_lab/planetary_recon.py` | new | `246ee98ae2ed9853ed0ae5bd18160d8a69dc69cc45a0369a02680e27be3daa55` |
| `pulsarark_lab/rts_rules.py` | changed | `56f829e0af49c6ef40f6516e0132f2b694df40bbf3613db0abdb7981e886a1d8` |
| `pulsarark_lab/rts_strategy.py` | changed | `2444f50f6192c5a3ff3f70e7a7e6af68b4150c4e77508fd9ced635cdd42470d6` |
| `pulsarark_lab/tactical_groups.py` | changed | `1ca4e3dd03b83c7afd49feb9e9a93476f4bc26b503b99a6fa6702c4d73d2c8a6` |
| `test-results.txt` | changed | `4b2069baceac838d13f93a99e16b58bfc80c14ed30bb990f579aa295fb65d2ef` |
| `tests/test_rts_preview022.py` | new | `b3b381c94aac83d288fe997a71a45e22bdef723ec8800fa6a44747855244e095` |
| `tests/test_rts_recon022.py` | new | `77a61aa44d68369c74e8e3cb730b03f957faa0283633943e55e062a1403594d5` |
| `tests/test_rts_recon_ai022.py` | new | `a9c3b6250b4b7f5a1b5f65fcf8a795e3fc28c45245b502d4111fab7964760752` |
| `tests/test_rts_recon_persistence022.py` | new | `7594954282c3fd483e7c1dfc13c81b3d286b579d0b429853eeb9e6cf700537d6` |
| `tools/frontier_demo.py` | changed | `571fc571af2896648433d4607c4722f615d81832e8f8069e07edbe3f6e453707` |
| `tools/godot_validation/recon_smoke.gd` | new | `37cc72439837f9d0b069963dd6cac59d47bdce131f737a8b86aa4db878bf6f25` |
| `tools/operation_demo.py` | changed | `f88f8b7a4b923465f4869aeb86c873b18b7810a15403459c300e6400eda3fa25` |
| `tools/validate_godot_preview.py` | changed | `c6d50a207ce2182e847433db7719653a0d73255342c5610f80d2d5ee87d4cee0` |
| `validation/cycle022/legacy-compatibility.json` | new | `9d037d02e705dd87f2b8d53a3dde2cf7b9de19425bc8e42d6fec4041c617fb20` |
| `validation/cycle022/native/godot-addon-import.log` | new | `07804f0b384c903f4c26d7bb2120db9dfebd28de43f2ddf95aaf79f6319ff334` |
| `validation/cycle022/native/godot-addon-load.log` | new | `58ed3bd0a02c7779836355f40842f2573d8bd65ec4c9a61bc4811445e96d0e0a` |
| `validation/cycle022/native/godot-base-smoke.log` | new | `13f637badca5385bb8d0339758eed4b4eca8e557bf37ae6da4c22426dbf9ffbd` |
| `validation/cycle022/native/godot-logistics-smoke.log` | new | `ac174d1e6be8ce681a10ccf9f02419ff1bb3017681483558625bf25aecb0015a` |
| `validation/cycle022/native/godot-orders-smoke.log` | new | `5cd99f6951053ab7ffc00ab3865a4848ed694a24f3b7ee1967812e893a91c9ee` |
| `validation/cycle022/native/godot-recon-smoke.log` | new | `f84565b14fe4a139920c3f821a10f2d8856732ae93671ceed3c3d741802c20ba` |
| `validation/cycle022/native/godot-rts-smoke.log` | new | `510f61437fa95982bf43a437c319cd4c6697e0b29a883371d6230570ab137258` |
| `validation/cycle022/native/godot-smoke.log` | new | `aee3eb0323f13c2f41415bcc4afcdace9bf234ef8887eafb6bf4f1478d9ac403` |
| `validation/cycle022/native/godot-traffic-smoke.log` | new | `6cc6c8a6e83970748538a82062d6754a4c14cf7667e9fc18981a8989d61fa8da` |
| `validation/cycle022/native/godot-validation022.json` | new | `7616966185114558b9262b14f4c396dfb04137ff6f918bc98e89aab544b5f8b4` |
| `validation/cycle022/native/godot-version.log` | new | `edff16c1721dd4ae989cadf29a01f574ae8d51b118221f664725bd6980bbba5d` |
| `validation/cycle022/native-run.json` | new | `7616966185114558b9262b14f4c396dfb04137ff6f918bc98e89aab544b5f8b4` |
| `validation/cycle022/python-tests.log` | new | `4b2069baceac838d13f93a99e16b58bfc80c14ed30bb990f579aa295fb65d2ef` |
| `validation/cycle022/recon-native-01/godot-addon-import.log` | new | `07804f0b384c903f4c26d7bb2120db9dfebd28de43f2ddf95aaf79f6319ff334` |
| `validation/cycle022/recon-native-01/godot-addon-load.log` | new | `58ed3bd0a02c7779836355f40842f2573d8bd65ec4c9a61bc4811445e96d0e0a` |
| `validation/cycle022/recon-native-01/godot-recon-smoke.log` | new | `5dfc1be741c40466a0787a837de7164f521d6089687e0e35765c037c34ff7a56` |
| `validation/cycle022/recon-native-01/godot-validation022.json` | new | `8afe7e04f3a662035db2a4705544e85b070e8adc2df6c9490ffb5189bd43fa47` |
| `validation/cycle022/recon-native-01/godot-version.log` | new | `edff16c1721dd4ae989cadf29a01f574ae8d51b118221f664725bd6980bbba5d` |
| `validation/cycle022/recon-native-02/godot-addon-import.log` | new | `07804f0b384c903f4c26d7bb2120db9dfebd28de43f2ddf95aaf79f6319ff334` |
| `validation/cycle022/recon-native-02/godot-addon-load.log` | new | `58ed3bd0a02c7779836355f40842f2573d8bd65ec4c9a61bc4811445e96d0e0a` |
| `validation/cycle022/recon-native-02/godot-recon-smoke.log` | new | `f84565b14fe4a139920c3f821a10f2d8856732ae93671ceed3c3d741802c20ba` |
| `validation/cycle022/recon-native-02/godot-validation022.json` | new | `37fe2458e575eeb1a439ae611efc688067a250ed440a76e37f21d5daa1c03547` |
| `validation/cycle022/recon-native-02/godot-version.log` | new | `edff16c1721dd4ae989cadf29a01f574ae8d51b118221f664725bd6980bbba5d` |
| `validation/cycle022/verification-summary.json` | new | `4b6d938ea46c754a527ddb13cd764e520f2bdede3c8f00b1ed5ad3cbebff391c` |
