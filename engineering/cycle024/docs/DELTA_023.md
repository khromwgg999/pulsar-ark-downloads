# PulsarArk — изменения цикла 023

Основа: опубликованный cycle022 / `c16e7f846da62da32ddce0fc96e08a9e6fe1ba2f`.
Пакет является полным отдельным срезом; ниже перечислены только отличия от cycle022.
Сам реестр исключён из собственного хеширования. Индекс `engineering/README.md` обновлён отдельно.

| Файл | Статус | Байт | SHA256 |
|---|---|---:|---|
| `AGENTS.md` | изменён | 39285 | `b03fd89f0784b38978ed8b90531d203d77e4dacf1076f22774f684f9ac3c1800` |
| `README.md` | изменён | 4953 | `aa9dc5948a45d67042da120e5e204408e0595dd54d36abda409dbc019b6fa46e` |
| `docs/BLOCKERS.md` | изменён | 24153 | `821e7a8699e4ef3aa506be42aa7dbfa33e040389c48f3b25c84d55d312ca1684` |
| `docs/CYCLE_023.md` | добавлен | 16129 | `b5faa0addfc684595fd63b21e35636c8fb343dad8676ce4ef6672d439edaba18` |
| `godot_addon/pulsarark_visuals/operation_preview.gd` | изменён | 53439 | `e252b836a7d438a6d5126b0fcac707b3af6423fecb76464c0af39ee511ba2005` |
| `pulsarark_lab/battle_state.py` | изменён | 13463 | `889274dcf36fb5480860ea28c9dbea8b532172569710f5b411aa928f91059720` |
| `pulsarark_lab/frontier.py` | изменён | 42852 | `4e41b7cf47a6665b07d4ad39c2b7fbfaa4e2c37b16b701fd9a0f512ec4f88d0a` |
| `pulsarark_lab/planetary_endgame.py` | добавлен | 7468 | `2b6838d71f273075e402138975db36c32f2fc4603de32289ff22f8a4ccaba299` |
| `pulsarark_lab/planetary_operations.py` | изменён | 27950 | `6cf60b07ddd35ef732425df61bb0a869bf5e84e88206a01d682a03bc01cf6aa7` |
| `pulsarark_lab/rts_rules.py` | изменён | 3598 | `fd1366e819d3d26776d9da2e01ab4137dbe036666ae7f2903605128209feed71` |
| `tests/test_rts_endgame023.py` | добавлен | 14651 | `d3fb3e122dcf02e353fae5a7feef0b63d3862b2b2f99659972ba2469d3f4421c` |
| `tests/test_rts_endgame_persistence023.py` | добавлен | 15810 | `7e05b7f82b6968a4241bb501c8856386ff0cc91b942250b48288ecb1efde4675` |
| `tests/test_rts_preview023.py` | добавлен | 7090 | `9dbb1a14231a1eae92d71f414dae3b79468bdaf495936431782878a925922688` |
| `tests/test_rts_recon_ai022.py` | изменён | 11122 | `518ce2cc945e5b331f7eed4bba234817a6a6a11c7e01e7b39aa6ac10ebb01b99` |
| `tools/check_legacy_compatibility.py` | добавлен | 3464 | `04a25ff7f699db2f315f29f48ba4d369f61cb9239506e50d3bfe70186cfe3601` |
| `tools/frontier_demo.py` | изменён | 6195 | `1e447c4d94cbb3adcbbbd318ecff3c267659708f02638b824f738a3d3b2f73be` |
| `tools/godot_validation/endgame_smoke.gd` | добавлен | 6821 | `939085bcdf0008589d2f2906567f3e100388e4dce0c6cfd009ca3c5bc011d979` |
| `tools/operation_demo.py` | изменён | 5945 | `1a6c9e71d77b949e5a50c1e726621ab8d94f628d3ce84dc5c7c3623cb1455a53` |
| `tools/rts_endgame_demo.py` | добавлен | 6523 | `ff962f961774c79f507689eb866d4514aba7cb7484e2bc2de3fa6ecb7d98a418` |
| `tools/validate_godot_preview.py` | изменён | 15974 | `bd56c1c51701d4394619290cc99d8aa6c57208752a7b61c6b1ad53909e363297` |
| `validation/cycle023/endgame-native-01/godot-addon-import.log` | добавлен | 7457 | `1ba9db402ee9500398b0752ec80fdd526d69ee1261f5f7eb7f4af847450b8e58` |
| `validation/cycle023/endgame-native-01/godot-addon-load.log` | добавлен | 1590 | `58ed3bd0a02c7779836355f40842f2573d8bd65ec4c9a61bc4811445e96d0e0a` |
| `validation/cycle023/endgame-native-01/godot-endgame-smoke.log` | добавлен | 551 | `e093e4a5f1178c7d5a9fef4d6a696afe950d498db8a3b766e9af3f92fc201382` |
| `validation/cycle023/endgame-native-01/godot-validation023.json` | добавлен | 12328 | `9c186954e0942ecf3b3b919e4702807034a2e030a03a52d872455ccfc874be55` |
| `validation/cycle023/endgame-native-01/godot-version.log` | добавлен | 32 | `edff16c1721dd4ae989cadf29a01f574ae8d51b118221f664725bd6980bbba5d` |
| `validation/cycle023/legacy-compatibility.json` | добавлен | 4774 | `03c97e8d56aff68475683b45463a511574b7e3294b4a654779a89956c63592bd` |
| `validation/cycle023/native/godot-addon-import.log` | добавлен | 7457 | `1ba9db402ee9500398b0752ec80fdd526d69ee1261f5f7eb7f4af847450b8e58` |
| `validation/cycle023/native/godot-addon-load.log` | добавлен | 1590 | `58ed3bd0a02c7779836355f40842f2573d8bd65ec4c9a61bc4811445e96d0e0a` |
| `validation/cycle023/native/godot-base-smoke.log` | добавлен | 505 | `13f637badca5385bb8d0339758eed4b4eca8e557bf37ae6da4c22426dbf9ffbd` |
| `validation/cycle023/native/godot-endgame-smoke.log` | добавлен | 551 | `e093e4a5f1178c7d5a9fef4d6a696afe950d498db8a3b766e9af3f92fc201382` |
| `validation/cycle023/native/godot-logistics-smoke.log` | добавлен | 335 | `ac174d1e6be8ce681a10ccf9f02419ff1bb3017681483558625bf25aecb0015a` |
| `validation/cycle023/native/godot-orders-smoke.log` | добавлен | 461 | `5cd99f6951053ab7ffc00ab3865a4848ed694a24f3b7ee1967812e893a91c9ee` |
| `validation/cycle023/native/godot-recon-smoke.log` | добавлен | 785 | `f84565b14fe4a139920c3f821a10f2d8856732ae93671ceed3c3d741802c20ba` |
| `validation/cycle023/native/godot-rts-smoke.log` | добавлен | 263 | `510f61437fa95982bf43a437c319cd4c6697e0b29a883371d6230570ab137258` |
| `validation/cycle023/native/godot-smoke.log` | добавлен | 217 | `aee3eb0323f13c2f41415bcc4afcdace9bf234ef8887eafb6bf4f1478d9ac403` |
| `validation/cycle023/native/godot-traffic-smoke.log` | добавлен | 666 | `6cc6c8a6e83970748538a82062d6754a4c14cf7667e9fc18981a8989d61fa8da` |
| `validation/cycle023/native/godot-validation023.json` | добавлен | 17015 | `60fa29185e1962955641bbd8f0f1df2a581475b5309456f75167b898cd4f2940` |
| `validation/cycle023/native/godot-version.log` | добавлен | 32 | `edff16c1721dd4ae989cadf29a01f574ae8d51b118221f664725bd6980bbba5d` |
| `validation/cycle023/ordinary-matches.json` | добавлен | 19319 | `62a7d4cead5c6d11ee5271da9c75ce36d5c9b46db24eb5cd4171fc0b92f26403` |
| `validation/cycle023/python-test-run-final.json` | добавлен | 155 | `c9d3361bc1ca4389fdc2608e637a8f1affc5d5bf1c9a7d87314985b373aa5965` |
| `validation/cycle023/python-test-run.json` | добавлен | 149 | `33413673c14b5d461fb7765be07572ae0998fe183d63a98778ee3a0b05a8ec87` |
| `validation/cycle023/python-tests-final.log` | добавлен | 113241 | `b0c3dbe4151ed2b29dad858f5cb166107fae155a401f1b6e45232109ae0cb7ff` |
| `validation/cycle023/python-tests.log` | добавлен | 114183 | `8aff3e2fb64a70477ec28e9a7f58d90ba7885f49ac1680a6a94184232567f16a` |
| `validation/cycle023/verification-summary.json` | добавлен | 22784 | `2e1c28ac7a707b9969627ac4d5c1915c6898e0d22f6e089cd76d14a41f138f60` |
