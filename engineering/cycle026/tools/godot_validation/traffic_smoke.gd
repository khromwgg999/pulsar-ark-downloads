extends SceneTree
## Live HUD -> DemoSession(6) HTTP with a paid base and two paid scouts.
## A common rally creates the actual obstruction: the first scout holds it,
## the second waits. Geometry checks inspect scene data, not rendered pixels.
var ui: Control
var stage: String="initializing"
var failed: bool=false
var finished: bool=false

func _initialize() -> void:
    call_deferred("run")

func check(condition: bool, message: String) -> bool:
    if condition:return true
    if not failed:
        failed=true
        var detail: Dictionary={"stage":stage,"message":message}
        if is_instance_valid(ui):
            detail.merge({"tick":ui.state.get("tick",-1),"chosen":ui.chosen,
                "mode":ui.selected_mode,"selection":ui.selection_label.text,
                "status":ui.status_label.text,"state":ui.state})
        push_error("PULSAR_TRAFFIC_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"45-second traffic watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"Traffic preview must remain connected")

func own_entities(kind: String) -> Array:
    var found: Array=[]
    for value in ui.state.get("entities",[]):
        if value.get("side","")=="human" and value.get("kind","")==kind:found.append(value)
    return found

func own_entity(kind: String) -> Dictionary:
    var values := own_entities(kind)
    return {} if values.is_empty() else values[0]

func entity(uid: String) -> Dictionary:
    return ui.entity_for(uid)

func cell(uid: String) -> Vector2i:
    var point: Array=entity(uid).get("pos",[-100,-100])
    return Vector2i(int(point[0]),int(point[1]))

func order_kind(uid: String) -> String:
    var value: Variant=entity(uid).get("order")
    return str(value.get("kind","")) if value is Dictionary else ""

func waiting_ticks(uid: String) -> int:
    return int(entity(uid).get("traffic",{}).get("waiting_ticks",0))

func waiting_scout() -> String:
    for scout in own_entities("scout"):
        if bool(scout.get("traffic",{}).get("waiting",false)) and waiting_ticks(str(scout["id"]))>0:
            return str(scout["id"])
    return ""

func observe_until(condition: Callable, message: String, timeout_ms: int=9000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func observe_ticks(count: int) -> bool:
    var from_tick: int=int(ui.state["tick"])
    return await observe_until(func(): return int(ui.state["tick"])>=from_tick+count,"The server must advance time")

func choose(uid: String) -> bool:
    if ui.group_mode:ui.toggle_group()
    ui.set_mode("command")
    ui.handle_cell(cell(uid))
    return check(ui.chosen==uid,"Cell input must select the own entity")

func build(kind: String, point: Vector2i) -> bool:
    stage="building "+kind
    if not check(not ui.build_buttons[kind].disabled,"Completed prerequisites must unlock "+kind):return false
    ui.build_buttons[kind].pressed.emit()
    ui.handle_cell(point)
    if not await response():return false
    return check(not own_entity(kind).is_empty(),"Paid build must create "+kind)

func train_scout(factory: String, expected_count: int) -> bool:
    if not choose(factory):return false
    if not check(not ui.train_buttons["scout"].disabled,"Factory must permit paid scout production"):return false
    var before: int=int(ui.state["credits"])
    ui.train_buttons["scout"].pressed.emit()
    if not await response():return false
    if not check(int(ui.state["credits"])==before-30,"Scout must cost the ordinary 30 credits"):return false
    return await observe_until(func(): return own_entities("scout").size()==expected_count,"Paid scout must leave the factory")

func check_geometry() -> bool:
    stage="numeric objective geometry from the live server snapshot"
    var core: Array=ui.state.get("objective_cells",[])
    var zone: Array=ui.state.get("capture_cells",[])
    if not check(core.size()==4 and zone.size()==12,"Even map must expose four core and twelve capture cells"):return false
    for section in ["objective_cells","capture_cells"]:
        var points: Array=ui.state[section]
        var rectangles: Array=ui.objective_tile_rects(section)
        if not check(rectangles.size()==points.size(),"Every authorized objective tile needs a 2D rectangle"):return false
        for i in range(points.size()):
            var point: Array=points[i]
            var expected := Rect2(ui.offset()+Vector2(float(point[0]),float(point[1]))*ui.cell_size(),Vector2.ONE*ui.cell_size())
            var actual: Rect2=rectangles[i]
            if not check(actual.is_equal_approx(expected),"2D objective cells must cover their exact grid tiles"):return false
    var center: Vector2=ui.offset()+Vector2.ONE*float(ui.state["size"])*0.5*ui.cell_size()
    if not check(ui.objective_center().is_equal_approx(center),"Capture arc must use the center of the four-cell core"):return false
    ui.toggle_view()
    if not check(ui.tactical.visible and ui.tactical.objective_tiles.size()==4 and ui.tactical.capture_tiles.size()==12,"3D must display all core and capture cells"):return false
    for section in ["objective_cells","capture_cells"]:
        var points: Array=ui.state[section]
        var tiles: Array=ui.tactical.objective_tiles if section=="objective_cells" else ui.tactical.capture_tiles
        for i in range(points.size()):
            var mesh: BoxMesh=tiles[i].mesh as BoxMesh
            var point: Array=points[i]
            if not check(mesh!=null and is_equal_approx(mesh.size.x,1.0) and is_equal_approx(mesh.size.z,1.0),"3D objective tile must occupy one full grid cell"):return false
            if not check(is_equal_approx(tiles[i].position.x,float(point[0])+0.5) and is_equal_approx(tiles[i].position.z,float(point[1])+0.5),"3D objective tile must match its server coordinates"):return false
    var ground_center := Vector3(float(ui.state["size"])*0.5,0,float(ui.state["size"])*0.5)
    if not check(ui.tactical.objective_marker.position.is_equal_approx(ground_center),"3D marker must share the core centroid"):return false
    var cache: Array=JSON.parse_string(ui.tactical.map_key)
    if not check(cache.size()==8 and cache[6]==core and cache[7]==zone,"Ground cache must include the exact core and capture geometry"):return false
    ui.toggle_view()
    return check(ui.board.visible and not ui.tactical.visible,"The command map must return to 2D")

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(45.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to traffic rules"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==6,"Traffic flow requires ruleset 6"):return
    if not check_geometry():return
    if not await build("generator",Vector2i(0,1)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","refinery").get("available",false)),"Generator must finish"):return
    if not await build("refinery",Vector2i(0,3)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","factory").get("available",false)),"Refinery must finish"):return
    if not await build("factory",Vector2i(3,0)):return
    var factory: String=str(own_entity("factory")["id"])
    if not await observe_until(func(): return bool(entity(factory).get("is_ready",false)),"Factory must finish"):return
    if not check(int(ui.state["credits"])==75,"Ordinary base must cost 185 credits"):return
    stage="setting a shared production destination"
    if not choose(factory):return
    ui.rally_button.pressed.emit()
    ui.handle_cell(Vector2i(6,4))
    if not await response():return
    if not check(entity(factory).get("rally")==[6.0,4.0],"Rally button and cell input must set the real policy"):return
    if not await train_scout(factory,1):return
    if not await train_scout(factory,2):return
    if not check(int(ui.state["credits"])==15,"Both scouts must be paid at normal prices"):return
    var scouts: Array=own_entities("scout")
    var first: String=str(scouts[0]["id"])
    var second: String=str(scouts[1]["id"])
    stage="observing an actual occupied rally destination"
    if not await observe_until(func(): return not waiting_scout().is_empty() and (cell(first)==Vector2i(6,4) or cell(second)==Vector2i(6,4)),"One scout must hold the rally while the other waits for its occupied cell"):return
    var waiting: String=waiting_scout()
    var holding: String=second if waiting==first else first
    if not check(order_kind(holding)=="hold" and cell(holding)==Vector2i(6,4),"The blocking scout must have reached its real rally and Hold"):return
    if not choose(waiting):return
    var observed_wait: int=waiting_ticks(waiting)
    if not check(observed_wait>=1 and ui.selection_label.text.contains("Ожидает прохода: %d такт." % observed_wait),"Selected scout must display the authoritative waiting time"):return
    stage="stopping the waiting scout"
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    if not check(order_kind(waiting)=="stop" and waiting_ticks(waiting)==0 and not ui.selection_label.text.contains("Ожидает прохода"),"Stop must clear actual traffic wait and its label"):return
    if not await observe_ticks(1):return
    if not check(waiting_ticks(waiting)==0,"Stopped scout must not accumulate traffic wait"):return
    stage="a new route replaces the occupied destination"
    ui.tactical_buttons["attack_move"].pressed.emit()
    ui.handle_cell(Vector2i(6,4))
    if not await response():return
    if not await observe_until(func(): return waiting_ticks(waiting)>0,"A repeated occupied destination must create real waiting again"):return
    ui.toggle_group()
    ui.handle_cell(cell(first));ui.handle_cell(cell(second))
    if not check(ui.selected_group.size()==2,"Both paid scouts must be selected as a group"):return
    ui.handle_cell(Vector2i(7,5))
    if not await response():return
    var targets: Dictionary={}
    for uid in [first,second]:
        var order_value: Variant=entity(uid).get("order")
        if not check(order_value is Dictionary and str(order_value.get("kind",""))=="move","Group destination must issue ordinary movement"):return
        var point: Array=order_value["target"]
        targets[uid]=Vector2i(int(point[0]),int(point[1]))
        if not check(waiting_ticks(uid)==0,"New group movement must reset previous wait"):return
    if not check(targets[first]!=targets[second],"Group movement must allocate distinct destinations"):return
    if not choose(waiting):return
    if not check(not ui.selection_label.text.contains("Ожидает прохода"),"New movement must clear the selected waiting label"):return
    if not await observe_until(func(): return cell(first)==targets[first] and cell(second)==targets[second],"Both scouts must actually reach their distinct group positions"):return
    ui.toggle_group();ui.handle_cell(cell(first));ui.handle_cell(cell(second))
    ui.tactical_buttons["hold"].pressed.emit()
    if not await response():return
    if not check(order_kind(first)=="hold" and order_kind(second)=="hold","Group Hold must reach the trusted simulation"):return
    stage="assistance and full automation controls"
    ui.send_action({"action":"control","mode":"assist"})
    if not await response():return
    if not await observe_ticks(2):return
    if not check(cell(first)==targets[first] and cell(second)==targets[second] and order_kind(first)=="hold" and order_kind(second)=="hold","Assistance must retain both explicit Hold orders"):return
    ui.send_action({"action":"control","mode":"auto"})
    if not await response():return
    if not check(ui.tactical_buttons["stop"].disabled and ui.tactical_buttons["hold"].disabled,"Full auto must gate manual movement controls"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not await response():return
    if not check(not ui.tactical_buttons["hold"].disabled,"Taking control must restore the group command"):return
    finished=true
    print("PULSAR_TRAFFIC_SMOKE_OK "+JSON.stringify({"ruleset":6,"live_flow":{"paid_base":185,"paid_scouts":2,"remaining_credits_after_purchase":15,"shared_rally_occupied":true,"waiting_ticks_observed":observed_wait,"stop_clears_wait":true,"new_group_order_clears_wait":true,"distinct_group_arrivals":true,"group_hold":true,"assist_preserves_orders":true,"auto_manual_gate":true,"last_live_tick":int(ui.state["tick"])},"numeric_geometry":{"core_cells":4,"capture_cells":12,"exact_2d_tiles":true,"exact_3d_tiles":true,"shared_core_center":true,"ground_cache_includes_geometry":true},"rendered_pixels_verified":false,"fabricated_simulation_state":false}))
    quit()
