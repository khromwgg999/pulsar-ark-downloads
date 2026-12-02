extends SceneTree
## Paid HUD -> DemoSession(5) HTTP. The trusted server alone advances time.
## Both queued miners and their cargo are produced through ordinary commands.
## Only the final terminal-control gate uses an explicit presentation fixture.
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
                "mode":ui.selected_mode,"status":ui.status_label.text,
                "base":ui.base_label.text,"cargo":ui.cargo_label.text,"state":ui.state})
        push_error("PULSAR_BASE_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"45-second base controls watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"Base preview must remain connected")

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
    var order_value: Variant=entity(uid).get("order")
    return str(order_value.get("kind","")) if order_value is Dictionary else ""

func observe_until(condition: Callable, message: String, timeout_ms: int=9000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func observe_ticks(count: int) -> bool:
    var from_tick: int=int(ui.state["tick"])
    return await observe_until(func(): return int(ui.state["tick"])>=from_tick+count,"Server must advance the scenario")

func choose(uid: String) -> bool:
    if ui.group_mode:ui.toggle_group()
    ui.set_mode("command")
    ui.handle_cell(cell(uid))
    return check(ui.chosen==uid,"Cell input must select the own entity")

func build(kind: String, point: Vector2i) -> bool:
    stage="building "+kind
    if not check(not ui.build_buttons[kind].disabled,"Completed prerequisites must unlock "+kind):return false
    ui.build_buttons[kind].pressed.emit()
    if kind=="factory":
        var hover := InputEventMouseMotion.new()
        hover.position=ui.cell_center([point.x,point.y])
        ui.board_input(hover)
        if not check(ui.placement_rect().size.is_equal_approx(Vector2(3,2)*ui.cell_size()),"Build preview must use the catalogue footprint"):return false
        if not check(ui.status_label.text.contains("при строительстве"),"Size preview must explain that placement is checked when building"):return false
    ui.handle_cell(point)
    if not await response():return false
    return check(not own_entity(kind).is_empty(),"Ordinary build command must create "+kind)

func train_miner(factory: String, expected_count: int) -> bool:
    if not choose(factory):return false
    if not check(not ui.train_buttons["harvester"].disabled,"Paid factory must allow a harvester"):return false
    var before: int=int(ui.state["credits"])
    ui.train_buttons["harvester"].pressed.emit()
    if not await response():return false
    if not check(int(ui.state["credits"])==before-35,"Harvester must cost the ordinary 35 credits"):return false
    return await observe_until(func(): return own_entities("harvester").size()==expected_count,"Paid harvester must leave the factory")

func harvest(uid: String) -> bool:
    if not choose(uid):return false
    ui.harvest_button.pressed.emit()
    ui.handle_cell(Vector2i(3,3))
    return await response()

func move_to(uid: String, destination: Vector2i) -> bool:
    if not choose(uid):return false
    if cell(uid)==destination:return true
    ui.handle_cell(destination)
    return await response()

func return_by_far_corner(uid: String, refinery: String) -> bool:
    if not choose(uid):return false
    ui.return_button.pressed.emit()
    if not check(ui.selected_mode=="return","Loaded miner must enter return targeting"):return false
    ui.handle_cell(Vector2i(1,4))
    if not await response():return false
    return check(order_kind(uid)=="return" and entity(uid)["order"]["target"]==refinery,"Any refinery footprint cell must resolve the same return target")

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(45.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    stage="legacy footprint and capability fallback"
    for version in [1,2,3,4]:
        ui.state={"side":"human","ruleset":version,"entities":[],"catalogue":{}}
        ui.refresh_base()
        if not check(not ui.rally_button.visible and not ui.clear_rally_button.visible and not ui.base_label.visible,"Old responses must hide base-service controls"):return
    if not check(ui.footprint_for({"pos":[1,1]})==Vector2i.ONE,"Old entities must occupy one displayed tile"):return
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to footprint rules"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==5,"Native base scenario needs ruleset 5"):return
    if not check(ui.rally_button.visible and ui.rally_button.disabled,"No selected factory means no rally command"):return
    if not await build("generator",Vector2i(0,1)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","refinery").get("available",false)),"Generator must finish"):return
    if not await build("refinery",Vector2i(0,3)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","factory").get("available",false)),"Refinery must finish"):return
    if not await build("factory",Vector2i(3,0)):return
    var factory: String=str(own_entity("factory")["id"])
    var refinery: String=str(own_entity("refinery")["id"])
    if not await observe_until(func(): return bool(entity(factory).get("is_ready",false)),"Factory must finish"):return
    if not check(int(ui.state["credits"])==75,"Completed base must cost exactly 185 credits"):return
    stage="selecting the far building corner"
    ui.set_mode("command")
    ui.handle_cell(Vector2i(5,1))
    if not check(ui.chosen==factory and not ui.rally_button.disabled,"Far factory corner must select the complete footprint"):return
    var rectangle: Rect2=ui.entity_rect(entity(factory))
    if not check(rectangle.size.is_equal_approx(Vector2(3,2)*ui.cell_size()),"2D factory must span three by two cells"):return
    if not check(rectangle.get_center().is_equal_approx(ui.offset()+Vector2(4.5,1)*ui.cell_size()),"2D building center must follow its footprint"):return
    stage="setting a real rally"
    ui.rally_button.pressed.emit()
    if not check(ui.selected_mode=="rally","Rally button must enter cell targeting"):return
    ui.handle_cell(Vector2i(6,3))
    if not check(ui.busy and ui.rally_button.disabled,"In-flight command must disable rally controls"):return
    if not await response():return
    if not check(entity(factory)["rally"]==[6.0,3.0] and ui.base_label.text.contains("6, 3"),"Server rally must appear in the selected factory panel"):return
    stage="3D geometry and rally marker"
    ui.toggle_view()
    var model: Node3D=ui.tactical.nodes[factory]
    if not check(model.position.is_equal_approx(Vector3(4.5,0,1)),"3D building center must match the same footprint"):return
    var body: MeshInstance3D=model.get_node("BuildingBody")
    if not check(body.mesh.size.is_equal_approx(Vector3(2.72,0.53,1.72)),"3D factory body must cover three by two cells with margins"):return
    if not check(ui.tactical.selection_frame.visible and ui.tactical.selection_frame.scale==Vector3(3,1,2),"Building selection frame must cover its footprint"):return
    if not check(ui.tactical.rally_marker.visible and ui.tactical.rally_marker.position.is_equal_approx(Vector3(6.5,0.08,3.5)),"3D rally marker must match the authoritative point"):return
    ui.toggle_view()
    stage="producing with the rally policy"
    if not await train_miner(factory,1):return
    var first: String=str(own_entities("harvester")[0]["id"])
    if not check(order_kind(first)=="move" and entity(first)["order"]["target"]==[6.0,3.0],"New civilian must receive the factory's move order"):return
    stage="changing then clearing only future policy"
    if not choose(factory):return
    ui.rally_button.pressed.emit();ui.handle_cell(Vector2i(7,3))
    if not await response():return
    if not check(order_kind(first)=="move" and entity(first)["order"]["target"]==[6.0,3.0],"Changing rally cannot rewrite an existing unit's order"):return
    ui.clear_rally_button.pressed.emit()
    if not await response():return
    if not check(entity(factory)["rally"]==null and ui.clear_rally_button.disabled,"Clear button must remove the factory policy"):return
    if not check(order_kind(first)=="move" and entity(first)["order"]["target"]==[6.0,3.0],"Clearing rally cannot cancel an existing route"):return
    if not await train_miner(factory,2):return
    var second: String=""
    for miner in own_entities("harvester"):
        if str(miner["id"])!=first:second=str(miner["id"])
    if not check(not second.is_empty() and entity(second).get("order")==null,"Production after clearing rally must wait for a player order"):return
    if not check(int(ui.state["credits"])==5,"Two miners must be paid from the remaining base budget"):return
    stage="mining real cargo for both carriers"
    if not await harvest(first):return
    if not await harvest(second):return
    if not await observe_until(func(): return int(entity(first).get("cargo",{}).get("amount",0))>=10 and int(entity(second).get("cargo",{}).get("amount",0))>=10,"Both paid miners must extract actual finite ore"):return
    ui.toggle_group();ui.handle_cell(cell(first));ui.handle_cell(cell(second))
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    var total_cargo: int=int(entity(first)["cargo"]["amount"])+int(entity(second)["cargo"]["amount"])
    if not check(total_cargo>=20 and int(ui.state["credits"])==5,"Mining must fill both machines without income"):return
    stage="positioning loaded miners at two refinery edges"
    if not await move_to(first,Vector2i(2,3)):return
    if not await move_to(second,Vector2i(2,4)):return
    if not await observe_until(func(): return cell(first)==Vector2i(2,3) and cell(second)==Vector2i(2,4),"Manual loaded routes must reach distinct refinery edges"):return
    # Synchronize on a fresh server tick, then submit both ordinary returns
    # before the next one. No client-side tick or fabricated queue is used.
    if not await observe_ticks(1):return
    if not await return_by_far_corner(first,refinery):return
    if not await return_by_far_corner(second,refinery):return
    stage="observing the live shared unloading queue"
    if not await observe_until(func(): return entity(refinery).get("service",{}).get("queue",[]).size()==2,"Both carriers must join one actual service queue"):return
    var service: Dictionary=entity(refinery)["service"]
    if not check(int(service["slots"])==1 and service["head"]!=null and bool(service["powered"]),"Refinery must report one powered service slot"):return
    var waiting: String=second if str(service["head"])==first else first
    if not choose(waiting):return
    if not check(str(entity(waiting)["cargo"]["state"])=="waiting_queue" and int(entity(waiting)["cargo"]["queue_position"])==2 and ui.cargo_label.text.contains("2 / 2"),"Waiting carrier must show its real queue position"):return
    ui.set_mode("command");ui.handle_cell(Vector2i(1,4))
    if not check(ui.chosen==refinery and ui.base_label.visible and ui.base_label.text.contains("В очереди: 2") and ui.base_label.text.contains("Первый:"),"Any refinery cell must select and display its live queue"):return
    if not await observe_until(func(): return int(ui.state["logistics"]["delivered"])==total_cargo,"Exclusive service must deliver both actual loads"):return
    if not check(int(ui.state["credits"])==5+total_cargo and int(entity(first)["cargo"]["amount"])==0 and int(entity(second)["cargo"]["amount"])==0,"Credits and cargo must match completed unloading"):return
    if not await observe_ticks(3):return
    if not check(int(ui.state["credits"])==5+total_cargo and int(ui.state["logistics"]["delivered"])==total_cargo,"Completed deliveries cannot pay twice"):return
    stage="manual assistance and automation gates"
    if not choose(factory):return
    ui.send_action({"action":"control","mode":"assist"})
    if not await response():return
    if not check(not ui.rally_button.disabled,"Assistance must retain manual factory policy control"):return
    ui.toggle_group()
    if not check(ui.rally_button.disabled,"Group selection cannot set a factory policy"):return
    ui.toggle_group()
    if not choose(factory):return
    ui.send_action({"action":"control","mode":"auto"})
    if not await response():return
    if not check(ui.rally_button.disabled and ui.clear_rally_button.disabled,"Full auto must disable manual factory policy controls"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not await response():return
    if not check(not ui.rally_button.disabled,"Returning control must restore rally targeting"):return
    var last_live_tick: int=int(ui.state["tick"])
    stage="presentation-only terminal gate"
    var projected: Dictionary=ui.state.duplicate(true)
    projected["winner"]="human"
    ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),JSON.stringify(projected).to_utf8_buffer())
    if not check(ui.rally_button.disabled and ui.clear_rally_button.disabled,"A terminal response must disable factory commands"):return
    finished=true
    print("PULSAR_BASE_SMOKE_OK "+JSON.stringify({"ruleset":5,"legacy_fallback":true,"footprint_selection":true,"geometry_2d":true,"geometry_3d":true,"size_preview":true,"rally_marker":true,"rally_future_only":true,"two_paid_harvesters":true,"live_refinery_queue":true,"queue_position":true,"refinery_far_corner_return":true,"delivered_amount":total_cargo,"single_delivery":true,"manual_assist_auto_gates":true,"terminal_gate_projection_only":true,"last_live_tick":last_live_tick}))
    quit()
