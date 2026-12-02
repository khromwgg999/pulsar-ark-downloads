extends RefCounted
## Local selection memory. Only the observer's live mobile IDs can enter a group.
## No gameplay commands, pathfinding or hidden-state lookups belong in this class.
const MOBILE_KINDS := ["scout", "rover", "harvester", "warden"]
const LIMIT := 8
const SLOT_NAMES := ["Альфа", "Бета", "Гамма"]
var slots: Dictionary = {1: [], 2: [], 3: []}
var own_mobile: Dictionary = {}
var own_entities: Dictionary = {}
var scope_key: String = ""
var last_tick: int = -1
var last_revision: int = -1

func clear() -> void:
    for slot in slots:slots[slot] = []
    own_mobile.clear()
    own_entities.clear()
    scope_key = ""
    last_tick = -1
    last_revision = -1

func sync(snapshot: Dictionary, connection_scope: String) -> bool:
    var frontier: Dictionary = snapshot.get("frontier", {})
    var surface: Dictionary = snapshot.get("surface", {})
    # Current demo endpoints serve one battle per connection. Explicit reconnect
    # rotates connection_scope, including for maps whose IDs happen to be reused.
    # Optional battle IDs are honoured if a future adapter exposes them.
    var identity := JSON.stringify([connection_scope, snapshot.get("side", "human"),
        snapshot.get("battle_id", snapshot.get("operation_id", frontier.get("battle_id", ""))),
        frontier.get("player", ""), frontier.get("body", ""),
        snapshot.get("size", 24), snapshot.get("ruleset", 1),
        snapshot.get("biome", "training"), surface.get("digest", "")])
    var tick: int = int(snapshot.get("tick", 0))
    var revision: int = int(snapshot.get("revision", -1))
    var changed: bool = not scope_key.is_empty() and (scope_key != identity or
        tick < last_tick or (revision >= 0 and last_revision >= 0 and revision < last_revision))
    if changed:
        for slot in slots:slots[slot] = []
    scope_key = identity
    last_tick = tick
    last_revision = revision
    own_mobile.clear()
    own_entities.clear()
    for value in snapshot.get("entities", []):
        if not value is Dictionary:continue
        var entity: Dictionary = value
        var id_value: String = str(entity.get("id", ""))
        if id_value.is_empty() or entity.get("side", "") != snapshot.get("side", "human"):continue
        if float(entity.get("hp", 0)) <= 0:continue
        own_entities[id_value] = true
        if entity.get("kind", "") in MOBILE_KINDS:own_mobile[id_value] = true
    for slot in slots:slots[slot] = valid_ids(slots[slot])
    return changed

func valid_ids(values: Array, limit: int = LIMIT) -> Array[String]:
    var result: Array[String] = []
    for value in values:
        var id_value: String = str(value)
        if own_mobile.has(id_value) and id_value not in result:
            result.append(id_value)
            if limit > 0 and result.size() >= limit:break
    return result

func choose(candidates: Array, previous: Array, additive: bool) -> Dictionary:
    var all_ids: Array = valid_ids(previous) if additive else []
    for id_value in valid_ids(candidates, 0):
        if id_value not in all_ids:all_ids.append(id_value)
    var ids: Array[String] = valid_ids(all_ids)
    return {"ids": ids, "eligible_count": all_ids.size(), "truncated": all_ids.size() > LIMIT}

func save_slot(slot: int, ids: Array) -> bool:
    if not slots.has(slot):return false
    var filtered := valid_ids(ids)
    if filtered.is_empty():return false
    slots[slot] = filtered.duplicate()
    return true

func recall_slot(slot: int) -> Array[String]:
    return valid_ids(slots.get(slot, []))

func slot_name(slot: int) -> String:
    return SLOT_NAMES[slot - 1] if slot >= 1 and slot <= SLOT_NAMES.size() else "Группа"
