extends SceneTree
## Prepared nonterminal economy -> trusted Frontier tick -> real HTTP result.
## The Python harness reopens the same SQLite database after settlement.
## No terminal response or result is injected into the HUD.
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
            detail.merge({"tick":ui.state.get("tick",-1),"mode":ui.selected_mode,
                "status":ui.status_label.text,"result":ui.result_label.text,
                "state":ui.state})
        push_error("PULSAR_ENDGAME_SMOKE_FAILED "+JSON.stringify(detail))
    quit(1)
    return false

func watchdog() -> void:
    if not finished:check(false,"20-second endgame watchdog expired")

func response() -> bool:
    var started := Time.get_ticks_msec()
    while ui.busy and Time.get_ticks_msec()-started<4500:
        await create_timer(0.01).timeout
    if not check(not ui.busy,"HTTP request must finish"):return false
    return check(ui.connected,"The preview must remain connected")

func run() -> void:
    # Custom headless SceneTrees otherwise begin with a 64x64 root window.
    root.size=Vector2i(1100,900)
    create_timer(20.0).timeout.connect(watchdog)
    ui=load("res://addons/pulsarark_visuals/operation_preview.tscn").instantiate()
    root.add_child(ui)
    await process_frame
    ui.set_process(false)
    if not check(not ui.result_label.visible,"Disconnected HUD must not invent a result"):return
    ui.token_field.text=OS.get_environment("PULSAR_VALIDATION_TOKEN")
    ui.port_field.value=float(OS.get_environment("PULSAR_VALIDATION_PORT"))
    stage="connecting to the nonterminal prepared economy"
    ui.connect_preview()
    if not await response():return
    if not check(int(ui.state.get("ruleset",0))==9,"Endgame scenario requires explicit ruleset 9"):return
    if not check(ui.state.get("state")=="active" and ui.state.get("result")==null and not ui.operation_finished(),"Initial HTTP response must still be active"):return
    if not check(not ui.result_label.visible and not ui.control_buttons["assist"].disabled,"Active operation must allow control before its scheduler tick"):return
    ui.control_buttons["assist"].pressed.emit()
    if not await response():return
    if not check(ui.state.get("control_mode")=="assist","An ordinary active control request must reach the server"):return
    stage="awaiting the authoritative economic stalemate"
    var started := Time.get_ticks_msec()
    while not ui.operation_finished() and Time.get_ticks_msec()-started<7000:
        await create_timer(0.05).timeout
        ui.poll()
        if not await response():return
    if not check(ui.operation_finished() and ui.state.get("state")=="draw","The trusted scheduler must resolve a real draw"):return
    var report: Dictionary=ui.state.get("result",{})
    if not check(report.get("winner")=="draw" and report.get("reason")=="economic_stalemate","Result must carry the server's actual terminal reason"):return
    if not check(report.size()==6 and report.get("owner_before")==report.get("owner_after"),"Draw result must freeze unchanged ownership without economic internals"):return
    if not check(int(report.get("tick",0))==1 and int(ui.state.get("tick",0))==1,"The prepared stalemate must end on its first real tick"):return
    if not check(ui.result_label.visible and ui.result_label.text.contains("НИЧЬЯ") and ui.result_label.text.contains("недостаточно для их производства"),"Persistent result panel must explain the conservative economic draw"):return
    if not check(ui.result_label.text.contains(str(report["owner_after"])) and ui.result_label.text.contains("Владение планетой сохранено"),"The result panel must describe frozen settlement ownership"):return
    var stable_text: String=ui.result_label.text
    var final_revision: int=int(ui.state["revision"])
    stage="terminal command gates and retained inspection"
    for button in ui.mutating_buttons:
        if not check(button.disabled,"Every mutating button must be disabled after completion: "+button.text):return
        # Even a direct signal cannot bypass the client command guard.
        button.pressed.emit()
        if not check(not ui.busy,"A finished action must not start an HTTP request"):return
    ui.send_action({"action":"control","mode":"manual"})
    if not check(not ui.busy,"Direct send_action must also block terminal mutations"):return
    var hq: String=""
    for entity in ui.state.get("entities",[]):
        if entity.get("side")=="human" and entity.get("kind")=="hq":hq=str(entity["id"])
    if not check(not hq.is_empty(),"A stalemate preserves the living headquarters"):return
    var point: Array=ui.entity_for(hq)["pos"]
    ui.clear_selection()
    ui.handle_cell(Vector2i(int(point[0]),int(point[1])))
    if not check(ui.chosen==hq and not ui.busy,"Completed battlefield must remain inspectable"):return
    ui.handle_cell(Vector2i(int(point[0])+3,int(point[1])+3))
    if not check(not ui.busy,"Map clicks cannot issue terminal move commands"):return
    ui.toggle_group()
    ui.clear_selection()
    ui.toggle_view()
    if not check(ui.tactical.visible,"The final battlefield must remain available in 3D"):return
    ui.toggle_view()
    if not check(ui.board.visible,"The final battlefield must remain available in 2D"):return
    if not check(ui.result_label.visible and ui.result_label.text==stable_text,"Selection and view controls cannot erase the result panel"):return
    stage="repeated HTTP reads after real SQLite reopen"
    for index in range(4):
        await create_timer(0.3).timeout
        ui.poll()
        if not await response():return
        if not check(ui.state.get("result")==report and int(ui.state["revision"])==final_revision and int(ui.state["tick"])==1,"Final report, revision and tick must remain immutable across later reads"):return
        if not check(ui.result_label.text==stable_text,"Polling must preserve the same final explanation"):return
    finished=true
    print("PULSAR_ENDGAME_SMOKE_OK "+JSON.stringify({"ruleset":9,
        "live_http_flow":{"initial_active_response":true,"accepted_active_control":true,
            "trusted_economic_draw":true,"terminal_reason":"economic_stalemate",
            "final_tick":int(report["tick"]),"stable_repeated_result":true},
        "presentation":{"persistent_result_panel":true,"frozen_owner_display":true,
            "all_mutating_controls_disabled":true,"direct_action_gate":true,
            "selection_and_2d_3d_retained":true},
        "fabricated_terminal_response":false,"rendered_pixels_verified":false}))
    quit(0)
