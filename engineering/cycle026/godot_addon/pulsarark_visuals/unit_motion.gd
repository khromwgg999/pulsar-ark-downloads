extends RefCounted
## Presentation only: interpolate a received, adjacent move of an owned unit.
## Never predict positions, animate hidden entities, or change a simulation cell.
const MOBILE := ["scout", "rover", "harvester", "warden"]
const DURATION: float = 0.18
const MAX_ADJACENT_DISTANCE: float = 1.6
const POSITION_META: StringName = &"authoritative_position"
var reduced_motion: bool = false
var _records: Dictionary = {}
var _identity: String = ""
var _tick: int = -1
var _revision: int = -1

func reset() -> void:
    _records.clear()
    _identity = ""
    _tick = -1
    _revision = -1

func active_count() -> int:
    var count: int = 0
    for record in _records.values():
        if float(record["elapsed"]) < DURATION:
            count += 1
    return count

func _snapshot_identity(snapshot: Dictionary) -> String:
    var surface: Dictionary = snapshot.get("surface", {}) if snapshot.get("surface") is Dictionary else {}
    var frontier: Dictionary = snapshot.get("frontier", {}) if snapshot.get("frontier") is Dictionary else {}
    # The caller additionally resets on reconnect. A public snapshot does not
    # always include a persistent battle ID, so no server identity is invented.
    return JSON.stringify([
        snapshot.get("operation_id"), snapshot.get("battle_id"), snapshot.get("side", "human"),
        frontier.get("body"), frontier.get("player"), snapshot.get("size"), snapshot.get("ruleset", 1),
        snapshot.get("biome"), surface.get("version"), surface.get("digest"),
        snapshot.get("blocked", []) if surface.is_empty() else null, snapshot.get("objective")])

func _point(info: Dictionary) -> Vector3:
    var cell: Array = info.get("pos", [0, 0])
    var footprint: Array = info.get("footprint", [1, 1])
    if cell.size() != 2 or footprint.size() != 2:
        return Vector3.ZERO
    return Vector3(float(cell[0]) + float(footprint[0]) * 0.5, 0.0,
        float(cell[1]) + float(footprint[1]) * 0.5)

func _progress(record: Dictionary) -> float:
    return clampf(float(record["elapsed"]) / DURATION, 0.0, 1.0)

func _apply(node: Node3D, record: Dictionary) -> void:
    var progress: float = _progress(record)
    node.position = (record["from"] as Vector3).lerp(record["to"], progress)
    node.rotation.y = lerp_angle(float(record["yaw_from"]), float(record["yaw_to"]), progress)

func _record(node: Node3D, destination: Vector3, start: Vector3, elapsed: float) -> Dictionary:
    var direction: Vector3 = destination - start
    var yaw: float = node.rotation.y
    if direction.length_squared() > 0.0001:
        yaw = atan2(-direction.x, -direction.z)
    return {"node_id": node.get_instance_id(), "from": start, "to": destination,
        "elapsed": elapsed, "yaw_from": node.rotation.y, "yaw_to": yaw}

func sync(snapshot: Dictionary, nodes: Dictionary) -> void:
    if snapshot.is_empty():
        reset()
        return
    var next_identity: String = _snapshot_identity(snapshot)
    var next_tick: int = int(snapshot.get("tick", 0))
    var next_revision: int = int(snapshot.get("revision", -1))
    var discontinuity: bool = next_identity != _identity or next_tick < _tick
    if next_revision >= 0 and _revision >= 0 and next_revision < _revision:
        discontinuity = true
    if discontinuity:
        _records.clear()
    var next_frame: bool = not discontinuity and next_tick == _tick + 1
    var owned: Dictionary = {}
    var side: String = str(snapshot.get("side", "human"))
    for value in snapshot.get("entities", []):
        if not value is Dictionary:
            continue
        var info: Dictionary = value
        var id_value: String = str(info.get("id", ""))
        if not nodes.has(id_value) or not is_instance_valid(nodes[id_value]) or not nodes[id_value] is Node3D:
            continue
        var node: Node3D = nodes[id_value]
        var destination: Vector3 = _point(info)
        node.set_meta(POSITION_META, destination)
        if str(info.get("side", "")) != side or str(info.get("kind", "")) not in MOBILE:
            # The new observation is the sole location used for an enemy. There
            # is no delayed enemy path left after a fog boundary is crossed.
            node.position = destination
            _records.erase(id_value)
            continue
        owned[id_value] = true
        var prior: Dictionary = _records.get(id_value, {})
        if prior.is_empty() or int(prior["node_id"]) != node.get_instance_id():
            _records[id_value] = _record(node, destination, destination, DURATION)
        elif (prior["to"] as Vector3).is_equal_approx(destination):
            # Polling, selection changes and duplicate snapshots do not rewind
            # an already running presentation transition.
            if reduced_motion:
                prior["elapsed"] = DURATION
        else:
            var step_length: float = (prior["to"] as Vector3).distance_to(destination)
            # Finish any superseded transition at its received destination. If
            # packets arrive faster than the animation, interpolating from its
            # midpoint into a new turn would draw an unreceived diagonal path.
            var start: Vector3 = prior["to"]
            var animate: bool = next_frame and not reduced_motion and step_length <= MAX_ADJACENT_DISTANCE
            # A dropped tick, correction, teleport or new operation snaps. A
            # straight segment across unknown intermediate cells is not shown.
            _records[id_value] = _record(node, destination, start if animate else destination,
                0.0 if animate else DURATION)
        _apply(node, _records[id_value])
    for id_value in _records.keys():
        if not owned.has(id_value):
            _records.erase(id_value)
    _identity = next_identity
    _tick = next_tick
    _revision = next_revision

func advance(delta: float, nodes: Dictionary) -> void:
    var step: float = maxf(0.0, delta) if is_finite(delta) else 0.0
    for id_value in _records.keys():
        if not nodes.has(id_value) or not is_instance_valid(nodes[id_value]) or not nodes[id_value] is Node3D:
            _records.erase(id_value)
            continue
        var node: Node3D = nodes[id_value]
        var record: Dictionary = _records[id_value]
        if node.get_instance_id() != int(record["node_id"]):
            _records.erase(id_value)
            continue
        if float(record["elapsed"]) >= DURATION:
            continue
        record["elapsed"] = DURATION if reduced_motion else minf(DURATION, float(record["elapsed"]) + step)
        _apply(node, record)
