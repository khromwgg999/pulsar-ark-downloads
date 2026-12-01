extends Control
## Desktop loopback preview. Only the Python lab owns simulation and rewards.
const BACK := Color(0.026,0.043,0.072)
const EDGE := Color(0.16,0.36,0.44)
const CYAN := Color(0.38,0.91,1.0)
const AMBER := Color(1.0,0.64,0.28)
const HOSTILE := Color(1.0,0.39,0.31)
var state: Dictionary = {}
var pending: Dictionary = {}
var busy := false
var http: HTTPRequest
var token: LineEdit
var port: SpinBox
var status: Label
var summary: Label
var telemetry: Label
var health: ProgressBar
var enemy_health: ProgressBar
var shields: ProgressBar
var heat: ProgressBar
var action_buttons: Array[Button] = []
var repair_button: Button
var retry_button: Button
var connect_button: Button
var battle_board: Control
var auto_running := false
var auto_timer: Timer
var auto_button: Button
var auto_step_button: Button
var auto_batch_button: Button
var policy: OptionButton
var auto_trace: Label
const AUTO_POLICIES := ["balanced", "aggressive", "cautious"]

func _ready() -> void:
    theme = Theme.new()
    theme.default_font_size = 16
    var panel := Panel.new()
    add_child(panel)
    panel.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    var style := StyleBoxFlat.new()
    style.bg_color = BACK
    panel.add_theme_stylebox_override("panel",style)
    var margins := MarginContainer.new()
    add_child(margins)
    margins.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    for key in ["margin_left","margin_right","margin_top","margin_bottom"]:
        margins.add_theme_constant_override(key,20)
    var root := VBoxContainer.new()
    margins.add_child(root)
    root.add_theme_constant_override("separation",10)
    var title := Label.new()
    title.text = "PULSARARK // ORBITAL COMMAND"
    title.modulate = CYAN
    title.add_theme_font_size_override("font_size",24)
    root.add_child(title)
    var connection := HBoxContainer.new()
    root.add_child(connection)
    token = LineEdit.new()
    token.placeholder_text = "Local preview token"
    token.secret = true
    token.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    connection.add_child(token)
    port = SpinBox.new()
    port.min_value = 1024
    port.max_value = 65535
    port.value = 8766
    connection.add_child(port)
    connect_button = make_button(connection,"Connect / refresh",refresh)
    status = Label.new()
    status.text = "Run python -m tools.space_combat_demo first."
    status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    root.add_child(status)
    summary = Label.new()
    summary.text = "NO TELEMETRY"
    root.add_child(summary)
    battle_board = Control.new()
    battle_board.custom_minimum_size = Vector2(280,160)
    battle_board.size_flags_vertical = Control.SIZE_EXPAND_FILL
    root.add_child(battle_board)
    battle_board.draw.connect(draw_battle)
    battle_board.resized.connect(battle_board.queue_redraw)
    var metrics := GridContainer.new()
    metrics.columns = 2
    root.add_child(metrics)
    health = make_meter(metrics,"HULL",CYAN)
    enemy_health = make_meter(metrics,"HOSTILE",HOSTILE)
    shields = make_meter(metrics,"SHIELD",Color(0.44,0.61,1.0))
    heat = make_meter(metrics,"HEAT",AMBER)
    telemetry = Label.new()
    telemetry.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    root.add_child(telemetry)
    var commands := HBoxContainer.new()
    root.add_child(commands)
    action_buttons.append(make_button(commands,"Attack",func(): command("attack")))
    action_buttons.append(make_button(commands,"Guard",func(): command("guard")))
    action_buttons.append(make_button(commands,"Vent",func(): command("vent")))
    action_buttons.append(make_button(commands,"Withdraw",func(): command("withdraw")))
    repair_button = make_button(commands,"Shipyard repair",repair)
    var automation := HBoxContainer.new()
    root.add_child(automation)
    policy = OptionButton.new()
    policy.custom_minimum_size.y = 42
    for name in ["Balanced", "Aggressive", "Cautious"]:
        policy.add_item(name)
    automation.add_child(policy)
    auto_step_button = make_button(automation,"Auto step",func(): automatic(1))
    auto_batch_button = make_button(automation,"Auto x8",func(): automatic(8))
    auto_button = make_button(automation,"Start auto",toggle_auto)
    auto_trace = Label.new()
    auto_trace.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    root.add_child(auto_trace)
    auto_timer = Timer.new()
    auto_timer.one_shot = true
    auto_timer.wait_time = 0.6
    add_child(auto_timer)
    auto_timer.timeout.connect(auto_timeout)
    retry_button = make_button(root,"Retry last command",retry_pending)
    http = HTTPRequest.new()
    http.timeout = 3.0
    http.max_redirects = 0
    http.body_size_limit = 65536
    add_child(http)
    http.request_completed.connect(receive)
    update_controls()

func make_button(parent: Control, caption: String, callback: Callable) -> Button:
    var button := Button.new()
    button.text = caption
    button.custom_minimum_size.y = 42
    button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    var normal := StyleBoxFlat.new()
    normal.bg_color = Color(0.07,0.13,0.20)
    normal.set_border_width_all(1)
    normal.border_color = EDGE
    normal.set_corner_radius_all(4)
    normal.content_margin_left = 10
    normal.content_margin_right = 10
    var hover := normal.duplicate() as StyleBoxFlat
    hover.border_color = CYAN
    hover.bg_color = Color(0.11,0.22,0.29)
    button.add_theme_stylebox_override("normal",normal)
    button.add_theme_stylebox_override("hover",hover)
    button.pressed.connect(callback)
    parent.add_child(button)
    return button

func make_meter(parent: Control, caption: String, color: Color) -> ProgressBar:
    var stack := VBoxContainer.new()
    stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    parent.add_child(stack)
    var label := Label.new()
    label.text = caption
    label.modulate = color
    stack.add_child(label)
    var bar := ProgressBar.new()
    bar.custom_minimum_size.y = 20
    bar.show_percentage = false
    var fill := StyleBoxFlat.new()
    fill.bg_color = color
    bar.add_theme_stylebox_override("fill",fill)
    stack.add_child(bar)
    return bar

func draw_battle() -> void:
    var w := battle_board.size.x
    var h := battle_board.size.y
    battle_board.draw_rect(Rect2(Vector2.ZERO,battle_board.size),Color(0.012,0.022,0.043))
    for i in range(90):
        var star := Vector2(fposmod(float(i*173+11),maxf(w,1.0)),fposmod(float(i*91+19),maxf(h,1.0)))
        battle_board.draw_circle(star,1.0 if i%7 != 0 else 1.8,Color(0.52,0.65,0.82,0.38))
    for pair in [[Vector2(w*0.25,h*0.5),CYAN,1.0],[Vector2(w*0.75,h*0.5),HOSTILE,-1.0]]:
        var p: Vector2 = pair[0]
        var c: Color = pair[1]
        var d: float = pair[2]
        battle_board.draw_arc(p,40,0,TAU,48,Color(c.r,c.g,c.b,0.26),1.0,true)
        battle_board.draw_colored_polygon(PackedVector2Array([p+Vector2(35*d,0),p+Vector2(-24*d,-17),p+Vector2(-15*d,0),p+Vector2(-24*d,17)]),c)
    if not state.is_empty():
        var b: Dictionary = state.get("battle",{})
        if b.get("state","")=="active":
            battle_board.draw_dashed_line(Vector2(w*0.35,h*0.5),Vector2(w*0.65,h*0.5),Color(0.36,0.65,0.79,0.6),1.0,7.0)

func update_controls() -> void:
    var battle: Dictionary = state.get("battle",{})
    var ship: Dictionary = state.get("ship",{})
    var condition: Dictionary = ship.get("condition",{})
    var active := battle.get("state","")=="active"
    for button in action_buttons:
        button.disabled = busy or not pending.is_empty() or not active or auto_running
    auto_step_button.disabled = busy or not pending.is_empty() or not active or auto_running
    auto_batch_button.disabled = auto_step_button.disabled
    auto_button.text = "Take control" if auto_running else "Start auto"
    # The stop button remains usable during a single in-flight auto turn.
    auto_button.disabled = not auto_running and (busy or not pending.is_empty() or not active)
    policy.disabled = busy or not pending.is_empty() or auto_running
    repair_button.disabled = busy or not pending.is_empty() or battle.is_empty() or active or (condition.get("hp",0)==condition.get("max_hp",0) and condition.get("temperature",0)==0)
    retry_button.disabled = busy or pending.is_empty()
    connect_button.disabled = busy or not pending.is_empty() or auto_running
    token.editable = pending.is_empty() and not busy and not auto_running
    port.editable = pending.is_empty() and not busy and not auto_running

func refresh() -> void:
    if busy or not pending.is_empty():return
    send(HTTPClient.METHOD_GET,"/state",{})

func command(stance: String) -> void:
    if auto_running:return
    if busy or not pending.is_empty() or state.is_empty():return
    pending={"action":"stance","request_id":Crypto.new().generate_random_bytes(16).hex_encode(),"revision":int(state["battle"]["revision"]),"stance":stance}
    retry_pending()

func auto_timeout() -> void:
    if auto_running:automatic(1)

func stop_auto() -> void:
    auto_running=false
    auto_timer.stop()

func toggle_auto() -> void:
    if auto_running:
        stop_auto()
        status.text="Manual control after the current turn commits."
        update_controls()
        return
    if busy or not pending.is_empty() or state.get("battle",{}).get("state","")!="active":return
    auto_running=true
    automatic(1)

func automatic(steps: int) -> void:
    if busy or not pending.is_empty() or state.get("battle",{}).get("state","")!="active":
        stop_auto()
        update_controls()
        return
    pending={"action":"auto","request_id":Crypto.new().generate_random_bytes(16).hex_encode(),"revision":int(state["battle"]["revision"]),"steps":steps,"policy":AUTO_POLICIES[policy.selected]}
    retry_pending()

func repair() -> void:
    if busy or not pending.is_empty() or state.is_empty():return
    pending={"action":"repair","request_id":Crypto.new().generate_random_bytes(16).hex_encode(),"revision":int(state["ship"]["condition"]["revision"])}
    retry_pending()

func retry_pending() -> void:
    if busy or pending.is_empty():return
    send(HTTPClient.METHOD_POST,"/action",pending)

func send(method: int, endpoint: String, payload: Dictionary) -> void:
    busy=true
    update_controls()
    var headers := PackedStringArray(["X-Preview-Token: "+token.text,"Content-Type: application/json"])
    var error := http.request("http://127.0.0.1:%d%s" % [int(port.value),endpoint],headers,method,JSON.stringify(payload) if method==HTTPClient.METHOD_POST else "")
    if error!=OK:
        busy=false
        stop_auto()
        status.text="Connection error. Retry the same command if one was sent."
        update_controls()

func receive(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
    busy=false
    var data: Variant=JSON.parse_string(body.get_string_from_utf8())
    if result!=HTTPRequest.RESULT_SUCCESS or not data is Dictionary:
        stop_auto()
        status.text="Response unavailable. Retrying preserves the request ID."
        update_controls()
        return
    if code!=200:
        stop_auto()
        if code>=400 and code<500:
            pending.clear()
        status.text=str(data.get("error","Command rejected"))
        update_controls()
        return
    if not data.has("battle") or not data.has("ship"):
        stop_auto()
        status.text="Unexpected response from preview server."
        update_controls()
        return
    pending.clear()
    state=data
    var b: Dictionary=state["battle"]
    var s: Dictionary=state["ship"]
    var c: Dictionary=s["condition"]
    summary.text="%s // %s // TURN %s // CREDITS %s" % [str(b["kind"]).to_upper(),str(b["state"]).to_upper(),b["revision"],state["credits"]]
    health.max_value=float(c["max_hp"])
    health.value=float(c["hp"])
    enemy_health.max_value=float(b["enemy_max_hp"])
    enemy_health.value=float(b["enemy_hp"])
    shields.max_value=24.0
    shields.value=float(b["shield"]) if b["state"]=="active" else 0.0
    heat.max_value=float(b["heat_limit"])*2.0
    heat.value=float(c["temperature"])
    telemetry.text="Hull %s/%s · shield %s · heat %s/%s · reactor %s · slots %s" % [c["hp"],c["max_hp"],int(shields.value),c["temperature"],b["heat_limit"],s["power_generation"],", ".join(PackedStringArray(s["slots"]))]
    var receipt: Dictionary = data.get("receipt",{})
    if receipt.has("steps"):
        var decisions := PackedStringArray()
        for step in receipt["steps"]:
            decisions.append("%s: %s" % [step["revision"],str(step["stance"]).to_upper()])
        auto_trace.text="Autopilot / %s: %s" % [receipt["policy"],", ".join(decisions)]
    else:
        auto_trace.text=""
    if b["state"]!="active":
        stop_auto()
    status.text="Battle complete. Historical result preserved; repair changes current ship only." if b["state"]!="active" else ("Autopilot active — take control to pause." if auto_running else "Choose a combat stance or autopilot.")
    battle_board.queue_redraw()
    if auto_running:
        auto_timer.start()
    update_controls()
