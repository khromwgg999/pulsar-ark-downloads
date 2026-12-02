extends SceneTree
const MOTION = preload("res://addons/pulsarark_visuals/unit_motion.gd")
const FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
const ORDER_VISUALS = preload("res://addons/pulsarark_visuals/order_visuals.gd")
var checks: int = 0
var failures: Array[String] = []

func check(ok: bool, label: String) -> void:
    checks += 1
    if not ok:
        failures.append(label)
        push_error(label)

func unit(id_value: String, side: String, point: Array, order: Variant = null) -> Dictionary:
    return {"id": id_value, "side": side, "kind": "scout", "pos": point, "order": order}

func snapshot(tick: int, units: Array) -> Dictionary:
    return {"size": 128, "tick": tick, "revision": tick, "side": "human", "entities": units,
        "surface": {"version": 1, "digest": "A"}, "ruleset": 10}

func _init() -> void:
    call_deferred("run")

func run() -> void:
    var motion = MOTION.new()
    var own := Node3D.new()
    var enemy := Node3D.new()
    root.add_child(own)
    root.add_child(enemy)
    var nodes := {"u": own, "e": enemy}
    var first := snapshot(0, [unit("u", "human", [1, 1]), unit("e", "android", [4, 4])])
    var immutable: String = JSON.stringify(first)
    motion.sync(first, nodes)
    check(own.position == Vector3(1.5, 0, 1.5), "first observation must snap")
    check(enemy.position == Vector3(4.5, 0, 4.5), "first enemy observation must snap")
    check(motion.active_count() == 0, "new observation must not create movement")
    check(JSON.stringify(first) == immutable, "motion must not change snapshot")
    var next := snapshot(1, [unit("u", "human", [2, 1]), unit("e", "android", [5, 4])])
    motion.sync(next, nodes)
    check(own.position == Vector3(1.5, 0, 1.5), "owned move starts from last received cell")
    check(own.get_meta("authoritative_position") == Vector3(2.5, 0, 1.5), "logical destination must be separate from visual position")
    check(enemy.position == Vector3(5.5, 0, 4.5), "enemy must snap immediately")
    check(motion.active_count() == 1, "only owned mobile unit may animate")
    motion.advance(0.09, nodes)
    check(own.position.is_equal_approx(Vector3(2, 0, 1.5)), "half transition stays inside authorized segment")
    var halfway: Vector3 = own.position
    motion.sync(next, nodes)
    check(own.position.is_equal_approx(halfway), "duplicate poll must not restart animation")
    motion.advance(1.0, nodes)
    check(own.position == Vector3(2.5, 0, 1.5) and motion.active_count() == 0, "motion ends at server destination without extrapolation")
    motion.sync(snapshot(2, [unit("u", "human", [10, 1])]), nodes)
    check(own.position == Vector3(10.5, 0, 1.5) and motion.active_count() == 0, "teleport snaps")
    motion.sync(snapshot(4, [unit("u", "human", [11, 1])]), nodes)
    check(own.position == Vector3(11.5, 0, 1.5) and motion.active_count() == 0, "skipped server tick snaps")
    motion.sync(snapshot(5, [unit("u", "human", [12, 1])]), nodes)
    motion.reduced_motion = true
    motion.advance(0.0, nodes)
    check(own.position == Vector3(12.5, 0, 1.5) and motion.active_count() == 0, "reduced motion snaps ongoing transition")
    motion.reduced_motion = false
    motion.sync(snapshot(6, [unit("u", "human", [13, 1])]), nodes)
    motion.sync(snapshot(7, []), nodes)
    check(motion.active_count() == 0, "disappeared entities lose all motion state")
    motion.sync(snapshot(8, [unit("u", "human", [15, 1])]), nodes)
    check(own.position == Vector3(15.5, 0, 1.5), "reappearing observation snaps")
    var changed := snapshot(9, [unit("u", "human", [16, 1])])
    changed["surface"]["digest"] = "B"
    motion.sync(changed, nodes)
    check(own.position == Vector3(16.5, 0, 1.5) and motion.active_count() == 0, "new map identity snaps")
    changed["tick"] = 1
    changed["revision"] = 1
    changed["entities"][0]["pos"] = [17, 1]
    motion.sync(changed, nodes)
    check(own.position == Vector3(17.5, 0, 1.5) and motion.active_count() == 0, "clock rewind snaps")
    var order_snapshot := snapshot(10, [
        unit("move", "human", [1, 1], {"kind": "move", "target": [90.0, 91.0]}),
        unit("attack", "human", [2, 1], {"kind": "attack", "target": "e"}),
        unit("hidden", "human", [3, 1], {"kind": "attack", "target": "secret"}),
        unit("stop", "human", [4, 1], {"kind": "stop", "target": null}),
        unit("hold", "human", [5, 1], {"kind": "hold", "target": [5, 1]}),
        unit("invalid", "human", [6, 1], {"kind": "move", "target": [128, 1]}),
        unit("fractional", "human", [7, 1], {"kind": "move", "target": [5.5, 1]}),
        unit("e", "android", [8, 8], {"kind": "move", "target": [20, 20]}),
        {"id": "ref", "side": "human", "kind": "refinery", "pos": [12, 12]},
        {"id": "ret", "side": "human", "kind": "harvester", "pos": [10, 10], "order": {"kind": "return", "target": "ref"}}])
    order_snapshot["contacts"] = [{"id": "secret", "pos": [99, 99], "age_ticks": 2}]
    var before: String = JSON.stringify(order_snapshot)
    var feedback: Array = FEEDBACK.describe(order_snapshot, ["move", "attack", "hidden", "stop", "hold", "invalid", "fractional", "e", "ref", "ret", "move"])
    check(feedback.size() == 5, "feedback must filter stale, foreign, building, duplicate and malformed entries")
    check(feedback[0]["target"] == [90, 91] and feedback[0]["target"][0] is int, "far destination remains valid integer coordinates")
    check(feedback[1]["target"] == [8, 8], "visible attack uses only current authorized target")
    check(feedback[2]["pos"] == feedback[2]["target"], "stop remains stationary")
    check(feedback[3]["pos"] == feedback[3]["target"], "hold remains stationary")
    check(feedback[4]["target"] == [12, 12], "return resolves only observed owned refinery")
    check(JSON.stringify(order_snapshot) == before, "feedback must not change snapshot")
    var own_attack: Dictionary = order_snapshot.duplicate(true)
    own_attack["entities"][7]["side"] = "human"
    check(FEEDBACK.describe(own_attack, ["attack"]).is_empty(), "attack feedback cannot target own unit")
    own_attack["entities"][8]["side"] = "android"
    check(FEEDBACK.describe(own_attack, ["ret"]).is_empty(), "return feedback cannot target enemy refinery")
    var capped_units: Array = []
    var capped_ids: Array = []
    for index in range(12):
        var id_value := "unit%d" % index
        capped_ids.append(id_value)
        capped_units.append(unit(id_value, "human", [index, 0], {"kind": "move", "target": [30, 30]}))
    check(FEEDBACK.describe(snapshot(0, capped_units), capped_ids).size() == 8, "feedback count is bounded by group maximum")
    var visuals=ORDER_VISUALS.new()
    root.add_child(visuals)
    visuals.sync(order_snapshot,["move","attack","hidden","stop","hold","ret"])
    check(visuals.routes==feedback,"3D directions must use exactly accepted authorized feedback")
    var first_mesh: int=visuals.get_child(0).mesh.get_instance_id()
    visuals.sync(order_snapshot,["move","attack","hidden","stop","hold","ret"])
    check(visuals.get_child(0).mesh.get_instance_id()==first_mesh,"duplicate feedback must not rebuild line geometry")
    visuals.sync(order_snapshot,[])
    check(visuals.routes.is_empty() and not visuals.get_child(0).visible,"cleared selection must remove previous order directions")
    visuals.queue_free()
    print("PULSAR_PRESENTATION_HELPERS_OK " + JSON.stringify({"checks": checks, "failures": failures}))
    own.queue_free()
    enemy.queue_free()
    await process_frame
    quit(0 if failures.is_empty() else 1)
