extends RefCounted
## Destinations of accepted public orders, never a promised path or local order.
## No lookup in contacts: a remembered enemy is not a currently observed target.
const MOBILE := ["scout", "rover", "harvester", "warden"]
const MAX_SELECTED: int = 8
const LABELS := {
    "move": "Движение", "attack_move": "Движение с атакой", "investigate": "Проверка района",
    "attack": "Атака видимой цели", "harvest": "Добыча", "return": "Доставка груза",
    "stop": "Стоп", "hold": "Удержание позиции"}

static func _cell(value: Variant, size: int) -> Array:
    if not value is Array or value.size() != 2:
        return []
    for coordinate in value:
        if not coordinate is int and not coordinate is float:
            return []
        if not is_finite(float(coordinate)) or float(coordinate) != floorf(float(coordinate)):
            return []
        if float(coordinate) < 0.0 or float(coordinate) >= float(size):
            return []
    return [int(value[0]), int(value[1])]

static func describe(snapshot: Dictionary, selected_ids: Array) -> Array[Dictionary]:
    var result: Array[Dictionary] = []
    var entities: Dictionary = {}
    var seen: Dictionary = {}
    var side: String = str(snapshot.get("side", "human"))
    var size: int = int(snapshot.get("size", 24))
    if size <= 0:
        return result
    for value in snapshot.get("entities", []):
        if value is Dictionary:
            entities[str(value.get("id", ""))] = value
    for selected_id in selected_ids:
        var id_value: String = str(selected_id)
        if seen.has(id_value):
            continue
        seen[id_value] = true
        var unit: Dictionary = entities.get(id_value, {})
        if str(unit.get("side", "")) != side or str(unit.get("kind", "")) not in MOBILE:
            continue
        var source: Array = _cell(unit.get("pos"), size)
        var accepted: Variant = unit.get("order")
        if source.is_empty() or not accepted is Dictionary:
            continue
        var order: Dictionary = accepted
        var kind: String = str(order.get("kind", ""))
        var target: Array = []
        var target_id: String = ""
        if kind in ["move", "attack_move", "investigate", "harvest"]:
            target = _cell(order.get("target"), size)
        elif kind in ["stop", "hold"]:
            target = source.duplicate()
        elif kind in ["attack", "return"] and order.get("target") is String:
            target_id = str(order["target"])
            var observed: Dictionary = entities.get(target_id, {})
            if observed.is_empty():
                continue
            if kind == "attack" and str(observed.get("side", "")) == side:
                continue
            if kind == "return" and (str(observed.get("side", "")) != side or str(observed.get("kind", "")) != "refinery"):
                continue
            target = _cell(observed.get("pos"), size)
        if target.is_empty() or not LABELS.has(kind):
            continue
        result.append({"id": id_value, "kind": kind, "label": LABELS[kind],
            "pos": source, "target": target, "target_id": target_id,
            "direction_only": true})
        if result.size() >= MAX_SELECTED:
            break
    return result
