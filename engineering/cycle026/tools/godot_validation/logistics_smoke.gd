extends SceneTree
## Uses the real HUD and DemoSession(3). Only its server scheduler advances time.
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
                "cargo":ui.cargo_label.text,"plan":ui.plan_label.text,
                "state":ui.state})
        push_error("PULSAR_LOGISTICS_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"30-second cargo smoke watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"Cargo preview must remain connected")

func own_entity(kind: String) -> Dictionary:
    for entity in ui.state.get("entities",[]):
        if entity.get("side","")=="human" and entity.get("kind","")==kind:return entity
    return {}

func observe_until(condition: Callable, message: String, timeout_ms: int=7000) -> bool:
    var started := Time.get_ticks_msec()
    while not bool(condition.call()) and Time.get_ticks_msec()-started<timeout_ms:
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return false
    return check(bool(condition.call()),message)

func build(kind: String, position: Vector2i) -> bool:
    stage="building "+kind
    if not check(not ui.build_buttons[kind].disabled,"Ready prerequisites must unlock "+kind):return false
    ui.build_buttons[kind].pressed.emit()
    ui.handle_cell(position)
    if not await response():return false
    return check(not own_entity(kind).is_empty(),"Build command must create "+kind)

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(30.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    stage="checking legacy projection fallback"
    for version in [1,2]:
        ui.state={"side":"human","entities":[],"credits":260}
        if version==2:ui.state.merge({"ruleset":2,"catalogue":{"units":[],"buildings":[]}})
        ui.refresh_logistics()
        if not check(not ui.cargo_label.visible and not ui.logistics_label.visible and not ui.plan_label.visible and not ui.return_button.visible,"Old responses must hide cargo-only controls"):return
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to cargo rules"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==3,"Cargo fixture must use ruleset 3"):return
    if not check(ui.logistics_label.visible and ui.return_button.visible,"Cargo rules must enable logistics UI"):return
    if not check(ui.return_button.disabled,"No selected loaded miner means no return command"):return
    if not await build("generator",Vector2i(1,2)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","refinery").get("available",false)),"Generator must complete"):return
    if not await build("refinery",Vector2i(2,1)):return
    if not await observe_until(func(): return bool(ui.catalogue_entry("buildings","factory").get("available",false)),"Refinery must complete"):return
    if not await build("factory",Vector2i(2,2)):return
    ui.set_mode("command")
    ui.handle_cell(Vector2i(2,2))
    if not await observe_until(func(): return bool(ui.catalogue_entry("units","harvester").get("available",false)),"Factory must become operational"):return
    stage="producing a harvester"
    var before_purchase: int=int(ui.state["credits"])
    var price: int=int(ui.catalogue_entry("units","harvester")["cost"])
    if not check(not ui.train_buttons["harvester"].disabled,"Selected factory must allow harvester production"):return
    ui.train_buttons["harvester"].pressed.emit()
    if not await response():return
    if not check(int(ui.state["credits"])==before_purchase-price,"Harvester purchase must debit the server price"):return
    if not await observe_until(func(): return not own_entity("harvester").is_empty(),"Harvester must leave its production queue"):return
    var miner := own_entity("harvester")
    ui.set_mode("command")
    ui.handle_cell(Vector2i(int(miner["pos"][0]),int(miner["pos"][1])))
    if not check(ui.chosen==str(miner["id"]),"Cell input must select the harvester"):return
    if not check(ui.cargo_label.visible and ui.cargo_label.text.contains("ГРУЗ"),"Selected miner must show cargo capacity"):return
    if not check(ui.return_button.disabled,"Empty miner cannot return cargo"):return
    var starting_credits: int=int(ui.state["credits"])
    stage="extracting without receiving credits"
    ui.harvest_button.pressed.emit()
    ui.handle_cell(Vector2i(3,3))
    if not await response():return
    if not await observe_until(func(): return int(own_entity("harvester").get("cargo",{}).get("amount",0))>0,"Mining must fill the harvester"):return
    if not check(int(ui.state["credits"])==starting_credits,"Extraction alone must not credit resources"):return
    if not check(int(ui.state["logistics"]["delivered"])==0,"Nothing has been delivered yet"):return
    if not check(not ui.return_button.disabled,"Loaded selected miner must allow manual return"):return
    stage="forcing a partial return through the actual button"
    ui.return_button.pressed.emit()
    if not check(ui.selected_mode=="return","Return button must enter refinery selection"):return
    ui.handle_cell(Vector2i(1,1))
    if not check(not ui.busy and ui.status_label.text.contains("переработку"),"Wrong target must explain the required refinery without sending a command"):return
    ui.handle_cell(Vector2i(2,1))
    if not await response():return
    var accepted_cargo: Dictionary=own_entity("harvester")["cargo"]
    var returned_amount: int=int(accepted_cargo["amount"])
    if not check(returned_amount>0 and returned_amount<int(accepted_cargo["capacity"]),"Return command must preserve a partial load"):return
    if not check(int(ui.state["credits"])==starting_credits,"Return intent must not credit cargo"):return
    stage="watching unloading and exactly one credit"
    var saw_unloading: bool=false
    var started := Time.get_ticks_msec()
    while int(ui.state["logistics"]["delivered"])==0 and Time.get_ticks_msec()-started<7000:
        var cargo: Dictionary=own_entity("harvester")["cargo"]
        if str(cargo["state"])=="unloading":
            saw_unloading=true
            if not check(ui.cargo_label.text.contains("Разгрузка"),"HUD must show unloading progress"):return
        if not check(int(ui.state["credits"])==starting_credits,"Travel and unfinished unloading cannot credit cargo"):return
        await create_timer(0.04).timeout
        ui.poll()
        if not await response():return
    if not check(saw_unloading,"Unloading state must be observed before delivery"):return
    if not check(int(ui.state["logistics"]["delivered"])==returned_amount,"Completed unloading must deliver exactly the preserved cargo"):return
    if not check(int(ui.state["credits"])==starting_credits+returned_amount,"Credits must increase only by the delivered cargo"):return
    if not check(int(own_entity("harvester")["cargo"]["amount"])==0,"Delivered cargo must leave the miner inventory"):return
    var delivery_tick: int=int(ui.state["tick"])
    stage="interrupting the resumed route without another credit"
    ui.set_mode("command")
    ui.handle_cell(Vector2i(0,1))
    if not await response():return
    var stop_tick: int=int(ui.state["tick"])
    if not await observe_until(func(): return int(ui.state["tick"])>=stop_tick+3,"Server must advance the manual route"):return
    if not check(int(ui.state["logistics"]["delivered"])==returned_amount and int(ui.state["credits"])==starting_credits+returned_amount,"Past cargo must never be credited again"):return
    stage="switching assistance and full automation"
    for mode in ["assist","auto"]:
        ui.send_action({"action":"control","mode":mode})
        if not await response():return
        if not check(ui.state["control_mode"]==mode,"Server must acknowledge control mode"):return
    if not await observe_until(func(): return ui.state.get("production_plan") is Dictionary,"Auto must expose its own saving plan"):return
    var plan: Dictionary=ui.state["production_plan"]
    if not check(ui.plan_label.visible and ui.plan_label.text.contains(ui.catalogue_name(str(plan["unit"]))),"Plan panel must display the planned unit"):return
    if not check(ui.plan_label.text.contains("не списывает кредиты"),"Plan must be distinguished from a charged queue"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not await response():return
    if not check(ui.state["control_mode"]=="manual" and ui.plan_label.text.contains("пауза"),"Taking manual control must pause the shown auto plan"):return
    stage="switching views"
    ui.toggle_view()
    if not check(ui.tactical.visible and not ui.board.visible,"3D view must remain available"):return
    ui.toggle_view()
    if not check(ui.board.visible and not ui.tactical.visible,"2D view must remain available"):return
    finished=true
    print("PULSAR_LOGISTICS_SMOKE_OK "+JSON.stringify({"ruleset":3,"legacy_fallback":true,"cargo_projection":true,"partial_return":true,"returned_amount":returned_amount,"unload_before_credit":true,"single_delivery":true,"production_plan":true,"control_modes":true,"view_toggle":true,"delivery_tick":delivery_tick}))
    quit()
