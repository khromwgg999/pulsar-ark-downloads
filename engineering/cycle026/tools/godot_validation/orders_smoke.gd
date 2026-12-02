extends SceneTree
## Actual HUD -> DemoSession(4) HTTP; only the server scheduler advances ticks.
## Final draw-label checks use explicit presentation-only response fixtures.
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
                "group":ui.selected_group,"mode":ui.selected_mode,
                "status":ui.status_label.text,"orders":ui.order_label.text,
                "state":ui.state})
        push_error("PULSAR_ORDERS_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"40-second tactical orders watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"Tactical preview must remain connected")

func own_entity(kind: String) -> Dictionary:
    for value in ui.state.get("entities",[]):
        if value.get("side","")=="human" and value.get("kind","")==kind:return value
    return {}

func entity(uid: String) -> Dictionary:
    for value in ui.state.get("entities",[]):
        if str(value.get("id",""))==uid:return value
    return {}

func order_kind(uid: String) -> String:
    var value: Variant=entity(uid).get("order")
    return str(value.get("kind","")) if value is Dictionary else ""

func cell(uid: String) -> Vector2i:
    var position: Array=entity(uid).get("pos",[-100,-100])
    return Vector2i(int(position[0]),int(position[1]))

func observe_until(condition: Callable, message: String, timeout_ms: int=7000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func observe_ticks(count: int) -> bool:
    var from_tick: int=int(ui.state["tick"])
    return await observe_until(func(): return int(ui.state["tick"])>=from_tick+count,"Only server ticks must advance the scenario")

func build(kind: String, position: Vector2i) -> bool:
    stage="building "+kind
    if not check(not ui.build_buttons[kind].disabled,"Completed prerequisites must unlock "+kind):return false
    ui.build_buttons[kind].pressed.emit()
    ui.handle_cell(position)
    if not await response():return false
    return check(not own_entity(kind).is_empty(),"Ordinary build command must create "+kind)

func choose(uid: String) -> bool:
    ui.set_mode("command")
    ui.handle_cell(cell(uid))
    return check(ui.chosen==uid,"Cell input must select the requested own unit")

func train(kind: String) -> bool:
    var factory: Dictionary=own_entity("factory")
    if not choose(str(factory["id"])):return false
    if not await observe_until(func(): return not ui.train_buttons[kind].disabled,"Selected factory must allow production"):return false
    var before: int=int(ui.state["credits"])
    var price: int=int(ui.catalogue_entry("units",kind)["cost"])
    ui.train_buttons[kind].pressed.emit()
    if not await response():return false
    if not check(int(ui.state["credits"])==before-price,"Production must charge its server price"):return false
    return await observe_until(func(): return not own_entity(kind).is_empty(),"Queued unit must finish production")

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(40.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    stage="legacy catalogue fallback"
    for version in [1,2,3]:
        ui.state={"side":"human","entities":[],"credits":260}
        if version>1:ui.state.merge({"ruleset":version,"catalogue":{"units":[],"buildings":[]}})
        ui.refresh_tactical_orders()
        if not check(not ui.order_label.visible,"Old responses must hide own-order panel"):return
        for kind in ["stop","hold","attack_move"]:
            if not check(not ui.tactical_buttons[kind].visible,"Old responses must hide new tactical controls"):return
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to tactical controls"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==4,"Fixture must use tactical rules"):return
    for kind in ["stop","hold","attack_move"]:
        if not check(ui.tactical_buttons[kind].visible and ui.tactical_buttons[kind].disabled,"Empty selection must disable supported tactical commands"):return
    if not await build("generator",Vector2i(1,2)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","refinery").get("available",false)),"Generator must complete"):return
    if not await build("refinery",Vector2i(2,1)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","factory").get("available",false)),"Refinery must complete"):return
    if not await build("factory",Vector2i(2,2)):return
    stage="producing an ordinary harvester"
    if not await train("harvester"):return
    var miner: String=str(own_entity("harvester")["id"])
    if not choose(miner):return
    if not check(ui.tactical_buttons["attack_move"].disabled,"Unarmed harvester cannot attack-move"):return
    if not check(not ui.tactical_buttons["stop"].disabled and not ui.tactical_buttons["hold"].disabled,"Harvester must support stop and hold"):return
    ui.harvest_button.pressed.emit()
    ui.handle_cell(Vector2i(3,3))
    if not await response():return
    if not await observe_until(func(): return int(entity(miner).get("cargo",{}).get("amount",0))>0,"Harvester must acquire real cargo"):return
    stage="stopping a loaded harvester"
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    var stopped_cargo: int=int(entity(miner)["cargo"]["amount"])
    var stopped_credits: int=int(ui.state["credits"])
    var miner_cell := cell(miner)
    if not check(stopped_cargo>0 and order_kind(miner)=="stop","Stop must preserve the carried resource and be observable"):return
    if not check(ui.order_label.visible and ui.order_label.text.contains("Стоп"),"Selected own order must show Stop"):return
    if not await observe_ticks(3):return
    if not check(cell(miner)==miner_cell and int(entity(miner)["cargo"]["amount"])==stopped_cargo and int(ui.state["credits"])==stopped_credits,"Stopped miner cannot move, extract or deliver automatically"):return
    stage="holding loaded cargo"
    ui.tactical_buttons["hold"].pressed.emit()
    if not await response():return
    if not check(order_kind(miner)=="hold" and ui.order_label.text.contains("Удержание"),"Hold must show its own authoritative order"):return
    if not await observe_ticks(2):return
    if not check(cell(miner)==miner_cell and int(entity(miner)["cargo"]["amount"])==stopped_cargo,"Hold must leave a civilian and its cargo in place"):return
    stage="producing a paid combat unit"
    if not await train("scout"):return
    var scout: String=str(own_entity("scout")["id"])
    if not choose(scout):return
    if not check(not ui.tactical_buttons["attack_move"].disabled,"Armed own unit must allow attack-move"):return
    var scout_start := cell(scout)
    stage="attack-move through button and cell input"
    ui.tactical_buttons["attack_move"].pressed.emit()
    if not check(ui.selected_mode=="attack_move","Attack-move must enter destination targeting"):return
    ui.handle_cell(Vector2i(8,9))
    if not check(not ui.busy and ui.status_label.text.contains("проходимую"),"Blocked destination must explain valid terrain without a request"):return
    ui.handle_cell(Vector2i(5,3))
    if not await response():return
    if not check(order_kind(scout)=="attack_move" and ui.order_label.text.contains("Движение с атакой"),"Server must acknowledge the destination and show the new order"):return
    if not await observe_until(func(): return cell(scout)!=scout_start,"Attack-move must actually advance the unit"):return
    stage="holding during the route"
    ui.tactical_buttons["hold"].pressed.emit()
    if not await response():return
    var held_cell := cell(scout)
    if not await observe_ticks(2):return
    if not check(cell(scout)==held_cell and order_kind(scout)=="hold","Hold must stop route movement"):return
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    if not await observe_ticks(2):return
    if not check(cell(scout)==held_cell and order_kind(scout)=="stop","Stop must remain an explicit waiting order"):return
    stage="resuming the route and holding at its destination"
    ui.tactical_buttons["attack_move"].pressed.emit()
    ui.handle_cell(Vector2i(6,3))
    if not await response():return
    if not await observe_until(func(): return cell(scout)==Vector2i(6,3) and order_kind(scout)=="hold","Completed attack-move must become Hold at the destination"):return
    stage="mixed group selection and immediate commands"
    ui.toggle_group()
    ui.handle_cell(cell(miner))
    ui.handle_cell(cell(scout))
    if not check(ui.selected_group.size()==2 and ui.tactical_buttons["attack_move"].disabled,"Mixed group must retain selection and reject an unarmed attack-move"):return
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    if not check(order_kind(miner)=="stop" and order_kind(scout)=="stop","Group Stop must use the real group route"):return
    ui.tactical_buttons["hold"].pressed.emit()
    if not await response():return
    if not check(order_kind(miner)=="hold" and order_kind(scout)=="hold" and ui.order_label.text.contains("ПРИКАЗЫ ГРУППЫ"),"Group Hold must show both authoritative orders"):return
    if not check(int(entity(miner)["cargo"]["amount"])==stopped_cargo,"Group orders cannot discard cargo"):return
    ui.handle_cell(cell(miner))
    if not check(ui.selected_group.size()==1 and not ui.tactical_buttons["attack_move"].disabled,"Removing civilian must enable the selected combat group"):return
    ui.tactical_buttons["attack_move"].pressed.emit()
    if not check(ui.group_mode and ui.selected_group.size()==1,"Attack-move targeting must not clear the group"):return
    ui.handle_cell(Vector2i(7,3))
    if not await response():return
    if not await observe_until(func(): return cell(scout)==Vector2i(7,3) and order_kind(scout)=="hold","Group attack-move must finish at its assigned position"):return
    stage="manual assistance and automation gates"
    ui.send_action({"action":"control","mode":"assist"})
    if not await response():return
    if not await observe_ticks(3):return
    if not check(order_kind(scout)=="hold" and order_kind(miner)=="hold" and cell(scout)==Vector2i(7,3),"Assistance must preserve explicit player orders"):return
    ui.send_action({"action":"control","mode":"auto"})
    if not await response():return
    for kind in ["stop","hold","attack_move"]:
        if not check(ui.tactical_buttons[kind].disabled,"Full automation must disable manual tactical commands"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not await response():return
    if not check(not ui.tactical_buttons["hold"].disabled,"Taking control must restore valid tactical actions"):return
    ui.toggle_view()
    if not check(ui.tactical.visible and not ui.board.visible,"3D view must remain available"):return
    ui.toggle_view()
    if not check(ui.board.visible and not ui.tactical.visible,"2D view must remain available"):return
    var last_live_tick: int=int(ui.state["tick"])
    stage="presentation-only terminal draw responses"
    var projected: Dictionary=ui.state.duplicate(true)
    projected["winner"]="draw"
    ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),JSON.stringify(projected).to_utf8_buffer())
    if not check(ui.status_label.text.contains("НИЧЬЯ"),"Standalone draw projection must be explicit"):return
    projected["state"]="draw"
    projected["frontier"]={"owner":"fixture-defender"}
    ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),JSON.stringify(projected).to_utf8_buffer())
    if not check(ui.status_label.text.contains("НИЧЬЯ") and ui.status_label.text.contains("fixture-defender"),"Persistent draw projection must retain the planet owner"):return
    for kind in ["stop","hold","attack_move"]:
        if not check(ui.tactical_buttons[kind].disabled,"Terminal projection must disable tactical commands"):return
    finished=true
    print("PULSAR_ORDERS_SMOKE_OK "+JSON.stringify({"ruleset":4,"legacy_fallback":true,"own_order_panel":true,"stop_hold_preserve_cargo":true,"single_attack_move":true,"hold_interrupts_route":true,"destination_hold":true,"group_stop_hold":true,"group_attack_move":true,"mixed_group_gate":true,"assist_preserves_orders":true,"auto_manual_gate":true,"view_toggle":true,"draw_projection_only":true,"last_live_tick":last_live_tick}))
    quit()
