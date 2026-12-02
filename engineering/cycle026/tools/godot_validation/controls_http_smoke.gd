extends SceneTree
## Prepared army -> actual GUI selection/gesture -> ordinary HTTP group commands.
## The Python fixture only places initial units; ticks and accept/reject are real.
const FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
var ui: Control
var stage: String="initializing"
var finished: bool=false
var checks: int=0

func _initialize() -> void:
    call_deferred("run")

func check(condition: bool, message: String) -> bool:
    checks+=1
    if condition:return true
    var detail := {"stage":stage,"message":message}
    if is_instance_valid(ui):detail.merge({"tick":ui.state.get("tick",-1),"status":ui.status_label.text})
    push_error("PULSAR_CONTROLS_HTTP_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<5000:
        await create_timer(0.01).timeout
    return check(not ui.busy and ui.connected,"HTTP request failed or remained in flight")

func touch(point: Vector2, pressed: bool, canceled: bool=false) -> void:
    var event := InputEventScreenTouch.new()
    event.index=0
    event.position=point
    event.pressed=pressed
    event.canceled=canceled
    ui.tactical._gui_input(event)

func run() -> void:
    root.size=Vector2i(1440,900)
    create_timer(30.0).timeout.connect(func():
        if not finished:check(false,"Controls HTTP watchdog expired"))
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    ui.size=Vector2(1440,900)
    await process_frame
    ui.set_process(false)
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    ui.connect_preview()
    if not await response():return
    stage="selection and camera retain prepared army"
    if not check(int(ui.state.get("size",0))==128 and int(ui.state.get("ruleset",0))==10,"Prepared scenario must use real large-world rules"):return
    var ids: Array[String]=[]
    var initial: Dictionary={}
    for entity in ui.state["entities"]:
        if entity.get("side")=="human" and entity.get("kind")=="scout":
            ids.append(str(entity["id"]))
            initial[str(entity["id"])]=entity["pos"].duplicate()
    if not check(ids.size()==3,"Expected exactly three prepared own scouts"):return
    ui.apply_box_selection(ids,false)
    if not check(ui.save_army_group(1),"Group could not be saved"):return
    ui.clear_selection()
    ui.recall_army_group(1)
    ui.focus_map(Vector2i(80,80))
    ui.tactical.zoom_by(0.85)
    ui.tactical.pan_pixels(Vector2(25,12))
    ui.toggle_view()
    ui.toggle_view()
    if not check(ui.selected_group==ids and ui.group_mode and not ui.busy,"Camera or view changes lost the group or sent a request"):return
    var layer: int=ui.tactical.surface_layer.get_instance_id()
    var texture: int=ui.minimap.terrain_texture.get_instance_id()
    var point: Vector2=ui.tactical.camera.unproject_position(Vector3(85.5,0,85.5))*ui.tactical.size/Vector2(ui.tactical.viewport3d.size)
    touch(point,true)
    touch(point,false,true)
    if not check(not ui.busy,"Canceled touch sent an HTTP command"):return
    stage="completed far-coordinate group command"
    touch(point,true)
    if not check(not ui.busy,"Touch-down sent a premature command"):return
    touch(point,false)
    if not check(ui.busy,"Completed touch did not submit a group command"):return
    if not await response():return
    var accepted: Array=FEEDBACK.describe(ui.state,ids)
    if not check(accepted.size()==3,"Accepted destinations were not exposed for all group members"):return
    for item in accepted:
        if not check(item["kind"]=="move" and int(item["target"][0])>63 and int(item["target"][1])>63,"Group destination was clipped to old coordinate limit"):return
    if not check(ui.tactical.order_visuals.routes==accepted,"3D destinations did not match accepted public orders"):return
    if not check(ui.minimap.selected_ids==ids,"Minimap did not retain selected group"):return
    stage="invalid request remains rejected"
    var prior: Array=accepted.duplicate(true)
    ui.send_action({"action":"group","units":ids.duplicate(),"kind":"move","target":[128,2]})
    if not await response():return
    if not check(ui.status_label.text!="Command accepted." and FEEDBACK.describe(ui.state,ids)==prior,"Rejected request replaced accepted destinations or displayed success"):return
    stage="trusted scheduler moves the army"
    var moved: bool=false
    var saw_motion: bool=false
    var started := Time.get_ticks_msec()
    while not moved and Time.get_ticks_msec()-started<6000:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return
        for id_value in ids:
            if ui.entity_for(id_value).get("pos")!=initial[id_value]:moved=true
        if ui.tactical.motion.active_count()>0:saw_motion=true
    if not check(moved and saw_motion,"No received adjacent motion was presented after real scheduler tick"):return
    if not check(ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids,"Polling discarded selected/saved group"):return
    for id_value in ids:
        var pos: Array=ui.entity_for(id_value)["pos"]
        var destination := Vector3(float(pos[0])+0.5,0,float(pos[1])+0.5)
        if not check(ui.tactical.nodes[id_value].get_meta("authoritative_position")==destination,"Presentation changed authoritative destination"):return
    if not check(ui.tactical.surface_layer.get_instance_id()==layer and ui.minimap.terrain_texture.get_instance_id()==texture,"Selection/motion rebuilt static terrain"):return
    stage="accepted hold and bounded directions"
    ui.tactical_pressed("hold")
    if not await response():return
    var held: Array=FEEDBACK.describe(ui.state,ids)
    if not check(held.size()==3,"Hold orders missing from accepted feedback"):return
    for order in held:
        if not check(order["kind"]=="hold" and order["pos"]==order["target"],"Hold destination must be stationary"):return
    var public_ids: Array=[]
    for entity in ui.state["entities"]:public_ids.append(str(entity["id"]))
    for id_value in ui.tactical.nodes:
        if not check(id_value in public_ids,"Renderer invented a hidden entity"):return
    finished=true
    print("PULSAR_CONTROLS_HTTP_OK "+JSON.stringify({"checks":checks,"prepared_units":3,
        "paid_army":false,"far_coordinate_group_command":true,"accepted_feedback":true,
        "real_server_rejection":true,"actual_scheduler_movement":true,"received_motion_presented":saw_motion,
        "saved_group_retained":true,"static_cache_retained":true,"canceled_touch_post":false,
        "rendered_pixels_verified":false}))
    quit(0)
