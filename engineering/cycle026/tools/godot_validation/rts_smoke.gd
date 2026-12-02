extends SceneTree
## Runs against DemoSession(ruleset=2); only the trusted server advances ticks.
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
                "mode":ui.selected_mode,"busy":ui.busy,"status":ui.status_label.text,
                "selection":ui.selection_label.text,"entities":ui.state.get("entities",[])})
        push_error("PULSAR_RTS_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"20-second smoke watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"RTS HTTP request must finish"):return false
    return check(ui.connected,"RTS preview must stay connected")

func own_entity(kind: String) -> Dictionary:
    for entity in ui.state.get("entities",[]):
        if entity.get("side","")=="human" and entity.get("kind","")==kind:return entity
    return {}

func wait_available(section: String, kind: String) -> bool:
    stage="waiting for "+kind
    var started := Time.get_ticks_msec()
    while not bool(ui.catalogue_entry(section,kind).get("available",false)) and Time.get_ticks_msec()-started<6000:
        await create_timer(0.05).timeout
        ui.poll()
        if not await response():return false
    return check(bool(ui.catalogue_entry(section,kind).get("available",false)),"Server must finish prerequisite construction")

func build(kind: String, position: Vector2i, ticks: int) -> bool:
    stage="building "+kind
    if not check(not ui.build_buttons[kind].disabled,"A ready prerequisite must unlock the build button"):return false
    ui.build_buttons[kind].pressed.emit()
    ui.handle_cell(position)
    if not await response():return false
    var entity := own_entity(kind)
    if not check(not entity.is_empty(),"Build command must create the requested structure"):return false
    if not check(int(entity["construction_remaining"])==ticks,"Accepted build must expose the full construction duration"):return false
    return check(not bool(entity["is_ready"]),"Accepted build must start unfinished")

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(20.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    # The test requests each observation explicitly; the server owns progression.
    ui.set_process(false)
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state["ruleset"])==2,"Preview must use ruleset 2"):return
    if not check(ui.build_buttons["refinery"].disabled,"Refinery must initially be locked"):return
    if not check(ui.build_buttons["refinery"].tooltip_text.contains("Генератор"),"Refinery must explain its generator prerequisite"):return
    if not check(ui.train_buttons["scout"].disabled,"Training requires a factory"):return
    if not check(ui.build_buttons["generator"].text.contains(str(ui.catalogue_entry("buildings","generator")["cost"])),"Build button must show the server price"):return
    if not await build("generator",Vector2i(1,2),2):return
    stage="selecting generator through cell input"
    ui.set_mode("command")
    ui.handle_cell(Vector2i(1,2))
    if not check(ui.chosen==str(own_entity("generator")["id"]),"Cell click must select an entity with JSON coordinates"):return
    if not check(ui.selection_label.text.contains("Строительство:"),"Selected building must show construction remaining"):return
    if not check(ui.build_buttons["refinery"].disabled,"Unfinished generator must not unlock refinery"):return
    if not await wait_available("buildings","refinery"):return
    if not await build("refinery",Vector2i(2,1),3):return
    if not await wait_available("buildings","factory"):return
    if not await build("factory",Vector2i(2,2),4):return
    stage="selecting unfinished factory"
    ui.set_mode("command")
    ui.handle_cell(Vector2i(2,2))
    var factory: String=str(own_entity("factory")["id"])
    if not check(ui.chosen==factory,"Factory cell click must select the factory"):return
    if not check(ui.train_buttons["scout"].disabled,"Unfinished selected factory cannot train"):return
    if not check(ui.queue_label.visible,"Own selected factory must expose its queue"):return
    if not await wait_available("units","scout"):return
    stage="queueing scout"
    if not check(not ui.train_buttons["scout"].disabled,"Ready selected factory must allow affordable training"):return
    ui.train_buttons["scout"].pressed.emit()
    if not await response():return
    if not check(ui.state["queues"][factory].size()==1,"Training must create a queue entry"):return
    if not check(ui.state["queues"][factory][0][0]=="scout","Queue must contain the purchased unit"):return
    if not check(int(ui.state["credits"])==45,"Server must debit the scout price exactly once"):return
    if not check(ui.queue_label.text.contains(ui.catalogue_name("scout")),"Queue display must use the server unit name"):return
    if not check(ui.train_buttons["warden"].disabled,"Unaffordable unit must be locked"):return
    stage="waiting for produced scout"
    var started := Time.get_ticks_msec()
    while own_entity("scout").is_empty() and Time.get_ticks_msec()-started<6000:
        await create_timer(0.05).timeout
        ui.poll()
        if not await response():return
    var scout := own_entity("scout")
    if not check(not scout.is_empty(),"Paid queue must produce a unit"):return
    stage="selecting produced scout"
    ui.handle_cell(Vector2i(int(scout["pos"][0]),int(scout["pos"][1])))
    if not check(ui.chosen==str(scout["id"]),"Unit cell click must select the produced scout"):return
    if not check(ui.selection_label.text.contains("Роль:"),"Selected unit must display its role"):return
    if not check(ui.selection_label.text.contains("Броня:"),"Selected unit must display its armor"):return
    if not check(not ui.queue_label.visible,"Factory queue must hide when a unit is selected"):return
    for mode in ["assist","auto","manual"]:
        stage="switching control to "+mode
        ui.send_action({"action":"control","mode":mode})
        if not await response():return
        if not check(ui.state["control_mode"]==mode,"Control mode must be acknowledged by the server"):return
    stage="switching 2D and 3D"
    ui.toggle_view()
    if not check(ui.tactical.visible and not ui.board.visible,"3D view must become active"):return
    ui.toggle_view()
    if not check(ui.board.visible and not ui.tactical.visible,"2D view must become active"):return
    finished=true
    print("PULSAR_RTS_SMOKE_OK "+JSON.stringify({"ruleset":2,"catalogue_controls":true,"construction_gates":true,"production_queue":true,"role_armor":true,"cell_selection":true,"control_modes":true,"view_toggle":true}))
    quit()
