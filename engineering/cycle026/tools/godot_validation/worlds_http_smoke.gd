extends SceneTree
## Ordinary paid v10 base production through the real HUD and loopback API.
var ui: Control
var stage: String="initializing"
var finished: bool=false

func _initialize() -> void:
    call_deferred("run")

func check(condition: bool, message: String) -> bool:
    if condition:return true
    var detail := {"stage":stage,"message":message}
    if is_instance_valid(ui):detail.merge({"tick":ui.state.get("tick",-1),"status":ui.status_label.text})
    push_error("PULSAR_WORLDS_HTTP_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<6000:await create_timer(0.01).timeout
    return check(not ui.busy and ui.connected,"World HTTP request failed")

func observe_until(condition: Callable, message: String, timeout_ms: int=14000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.08).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func own(kind: String) -> Dictionary:
    for entity in ui.state.get("entities",[]):
        if entity.get("side")=="human" and entity.get("kind")==kind:return entity
    return {}

func build(kind: String, point: Vector2i) -> bool:
    stage="paid "+kind
    if not check(not ui.build_buttons[kind].disabled,"Prerequisite did not unlock "+kind):return false
    var before: int=int(ui.state["credits"])
    var price: int=int(ui.catalogue_entry("buildings",kind)["cost"])
    ui.build_buttons[kind].pressed.emit()
    ui.handle_cell(point)
    if not await response():return false
    if not check(not own(kind).is_empty() and int(ui.state["credits"])==before-price,"Construction did not use faction price"):return false
    return await observe_until(func(): return bool(own(kind).get("is_ready",false)),"Construction did not finish")

func run() -> void:
    root.size=Vector2i(1440,900)
    create_timer(55.0).timeout.connect(func():
        if not finished:check(false,"World HTTP watchdog expired"))
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    ui.size=Vector2(1440,900)
    await process_frame
    ui.set_process(false)
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connect large faction map"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==10 and int(ui.state.get("size",0))==128,"Expected real 128-cell world"):return
    if not check(ui.state["faction"]["id"]=="frontier" and ui.faction_label.text=="Союз Пограничья","Faction HUD is incorrect"):return
    if not check(ui.tactical.visible and ui.minimap.visible and ui.camera_controls.visible,"Large world controls were not enabled"):return
    if not check(ui.minimap.terrain_texture!=null and ui.chain_label.text.contains("Посадочный узел"),"Map texture or dependency chain missing"):return
    var digest: String=str(ui.state["surface"]["digest"])
    var layer: int=ui.tactical.surface_layer.get_instance_id()
    var texture: int=ui.minimap.terrain_texture.get_instance_id()
    if not await build("generator",Vector2i(0,1)):return
    if not await build("refinery",Vector2i(0,3)):return
    if not await build("factory",Vector2i(3,0)):return
    if not check(int(ui.state["credits"])==98,"Faction base should cost 162 credits"):return
    var factory: Dictionary=own("factory")
    ui.set_mode("command")
    ui.handle_cell(Vector2i(5,1))
    if not check(ui.chosen==factory["id"] and not ui.train_buttons["rover"].disabled,"Faction factory selection failed"):return
    stage="paid faction rover"
    ui.train_buttons["rover"].pressed.emit()
    if not await response():return
    if not check(int(ui.state["credits"])==50,"Frontier rover must cost 48 credits"):return
    if not await observe_until(func(): return not own("rover").is_empty(),"Paid rover did not spawn"):return
    var rover: Dictionary=own("rover")
    if not check(int(rover["max_hp"])==105 and rover["faction"]=="frontier","Rover stats/model identity differ"):return
    if not check(ui.tactical.nodes[str(rover["id"])].has_node("FactionModel"),"Actual faction rover GLB missing"):return
    if not check(ui.tactical.surface_layer.get_instance_id()==layer and ui.minimap.terrain_texture.get_instance_id()==texture,"Tick updates rebuilt static surface"):return
    stage="minimap and camera input"
    ui.set_hud_tab("overview")
    await process_frame
    ui.hud_scroll.ensure_control_visible(ui.minimap)
    await process_frame
    var rect: Rect2=ui.minimap.map_rect()
    var focus_before: Vector2=ui.tactical.camera_focus
    var event := InputEventMouseButton.new()
    event.button_index=MOUSE_BUTTON_LEFT
    event.pressed=true
    event.position=rect.position+rect.size*0.75
    ui.minimap._gui_input(event)
    if not check(ui.tactical.camera_focus==focus_before,"Minimap must wait for a completed click"):return
    event.pressed=false
    ui.minimap._gui_input(event)
    if not check(ui.tactical.camera_focus.distance_to(Vector2(96.5,96.5))<1.5,"Minimap did not focus requested district"):return
    var before: float=ui.tactical.camera_span
    ui.tactical.zoom_by(0.8)
    if not check(ui.tactical.camera_span<before and ui.tactical.camera_bounds().has_area(),"Camera zoom/bounds failed"):return
    ui.tactical.reset_view()
    if not check(ui.tactical.camera_span<=34.0,"Base reset framed entire large map"):return
    if not check(str(ui.state["surface"]["digest"])==digest,"Ordinary production changed static world"):return
    var ids: Array=[]
    for entity in ui.state["entities"]:ids.append(str(entity["id"]))
    for id in ui.tactical.nodes:
        if not check(id in ids,"Renderer revealed an entity absent from public snapshot"):return
    finished=true
    print("PULSAR_WORLDS_HTTP_OK "+JSON.stringify({"size":128,"profile":ui.state["surface"]["profile_id"],"faction":"frontier","paid_buildings":3,"paid_rover":true,"final_credits":ui.state["credits"],"surface_digest":digest,"static_cache_retained":true,"minimap_input":true,"local_camera":true,"current_tick":ui.state["tick"],"rendered_pixels_verified":false}))
    quit(0)
