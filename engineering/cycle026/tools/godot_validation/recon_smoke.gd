extends SceneTree
## Prepared placement fixture -> real HUD -> HTTP -> ruleset 8 simulation.
## The harness supplies two scouts, a harvester and a passive enemy sentry.
## No contact or response is injected into the client: vision loss, memory,
## movement and reacquisition are produced by server ticks and normal commands.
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
                "status":ui.status_label.text,"state":ui.state})
        push_error("PULSAR_RECON_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"40-second recon watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"The preview must remain connected")

func own_ids(kind: String) -> Array[String]:
    var result: Array[String]=[]
    for value in ui.state.get("entities",[]):
        if value.get("side","")=="human" and value.get("kind","")==kind:
            result.append(str(value["id"]))
    return result

func cell(uid: String) -> Vector2i:
    var point: Array=ui.entity_for(uid).get("pos",[-100,-100])
    return Vector2i(int(point[0]),int(point[1]))

func order_kind(uid: String) -> String:
    var value: Variant=ui.entity_for(uid).get("order")
    return str(value.get("kind","")) if value is Dictionary else ""

func observe_until(condition: Callable, message: String, timeout_ms: int=10000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func observe_ticks(count: int) -> bool:
    var from_tick: int=int(ui.state["tick"])
    return await observe_until(func(): return int(ui.state["tick"])>=from_tick+count,"Only the trusted scheduler advances time")

func choose(uid: String) -> bool:
    if ui.group_mode:ui.toggle_group()
    ui.set_mode("command")
    ui.handle_cell(cell(uid))
    return check(ui.chosen==uid,"Cell input must select the own unit")

func select_group(ids: Array[String]) -> bool:
    if not ui.group_mode:ui.toggle_group()
    else:ui.clear_selection()
    for uid in ids:ui.handle_cell(cell(uid))
    return check(ui.selected_group.size()==ids.size(),"All prepared scouts must be selected")

func click_board(point: Vector2i) -> void:
    var event := InputEventMouseButton.new()
    event.button_index=MOUSE_BUTTON_LEFT
    event.pressed=true
    event.position=ui.cell_center([point.x,point.y])
    ui.board_input(event)
    event.pressed=false
    ui.board_input(event)

func run() -> void:
    # A custom headless SceneTree starts with a 64x64 root, independently of
    # project window settings. Real pointer coordinates need an explicit viewport.
    root.size=Vector2i(1100,900)
    create_timer(40.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    if not check(not ui.tactical_buttons["investigate"].visible,"Disconnected legacy state must not offer recon"):return
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to the prepared observation scenario"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==8,"Recon scenario requires explicit ruleset 8"):return
    if not check(ui.tactical_buttons["investigate"].visible and ui.tactical_buttons["investigate"].disabled,"No selection must disable the new supported command"):return
    var scouts := own_ids("scout")
    var miners := own_ids("harvester")
    if not check(scouts.size()==2 and miners.size()==1,"Prepared unit placement must be explicit"):return
    var enemy: String=""
    for value in ui.state.get("entities",[]):
        if value.get("side","")=="android" and value.get("kind","")=="scout":enemy=str(value["id"])
    if not check(not enemy.is_empty() and ui.stale_contacts().is_empty(),"The sentry starts visible with no ghost duplicate"):return
    if not choose(miners[0]):return
    if not check(ui.tactical_buttons["investigate"].disabled,"Unarmed harvesters cannot investigate"):return
    stage="withdrawing through real group movement"
    if not select_group(scouts):return
    ui.handle_cell(Vector2i(3,7))
    if not await response():return
    if not await observe_until(func(): return cell(scouts[0]).x<=4 and cell(scouts[1]).x<=4 and not ui.contact_for(enemy).is_empty(),"Withdrawal must create a last-observed contact"):return
    var contact: Dictionary=ui.contact_for(enemy)
    var position: Array=contact["pos"]
    var point := Vector2i(int(position[0]),int(position[1]))
    if not check(point==Vector2i(14,6),"Memory must keep the originally observed sentry location"):return
    if not check(ui.entity_for(enemy).is_empty(),"A remembered enemy must not remain in live entities"):return
    for secret in ["hp","max_hp","order","cargo","ready_tick","repair_ready"]:
        if not check(not contact.has(secret),"Remembered contacts must not carry live field "+secret):return
    var seen_tick: int=int(contact["last_seen_tick"])
    var initial_age: int=int(contact["age_ticks"])
    if not check(int(contact["age_ticks"])==int(ui.state["tick"])-seen_tick,"The displayed age must match the server observation tick"):return
    ui.clear_selection()
    stage="2D memory annotation and inspection"
    click_board(point)
    if not check(ui.inspected_contact==enemy and ui.contact_label.visible and ui.contact_label.text.contains(ui.contact_age_text(contact)),"Map click must inspect memory without selecting or attacking an entity"):return
    var rectangle: Rect2=ui.entity_rect(contact)
    var expected := Rect2(ui.offset()+Vector2(point)*ui.cell_size(),Vector2.ONE*ui.cell_size())
    if not check(rectangle.is_equal_approx(expected),"2D annotation must use the observed cell and footprint"):return
    stage="3D memory annotation"
    ui.toggle_view()
    if not check(ui.tactical.contact_nodes.has(enemy) and not ui.tactical.nodes.has(enemy),"3D must keep memory separate from live models"):return
    var marker: Node3D=ui.tactical.contact_nodes[enemy]
    if not check(marker.position.is_equal_approx(Vector3(14.5,0,6.5)),"3D contact must share the exact last observed cell"):return
    var age_label: Label3D=marker.get_node("ContactAge")
    if not check(age_label.text.contains(ui.contact_age_text(contact)),"3D marker must display the authoritative age"):return
    ui.toggle_view()
    stage="single-unit investigate button through HTTP"
    if not choose(scouts[0]):return
    if not check(not ui.tactical_buttons["investigate"].disabled,"An owned armed scout may investigate"):return
    ui.tactical_buttons["investigate"].pressed.emit()
    if not check(ui.selected_mode=="investigate","The button must enter area targeting"):return
    click_board(point)
    if not await response():return
    if not check(order_kind(scouts[0])=="investigate" and ui.entity_for(scouts[0])["order"]["target"]==position,"The real command must retain coordinates, not hidden entity ID"):return
    if not check(ui.order_label.text.contains("Проверка района"),"The own order description must expose the reconnaissance intention"):return
    ui.tactical_buttons["stop"].pressed.emit()
    if not await response():return
    if not check(order_kind(scouts[0])=="stop","Stop must cancel an explicit investigate order"):return
    stage="manual control gating"
    ui.send_action({"action":"control","mode":"auto"})
    if not await response():return
    if not check(ui.tactical_buttons["investigate"].disabled,"Full auto must gate manual investigation"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not await response():return
    if not check(not ui.tactical_buttons["investigate"].disabled,"Manual takeover must restore the command"):return
    stage="3D stale marker issues a group area investigation"
    if not select_group(scouts):return
    ui.toggle_view()
    ui.tactical.cell_clicked.emit(point)
    if not await response():return
    for uid in scouts:
        if not check(order_kind(uid)=="investigate","Stale marker click must submit group investigation, never hidden attack"):return
    ui.send_action({"action":"control","mode":"assist"})
    if not await response():return
    if not await observe_ticks(2):return
    for uid in scouts:
        if not check(order_kind(uid)=="investigate","Assist must preserve the explicit investigation"):return
    contact=ui.contact_for(enemy)
    if not check(not contact.is_empty() and contact["pos"]==position and int(contact["last_seen_tick"])==seen_tick,"Unseen movement must not refresh a remembered position or observation time"):return
    if not check(int(contact["age_ticks"])==int(ui.state["tick"])-seen_tick and int(contact["age_ticks"])>initial_age,"Contact age must continue to advance"):return
    stage="reacquiring the actual sentry"
    if not await observe_until(func(): return not ui.entity_for(enemy).is_empty(),"Investigating scouts must actually reobserve the sentry"):return
    if not check(ui.contact_for(enemy).is_empty() and not ui.tactical.contact_nodes.has(enemy),"Reobservation must remove the stale 2D/3D annotation"):return
    if not check(ui.tactical.nodes.has(enemy),"The visible sentry must return as a live 3D entity"):return
    finished=true
    print("PULSAR_RECON_SMOKE_OK "+JSON.stringify({"ruleset":8,"prepared_fixture":{"own_scouts":2,"own_harvesters":1,"passive_enemy_scouts":1,"placement_prepared":true,"android_ai_disabled_for_fixture":true},"live_http_flow":{"observe_withdraw_remember":true,"coordinate_investigate_button":true,"stop_cancels_investigate":true,"stale_marker_group_investigate":true,"assist_preserves_explicit_order":true,"auto_manual_gate":true,"actual_reacquisition":true,"last_seen_tick":seen_tick,"last_live_tick":int(ui.state["tick"])},"presentation":{"separate_live_and_memory":true,"exact_2d_footprint":true,"exact_3d_position":true,"authoritative_age":true,"ghost_removed_on_reacquisition":true},"fabricated_contact_or_client_response":false,"rendered_pixels_verified":false}))
    quit()
