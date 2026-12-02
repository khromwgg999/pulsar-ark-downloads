extends SceneTree
## Prepared army and actual local HTTP: only initial units are supplied by fixture.
## Layout/navigation are local; ordinary server commands/ticks decide outcomes.
const FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
var ui
var stage: String="initializing"
var finished: bool=false
var checks: int=0

func _initialize() -> void:call_deferred("run")

func check(condition: bool, message: String) -> bool:
    checks+=1
    if condition:return true
    var detail := {"stage":stage,"message":message}
    if is_instance_valid(ui):detail.merge({"tick":ui.state.get("tick",-1),"status":ui.status_label.text})
    push_error("PULSAR_HUD_HTTP_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func settle() -> void:
    for index in range(4):await process_frame

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<5000:
        await create_timer(0.01).timeout
    return check(not ui.busy and ui.connected,"HTTP request failed or remained in flight")

func touch(point: Vector2, pressed: bool, canceled: bool=false) -> void:
    var event := InputEventScreenTouch.new()
    event.index=0;event.position=point;event.pressed=pressed;event.canceled=canceled
    ui.tactical._gui_input(event)

func mini_touch(point: Vector2, pressed: bool, canceled: bool=false) -> void:
    var event := InputEventScreenTouch.new()
    event.index=0;event.position=point;event.pressed=pressed;event.canceled=canceled
    ui.minimap._gui_input(event)

func map_point(cell: Vector2i) -> Vector2:
    return ui.tactical.camera.unproject_position(Vector3(float(cell.x)+0.5,0,float(cell.y)+0.5))*ui.tactical.size/Vector2(ui.tactical.viewport3d.size)

func set_size(value: Vector2i) -> void:
    root.size=value
    ui.size=Vector2(value)
    ui.update_hud_layout()

func run() -> void:
    create_timer(35.0).timeout.connect(func():
        if not finished:check(false,"HUD HTTP watchdog expired"))
    root.size=Vector2i(390,844)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    ui.size=Vector2(390,844)
    await settle()
    # Manual polls keep the command/assertion sequence deterministic. This does
    # not claim concurrent background-poll transport or retry verification.
    ui.set_process(false)
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    ui.connect_preview()
    if not await response():return
    await settle()
    stage="portrait selection and local HUD changes"
    if not check(ui.hud_portrait and int(ui.state.get("size",0))==128,"Expected portrait HUD on actual large-world rules"):return
    var ids: Array[String]=[]
    var initial: Dictionary={}
    for entity in ui.state["entities"]:
        if entity.get("side")=="human" and entity.get("kind")=="scout":
            ids.append(str(entity["id"]))
            initial[str(entity["id"])]=entity["pos"].duplicate()
    if not check(ids.size()==3,"Expected exactly three explicitly prepared own scouts"):return
    ui.apply_box_selection(ids,false)
    if not check(ui.save_army_group(1),"Saved squad unavailable"):return
    stage="local selection during an actual in-flight background GET"
    ui.toggle_group()
    ui.poll()
    if not check(ui.busy and not ui.is_action,"Expected real in-flight state GET"):return
    var first_position: Array=initial[ids[0]]
    ui.handle_cell(Vector2i(int(first_position[0]),int(first_position[1])))
    if not check(ui.chosen==ids[0] and ui.busy,"Read-only poll swallowed local own-unit selection"):return
    ui.handle_cell(Vector2i(85,85))
    if not check(ui.busy and not ui.is_action,"In-flight GET accepted an extra mutating request"):return
    if not await response():return
    ui.recall_army_group(1)
    if not check(ui.selected_group==ids,"Local selection during GET damaged saved squad"):return
    ui.focus_map(Vector2i(80,80))
    var surface_id: int=ui.tactical.surface_layer.get_instance_id()
    var texture_id: int=ui.minimap.terrain_texture.get_instance_id()
    var focus: Vector2=ui.tactical.camera_focus
    for tab in ["base","army","overview","orders"]:
        var button: Button=ui.hud_tabs[tab]
        if not check(button.is_visible_in_tree() and not button.disabled,"HUD tab inaccessible: "+tab):return
        button.pressed.emit()
        await settle()
        if not check(ui.hud_tab==tab and not ui.busy,"Tab change sent a request or failed: "+tab):return
    ui.toggle_connection_panel()
    await settle()
    ui.toggle_connection_panel()
    await settle()
    if not check(ui.tactical.camera_focus==focus,"Opening settings reset camera"):return
    for dimensions in [Vector2i(844,390),Vector2i(1280,720),Vector2i(390,844)]:
        var pending := map_point(Vector2i(85,85))
        touch(pending,true)
        set_size(dimensions)
        await settle()
        touch(pending,false)
        if not check(not ui.busy and ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids,"Resize dispatched stale order or lost squad"):return
    var local_safe := Rect2(12,28,366,788)
    var pending := map_point(Vector2i(85,85))
    touch(pending,true)
    ui.set_safe_area_override(local_safe)
    await settle()
    touch(pending,false)
    if not check(not ui.busy and ui.selected_group==ids,"Safe area change dispatched or cleared selection"):return
    ui.set_safe_area_override(Rect2())
    await settle()
    pending=map_point(Vector2i(85,85))
    touch(pending,true)
    ui.hud_tabs["army"].pressed.emit()
    await settle()
    touch(pending,false)
    if not check(not ui.busy,"Tab switch completed an old field press"):return
    stage="safe minimap navigation has no game command"
    ui.hud_tabs["overview"].pressed.emit()
    await settle()
    ui.hud_scroll.ensure_control_visible(ui.minimap)
    await settle()
    var mini: Vector2=ui.minimap.point_for([80,80])
    focus=ui.tactical.camera_focus
    mini_touch(mini,true)
    if not check(ui.tactical.camera_focus==focus and not ui.busy,"Minimap acted on press"):return
    mini_touch(mini,false,true)
    if not check(ui.tactical.camera_focus==focus and not ui.busy,"Canceled minimap press acted"):return
    pending=map_point(Vector2i(85,85))
    touch(pending,true)
    mini_touch(mini,true)
    mini_touch(mini,false)
    touch(pending,false)
    if not check(not ui.busy and ui.selected_group==ids,"Minimap navigation sent a stale field command or lost selection"):return
    if not check(ui.tactical.surface_layer.get_instance_id()==surface_id and ui.minimap.terrain_texture.get_instance_id()==texture_id,"HUD changes rebuilt static terrain"):return
    stage="normal move from portrait command tab"
    ui.hud_tabs["orders"].pressed.emit()
    await settle()
    var move_button: Button=ui.mode_buttons["command"]
    ui.hud_scroll.ensure_control_visible(move_button)
    await settle()
    if not check(move_button.is_visible_in_tree() and not move_button.disabled,"Move action is inaccessible through command tab"):return
    move_button.pressed.emit()
    if not check(not ui.busy,"Choosing targeting mode sent an HTTP command"):return
    ui.focus_map(Vector2i(80,80))
    var target := map_point(Vector2i(85,85))
    touch(target,true)
    if not check(not ui.busy,"Touch press sent premature command"):return
    touch(target,false)
    if not check(ui.busy,"Completed touch did not submit ordinary move"):return
    ui.handle_cell(Vector2i(int(first_position[0]),int(first_position[1])))
    if not check(ui.selected_group==ids and ui.busy and ui.is_action,"In-flight POST allowed re-selection or dispatch"):return
    if not await response():return
    var accepted: Array=FEEDBACK.describe(ui.state,ids)
    if not check(accepted.size()==3,"Accepted move did not cover saved group"):return
    for order in accepted:
        if not check(order["kind"]=="move" and int(order["target"][0])>63 and int(order["target"][1])>63,"Destination was clipped or invented"):return
    stage="server rejection and trusted movement"
    ui.send_action({"action":"group","units":ids.duplicate(),"kind":"move","target":[128,2]})
    if not await response():return
    if not check(FEEDBACK.describe(ui.state,ids)==accepted,"Rejected request replaced accepted orders"):return
    var moved: bool=false
    var started := Time.get_ticks_msec()
    while not moved and Time.get_ticks_msec()-started<6000:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return
        for id_value in ids:
            if ui.entity_for(id_value).get("pos")!=initial[id_value]:moved=true
    if not check(moved and ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids,"Real movement or squad continuity missing"):return
    stage="hold using exposed HUD button"
    var hold_button: Button=ui.tactical_buttons["hold"]
    ui.hud_scroll.ensure_control_visible(hold_button)
    await settle()
    if not check(hold_button.is_visible_in_tree() and not hold_button.disabled,"Hold action inaccessible"):return
    hold_button.pressed.emit()
    if not check(ui.busy,"Hold button did not dispatch ordinary command"):return
    if not await response():return
    var held: Array=FEEDBACK.describe(ui.state,ids)
    if not check(held.size()==3,"Hold acknowledgement missing"):return
    for order in held:
        if not check(order["kind"]=="hold" and order["pos"]==order["target"],"Hold acknowledgement was not stationary"):return
    finished=true
    print("PULSAR_HUD_HTTP_OK "+JSON.stringify({"checks":checks,"prepared_units":3,"paid_army":false,
        "portrait_and_landscape_hud":true,"ordinary_move_and_hold":true,"server_rejection":true,
        "actual_scheduler_movement":true,"layout_navigation_posts":0,"saved_group_retained":true,
        "static_cache_retained":true,"inflight_get_selection_tested":true,"automatic_polling_loop_tested":false,"rendered_pixels_verified":false}))
    quit(0)
