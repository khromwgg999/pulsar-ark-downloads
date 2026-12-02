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
var ship_selector: OptionButton
var order_hint: Label
var roster_grid: GridContainer
var ship_cards: Array[Button] = []
var selected_ship := ""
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
    var scroll := ScrollContainer.new()
    scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
    margins.add_child(scroll)
    var root := VBoxContainer.new()
    root.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    scroll.add_child(root)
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
    status.text = "Run python -m tools.space_combat_demo --ships 3 first."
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
    roster_grid = GridContainer.new()
    roster_grid.columns = 2
    root.add_child(roster_grid)
    ship_selector = OptionButton.new()
    ship_selector.custom_minimum_size.y = 38
    ship_selector.add_item("Entire fleet")
    ship_selector.item_selected.connect(select_ship)
    root.add_child(ship_selector)
    order_hint = Label.new()
    order_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    order_hint.modulate = AMBER
    root.add_child(order_hint)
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
    var members: Array = roster_members()
    var count := maxi(1,members.size())
    var pairs: Array = [[Vector2(w*0.80,h*0.5),HOSTILE,-1.0,1.0]]
    for index in range(count):
        var member: Dictionary = members[index] if not members.is_empty() else {}
        var condition: Dictionary = member.get("condition",{})
        var row := index / 4
        var column := index % 4
        var p := Vector2(w*(0.10+0.13*column),h*(0.34+0.36*row) if count>4 else h*0.5)
        var color := AMBER if member.get("id","")==selected_ship and not selected_ship.is_empty() else CYAN
        if int(condition.get("hp",100))<=1:color=Color(0.35,0.42,0.48)
        pairs.append([p,color,1.0,0.48 if count>1 else 1.0])
    for pair in pairs:
        var p: Vector2 = pair[0]
        var c: Color = pair[1]
        var d: float = pair[2]
        var scale: float = pair[3]
        battle_board.draw_arc(p,40*scale,0,TAU,48,Color(c.r,c.g,c.b,0.26),1.0,true)
        battle_board.draw_colored_polygon(PackedVector2Array([p+Vector2(35*d,0)*scale,p+Vector2(-24*d,-17)*scale,p+Vector2(-15*d,0)*scale,p+Vector2(-24*d,17)*scale]),c)
    if not state.is_empty():
        var b: Dictionary = state.get("battle",{})
        if b.get("state","")=="active":
            battle_board.draw_dashed_line(Vector2(w*0.58,h*0.5),Vector2(w*0.71,h*0.5),Color(0.36,0.65,0.79,0.6),1.0,7.0)

func roster_members() -> Array:
    var roster: Dictionary = state.get("roster",{})
    if roster.has("ships"):return roster["ships"]
    if state.has("ship"):
        var legacy: Dictionary = state["ship"].duplicate(true)
        legacy["id"]=""
        legacy["flagship"]=true
        return [legacy]
    return []

func current_ship() -> Dictionary:
    var members: Array = roster_members()
    for member in members:
        if member.get("id","")==selected_ship:return member
    return members[0] if not members.is_empty() else {}

func battle_ship(ship_id: String) -> Dictionary:
    var battle: Dictionary = state.get("battle",{})
    for ship in battle.get("ships",[]):
        if ship.get("id","")==ship_id:return ship
    return {"shield":battle.get("shield",0),"heat_limit":battle.get("heat_limit",80)}

func ship_name(member: Dictionary, index: int) -> String:
    return "Flagship" if member.get("flagship",false) else "Escort %d" % index

func select_ship(index: int) -> void:
    var metadata: Variant = ship_selector.get_item_metadata(index)
    selected_ship=str(metadata) if metadata!=null else ""
    show_telemetry()
    update_controls()
    battle_board.queue_redraw()

func select_card(index: int) -> void:
    if busy or not pending.is_empty() or auto_running:return
    ship_selector.select(index+1)
    select_ship(index+1)

func rebuild_roster() -> void:
    ship_selector.clear()
    ship_selector.add_item("Entire fleet")
    ship_selector.set_item_metadata(0,"")
    for card in ship_cards:
        roster_grid.remove_child(card)
        card.queue_free()
    ship_cards.clear()
    var chosen := 0
    var members: Array = roster_members()
    var active: bool = state.get("battle",{}).get("state","")=="active"
    for index in range(members.size()):
        var member: Dictionary = members[index]
        var condition: Dictionary = member.get("condition",{})
        var combat: Dictionary = battle_ship(str(member.get("id","")))
        var name: String = ship_name(member,index)
        ship_selector.add_item("%s · %s" % [name,member.get("hull","")])
        ship_selector.set_item_metadata(index+1,member.get("id",""))
        if member.get("id","")==selected_ship and not selected_ship.is_empty():chosen=index+1
        var caption := "%s · %s/%s HP · heat %s/%s · shield %s" % [name,condition.get("hp",0),condition.get("max_hp",0),condition.get("temperature",0),combat.get("heat_limit",80),combat.get("shield",0) if active else 0]
        if int(condition.get("hp",100))<=1:caption+=" · DISABLED"
        var card := make_button(roster_grid,caption,select_card.bind(index))
        card.add_theme_font_size_override("font_size",13)
        ship_cards.append(card)
    ship_selector.select(chosen)
    if chosen==0:selected_ship=""

func show_telemetry() -> void:
    if state.is_empty():return
    var battle: Dictionary = state["battle"]
    var ship: Dictionary = current_ship()
    var condition: Dictionary = ship.get("condition",{})
    var combat: Dictionary = battle_ship(str(ship.get("id","")))
    health.max_value=float(condition.get("max_hp",100))
    health.value=float(condition.get("hp",0))
    enemy_health.max_value=float(battle["enemy_max_hp"])
    enemy_health.value=float(battle["enemy_hp"])
    shields.max_value=24.0
    shields.value=float(combat.get("shield",0)) if battle["state"]=="active" else 0.0
    heat.max_value=float(combat.get("heat_limit",80))*2.0
    heat.value=float(condition.get("temperature",0))
    var slots := PackedStringArray()
    for slot in ship.get("slots",[]):slots.append(str(slot) if slot!=null else "empty")
    telemetry.text="%s: hull %s/%s · shield %s · heat %s/%s · reactor %s · slots %s" % ["Flagship" if ship.get("flagship",true) else "Selected escort",condition.get("hp",0),condition.get("max_hp",0),int(shields.value),condition.get("temperature",0),combat.get("heat_limit",80),ship.get("power_generation",0),", ".join(slots)]
    var individual: bool = not selected_ship.is_empty() and battle.has("ships")
    order_hint.text="Selected ship receives the order; other ships GUARD this turn. Withdraw and autopilot command the entire fleet." if individual else "Manual stance applies to the entire fleet. Select a ship for individual orders. Repair services the flagship."
    repair_button.text="Repair selected ship" if not selected_ship.is_empty() else "Repair flagship"

func update_controls() -> void:
    var battle: Dictionary = state.get("battle",{})
    var ship: Dictionary = current_ship()
    var condition: Dictionary = ship.get("condition",{})
    var active: bool = battle.get("state","")=="active"
    for button in action_buttons:
        button.disabled = busy or not pending.is_empty() or not active or auto_running
    if not selected_ship.is_empty() and int(condition.get("hp",100))<=1:
        for index in range(3):action_buttons[index].disabled=true
    auto_step_button.disabled = busy or not pending.is_empty() or not active or auto_running
    auto_batch_button.disabled = auto_step_button.disabled
    auto_button.text = "Take control" if auto_running else "Start auto"
    # The stop button remains usable during a single in-flight auto turn.
    auto_button.disabled = not auto_running and (busy or not pending.is_empty() or not active)
    policy.disabled = busy or not pending.is_empty() or auto_running
    ship_selector.disabled = busy or not pending.is_empty() or auto_running or battle.is_empty()
    for card in ship_cards:card.disabled=ship_selector.disabled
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
    if not selected_ship.is_empty() and state["battle"].has("ships") and stance!="withdraw":
        pending["stance"]="guard"
        pending["orders"]={selected_ship:stance}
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
    var ship: Dictionary = current_ship()
    pending={"action":"repair","request_id":Crypto.new().generate_random_bytes(16).hex_encode(),"revision":int(ship["condition"]["revision"])}
    if not selected_ship.is_empty():
        pending["action"]="repair_ship"
        pending["ship_id"]=selected_ship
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
    summary.text="%s // %s // TURN %s // %s SHIPS // CREDITS %s" % [str(b["kind"]).to_upper(),str(b["state"]).to_upper(),b["revision"],roster_members().size(),state["credits"]]
    rebuild_roster()
    show_telemetry()
    var receipt: Dictionary = data.get("receipt",{})
    if receipt.has("steps"):
        var decisions := PackedStringArray()
        for step in receipt["steps"]:
            var orders: Dictionary = step.get("orders",{})
            if orders.is_empty():
                decisions.append("%s: %s" % [step["revision"],str(step["stance"]).to_upper()])
            else:
                var counts: Dictionary = {}
                for stance in orders.values():counts[stance]=int(counts.get(stance,0))+1
                var detail := PackedStringArray()
                for stance in ["attack","guard","vent","withdraw"]:
                    if counts.has(stance):detail.append("%s %s" % [counts[stance],str(stance).to_upper()])
                decisions.append("%s: %s" % [step["revision"],", ".join(detail)])
        auto_trace.text="Autopilot / %s: %s" % [receipt["policy"],"; ".join(decisions)]
    else:
        auto_trace.text=""
    if b["state"]!="active":
        stop_auto()
    status.text="Battle complete. Historical result preserved; repair changes current ship only." if b["state"]!="active" else ("Autopilot active — take control to pause." if auto_running else "Choose a combat stance or autopilot.")
    battle_board.queue_redraw()
    if auto_running:
        auto_timer.start()
    update_controls()
