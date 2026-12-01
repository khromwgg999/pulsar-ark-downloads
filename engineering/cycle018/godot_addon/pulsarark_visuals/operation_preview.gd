extends Control
## Desktop-only HUD bridge to tools.operation_demo or tools.frontier_demo.
## Commands only; server decides prices, movement, combat and visible entities.
var state: Dictionary = {}
var chosen: String = ""
var group_mode: bool = false
var selected_group: Array[String] = []
const MOBILE_UNITS := ["scout","rover","harvester","warden"]
const MAX_GROUP := 8
var selected_mode: String = "command"
var request: HTTPRequest
var token_field: LineEdit
var status_label: Label
var resources_label: Label
var control_label: Label
var selection_label: Label
var queue_label: Label
var cargo_label: Label
var logistics_label: Label
var plan_label: Label
var order_label: Label
var harvest_button: Button
var return_button: Button
var tactical_buttons: Dictionary = {}
var build_buttons: Dictionary = {}
var train_buttons: Dictionary = {}
var board: Control
var tactical
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")
var next_poll: float = 0.0
var connected: bool = false
var busy: bool = false
var is_action: bool = false
var port_field: SpinBox
const BACK := Color(0.026,0.043,0.072)
const EDGE := Color(0.13,0.31,0.41)
const CYAN := Color(0.34,0.91,1.0)
const ENEMY := Color(1.0,0.42,0.32)

func _ready() -> void:
    var style := Theme.new()
    style.default_font_size=15
    theme=style
    var panel := Panel.new()
    add_child(panel)
    panel.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    var bg := StyleBoxFlat.new()
    bg.bg_color=BACK
    panel.add_theme_stylebox_override("panel",bg)
    var margins := MarginContainer.new()
    add_child(margins)
    margins.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    for key in ["margin_left","margin_right","margin_top","margin_bottom"]:
        margins.add_theme_constant_override(key,14)
    var root := VBoxContainer.new()
    margins.add_child(root)
    root.add_theme_constant_override("separation",10)
    var header := HBoxContainer.new()
    root.add_child(header)
    var title := Label.new()
    title.text="PULSARARK  /  PLANETARY COMMAND"
    title.add_theme_font_size_override("font_size",20)
    title.modulate=CYAN
    title.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    header.add_child(title)
    resources_label=Label.new()
    header.add_child(resources_label)
    var connection := HBoxContainer.new()
    root.add_child(connection)
    token_field=LineEdit.new()
    token_field.placeholder_text="Local preview token"
    token_field.secret=true
    token_field.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    connection.add_child(token_field)
    port_field=SpinBox.new()
    port_field.min_value=1024
    port_field.max_value=65535
    port_field.value=8765
    connection.add_child(port_field)
    add_button(connection,"Connect",connect_preview)
    status_label=Label.new()
    status_label.text="Launch python -m tools.frontier_demo (persistent) or tools.operation_demo first."
    status_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    root.add_child(status_label)
    var main := HBoxContainer.new()
    root.add_child(main)
    main.size_flags_vertical=Control.SIZE_EXPAND_FILL
    board=Control.new()
    board.custom_minimum_size=Vector2(280,280)
    board.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    board.size_flags_vertical=Control.SIZE_EXPAND_FILL
    board.mouse_filter=Control.MOUSE_FILTER_STOP
    main.add_child(board)
    board.draw.connect(draw_board)
    board.gui_input.connect(board_input)
    board.resized.connect(board.queue_redraw)
    tactical=TACTICAL.new()
    tactical.custom_minimum_size=Vector2(280,280)
    tactical.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    tactical.size_flags_vertical=Control.SIZE_EXPAND_FILL
    main.add_child(tactical)
    tactical.cell_clicked.connect(handle_cell)
    tactical.hide()
    var scroll := ScrollContainer.new()
    scroll.custom_minimum_size=Vector2(200,0)
    scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
    main.add_child(scroll)
    var actions := VBoxContainer.new()
    actions.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    scroll.add_child(actions)
    selection_label=Label.new()
    selection_label.text="SELECT UNIT"
    actions.add_child(selection_label)
    order_label=Label.new()
    order_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    order_label.hide()
    actions.add_child(order_label)
    cargo_label=Label.new()
    cargo_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    cargo_label.hide()
    actions.add_child(cargo_label)
    queue_label=Label.new()
    queue_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    queue_label.hide()
    actions.add_child(queue_label)
    logistics_label=Label.new()
    logistics_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    logistics_label.hide()
    actions.add_child(logistics_label)
    plan_label=Label.new()
    plan_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    plan_label.hide()
    actions.add_child(plan_label)
    control_label=Label.new()
    control_label.text="CONTROL / MANUAL"
    control_label.modulate=CYAN
    actions.add_child(control_label)
    add_button(actions,"Manual control",func(): send_action({"action":"control","mode":"manual"}))
    add_button(actions,"Assist idle units",func(): send_action({"action":"control","mode":"assist"}))
    add_button(actions,"Full autopilot",func(): send_action({"action":"control","mode":"auto"}))
    add_button(actions,"2D / 3D view",toggle_view)
    add_button(actions,"Toggle group selection",toggle_group)
    add_button(actions,"Clear selection",clear_selection)
    add_button(actions,"Move / attack",func(): set_mode("command"))
    for kind in ["stop","hold","attack_move"]:
        add_tactical_button(actions,kind)
    harvest_button=add_button(actions,"Harvest",func(): set_mode("harvest"))
    return_button=add_button(actions,"Вернуть груз",set_return_mode)
    return_button.hide()
    add_button(actions,"Repair nearby unit · 12",func(): set_mode("repair"))
    build_buttons["generator"]=add_button(actions,"Build generator · 40",func(): set_mode("generator"))
    build_buttons["refinery"]=add_button(actions,"Build refinery · 60",func(): set_mode("refinery"))
    build_buttons["factory"]=add_button(actions,"Build factory · 85",func(): set_mode("factory"))
    for kind in ["scout","rover","harvester","warden"]:
        add_train_button(actions,kind)
    request=HTTPRequest.new()
    request.timeout=3.0
    add_child(request)
    request.request_completed.connect(receive)

func add_button(parent: Control, label_text: String, callback: Callable) -> Button:
    var button := Button.new()
    button.text=label_text
    button.custom_minimum_size.y=36
    var normal := StyleBoxFlat.new()
    normal.bg_color=Color(0.06,0.12,0.18)
    normal.set_border_width_all(1)
    normal.border_color=EDGE
    normal.set_corner_radius_all(4)
    normal.content_margin_left=8
    normal.content_margin_right=8
    var hover := normal.duplicate() as StyleBoxFlat
    hover.border_color=CYAN
    hover.bg_color=Color(0.09,0.19,0.26)
    button.add_theme_stylebox_override("normal",normal)
    button.add_theme_stylebox_override("hover",hover)
    button.pressed.connect(callback)
    parent.add_child(button)
    return button

func add_train_button(parent: Control, kind: String) -> void:
    train_buttons[kind]=add_button(parent,"Train "+kind,func(): send_action({"action":"train","factory":chosen,"kind":kind}))

func add_tactical_button(parent: Control, kind: String) -> void:
    var names := {"stop":"Стоп","hold":"Удерживать","attack_move":"Двигаться с атакой"}
    var button := add_button(parent,str(names[kind]),func(): tactical_pressed(kind))
    button.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    button.hide()
    tactical_buttons[kind]=button

func catalogue_entry(section: String, kind: String) -> Dictionary:
    var catalogue: Dictionary=state.get("catalogue",{})
    for entry in catalogue.get(section,[]):
        if str(entry.get("id",""))==kind:return entry
    return {}

func catalogue_name(kind: String) -> String:
    for section in ["units","buildings"]:
        var entry := catalogue_entry(section,kind)
        if not entry.is_empty():return str(entry.get("name",kind))
    return kind

func tactical_ids() -> Array[String]:
    var ids: Array[String]=[]
    if group_mode:ids.assign(selected_group)
    elif not chosen.is_empty():ids.append(chosen)
    return ids

func tactical_reason(kind: String) -> String:
    var entry := catalogue_entry("tactical_commands",kind)
    if entry.is_empty():return "Приказ недоступен в этой операции."
    if not connected:return "Подключитесь к бою."
    if busy:return "Дождитесь ответа сервера."
    if state.get("winner")!=null or state.get("state","active")!="active":return "Операция завершена."
    if state.get("control_mode","manual")=="auto":return "Включите ручное управление или помощь."
    var ids := tactical_ids()
    if ids.is_empty():return "Выберите свои подразделения." if group_mode else "Выберите своё подразделение."
    for id_value in ids:
        var unit := entity_for(id_value)
        if unit.get("side","")!=state.get("side","human") or unit.get("kind","") not in MOBILE_UNITS:
            return "Приказ доступен только своим подразделениям."
        if bool(entry.get("armed_only",false)):
            var unit_entry := catalogue_entry("units",str(unit.get("kind","")))
            if str(unit_entry.get("weapon","unarmed"))=="unarmed":return "Выберите только боевые подразделения."
    return ""

func order_description(unit: Dictionary) -> String:
    var order_value: Variant=unit.get("order")
    if not order_value is Dictionary:return "Ожидает приказа"
    var order: Dictionary=order_value
    var destination: Variant=order.get("target")
    var point: String=""
    if destination is Array and destination.size()==2:
        point=" → %d, %d" % [int(destination[0]),int(destination[1])]
    match str(order.get("kind","")):
        "stop":return "Стоп · ждать нового приказа"
        "hold":return "Удержание позиции · огонь без преследования"
        "attack_move":return "Движение с атакой"+point
        "move":return "Движение"+point
        "attack":return "Атака выбранной цели"
        "harvest":return "Добыча"+point
        "return":return "Доставка груза"
        _:return "Выполняет приказ"

func refresh_tactical_orders() -> void:
    var supported: bool=false
    for kind in tactical_buttons:
        var button: Button=tactical_buttons[kind]
        var entry := catalogue_entry("tactical_commands",str(kind))
        button.visible=not entry.is_empty()
        button.disabled=true
        if entry.is_empty():continue
        supported=true
        button.text=str(entry.get("name",kind))
        var reason: String=tactical_reason(str(kind))
        button.disabled=not reason.is_empty()
        var help := {"stop":"Остановиться и ждать нового приказа.","hold":"Стоять на месте и стрелять в пределах дальности, без преследования.","attack_move":"Двигаться к точке, вести огонь по видимым целям в дальности и продолжать путь."}
        button.tooltip_text=reason if not reason.is_empty() else str(help.get(kind,""))
    order_label.hide()
    if not supported:
        if selected_mode=="attack_move":selected_mode="command"
        return
    var lines := PackedStringArray()
    for id_value in tactical_ids():
        var unit := entity_for(id_value)
        if unit.get("side","")!=state.get("side","human") or not unit.has("order"):continue
        var text: String=order_description(unit)
        lines.append(catalogue_name(str(unit.get("kind","")))+": "+text if group_mode else text)
    if not lines.is_empty():
        order_label.text=("ПРИКАЗЫ ГРУППЫ" if group_mode else "ПРИКАЗ")+"\n"+"\n".join(lines)
        order_label.show()

func tactical_pressed(kind: String) -> void:
    var reason: String=tactical_reason(kind)
    if not reason.is_empty():
        status_label.text=reason
        return
    if kind=="attack_move":
        # This targeting mode retains a selected group; ordinary set_mode
        # clears it for build/harvest/repair, which are single-unit actions.
        selected_mode="attack_move"
        status_label.text="Выберите точку движения с атакой."
        return
    issue_tactical_order(kind,null)

func issue_tactical_order(kind: String, target: Variant) -> void:
    var reason: String=tactical_reason(kind)
    if not reason.is_empty():
        status_label.text=reason
        return
    if group_mode:
        send_action({"action":"group","units":selected_group.duplicate(),"kind":kind,"target":target})
    else:
        send_action({"action":"command","unit":chosen,"kind":kind,"target":target})
    if busy:selected_mode="command"

func cargo_status(cargo: Dictionary) -> String:
    match str(cargo.get("state","idle")):
        "to_deposit":return "К месторождению"
        "mining":return "Добыча"
        "returning":return "Доставка на переработку"
        "unloading":return "Разгрузка: осталось %d такт." % int(cargo.get("unload_remaining",0))
        "waiting_refinery":return "Ожидание готовой переработки"
        "waiting_route":return "Ожидание свободного пути"
        "waiting_power":return "Ожидание энергии для разгрузки"
        "manual":return "Ручной маршрут; груз сохранён"
        "idle":return "Груз сохранён; выберите доставку" if int(cargo.get("amount",0))>0 else "Готов к добыче"
        _:return "Ожидание данных о рейсе"

func production_reason(reason: String) -> String:
    match reason:
        "economy_recovery", "replace_harvester", "missing_harvester":return "Восстановление добычи"
        "initial_defense", "first_defender":return "Первая защита базы"
        "counter_armor", "anti_armor", "visible_armor":return "Ответ на обнаруженную бронетехнику"
        "siege_support", "siege", "visible_structures":return "Поддержка против укреплений"
        "combined_arms", "mixed_force", "balanced_roster", "recon_screen":return "Пополнение состава армии"
        _:return "Подготовка следующего подразделения"

func refresh_logistics() -> void:
    cargo_label.hide()
    logistics_label.hide()
    plan_label.hide()
    return_button.visible=state.has("logistics")
    return_button.disabled=true
    return_button.tooltip_text="Выберите свой добытчик с грузом, затем готовую переработку."
    if not state.has("logistics"):return
    var totals: Dictionary=state.get("logistics",{})
    logistics_label.text="ДОСТАВКА\nДобыто: %d · доставлено: %d\nПотеряно с техникой: %d" % [int(totals.get("extracted",0)),int(totals.get("delivered",0)),int(totals.get("lost",0))]
    logistics_label.show()
    var selected := entity_for(chosen)
    var own: bool=selected.get("side","")==state.get("side","human")
    if not group_mode and own and selected.get("kind","")=="harvester" and selected.has("cargo"):
        var cargo: Dictionary=selected["cargo"]
        cargo_label.text="ГРУЗ %d / %d\n%s" % [int(cargo.get("amount",0)),int(cargo.get("capacity",0)),cargo_status(cargo)]
        cargo_label.show()
        var can_order: bool=state.get("control_mode","manual")!="auto" and state.get("winner")==null and state.get("state","active")=="active"
        return_button.disabled=int(cargo.get("amount",0))<=0 or not can_order or not connected or busy
        if not can_order:return_button.tooltip_text="Для команды нужен активный бой и ручной или assist режим."
    var plan_value: Variant=state.get("production_plan")
    if not plan_value is Dictionary or plan_value.is_empty():return
    var plan: Dictionary=plan_value
    var unit_kind: String=str(plan.get("unit",""))
    var unit_entry := catalogue_entry("units",unit_kind)
    if unit_entry.is_empty():return
    var price: int=int(unit_entry.get("cost",0))
    var funds: int=int(state.get("credits",0))
    var active: bool=state.get("control_mode","manual")=="auto" and state.get("winner")==null and state.get("state","active")=="active"
    plan_label.text="ПЛАН АВТОПИЛОТА"+("" if active else " · пауза")
    plan_label.text+="\n%s\nЦена: %d · на счету: %d" % [catalogue_name(unit_kind),price,funds]
    if funds<price:plan_label.text+="\nНужно ещё: %d" % (price-funds)
    else:plan_label.text+="\nСредств на покупку хватает"
    plan_label.text+="\n"+production_reason(str(plan.get("reason","")))+"\nПлан не списывает кредиты."
    plan_label.show()

func set_return_mode() -> void:
    var selected := entity_for(chosen)
    if group_mode or selected.get("side","")!=state.get("side","human") or selected.get("kind","")!="harvester" or int(selected.get("cargo",{}).get("amount",0))<=0:
        status_label.text="Выберите свой добытчик с грузом."
        return
    if state.get("control_mode","manual")=="auto":
        status_label.text="Включите ручной или assist режим для возврата груза."
        return
    set_mode("return")
    status_label.text="Выберите свою готовую переработку для разгрузки."

func return_to_cell(cell: Vector2i) -> void:
    var selected := entity_for(chosen)
    if selected.get("side","")!=state.get("side","human") or selected.get("kind","")!="harvester" or int(selected.get("cargo",{}).get("amount",0))<=0:
        status_label.text="Выберите свой добытчик с грузом."
        return
    for entity in state.get("entities",[]):
        var position: Array=entity["pos"]
        if Vector2i(int(position[0]),int(position[1]))!=cell:continue
        if entity.get("side","")!=state.get("side","human") or entity.get("kind","")!="refinery":
            status_label.text="Для разгрузки выберите свою переработку."
            return
        if not bool(entity.get("is_ready",false)):
            status_label.text="Переработка ещё строится."
            return
        send_action({"action":"command","unit":chosen,"kind":"return","target":entity["id"]})
        if busy:selected_mode="command"
        return
    status_label.text="Для разгрузки выберите свою готовую переработку."

func availability_reason(reason: String) -> String:
    if reason.begins_with("requires:"):
        return "Нужно завершить: "+catalogue_name(reason.trim_prefix("requires:"))
    match reason:
        "operational_factory_required":return "Нужен действующий завод"
        "production_queues_full", "selected_queue_full":return "Очередь завода заполнена"
        "insufficient_power":return "Не хватает энергии"
        "entity_capacity":return "Достигнут лимит объектов"
        "insufficient_credits":return "Не хватает кредитов"
        "operation_finished":return "Операция завершена"
        "bootstrap_only":return "Только стартовая постройка"
        "select_factory":return "Выберите свой завод"
        "factory_under_construction":return "Завод ещё строится"
        "manual_control_required":return "Включите ручной или assist режим"
        _:return reason

func update_catalogue_button(button: Button, entry: Dictionary, extra_reasons: Array = []) -> void:
    var reasons: Array=entry.get("disabled_reasons",entry.get("reasons",[])).duplicate()
    for reason in extra_reasons:
        if reason not in reasons:reasons.append(reason)
    if state.get("control_mode","manual")=="auto":reasons.append("manual_control_required")
    button.disabled=not bool(entry.get("available",false)) or not reasons.is_empty()
    var lines := PackedStringArray()
    for reason in reasons:lines.append(availability_reason(str(reason)))
    button.text="%s · %s" % [entry.get("name",entry.get("id","?")),entry.get("cost","?")]
    if not lines.is_empty():button.text+="\n"+lines[0]
    button.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    button.tooltip_text="%s\n%s" % [button.text,"\n".join(lines)]

func refresh_catalogue() -> void:
    if not state.has("catalogue"):
        # A ruleset-1 response keeps the original controls and server validation.
        var old_builds := {"generator":"Build generator · 40","refinery":"Build refinery · 60","factory":"Build factory · 85"}
        for kind in build_buttons:
            var button: Button=build_buttons[kind]
            button.text=old_builds[kind]
            button.disabled=false
            button.autowrap_mode=TextServer.AUTOWRAP_OFF
            button.tooltip_text=""
        for kind in train_buttons:
            var button: Button=train_buttons[kind]
            button.text="Train "+kind
            button.disabled=false
            button.autowrap_mode=TextServer.AUTOWRAP_OFF
            button.tooltip_text=""
        return
    for kind in build_buttons:
        update_catalogue_button(build_buttons[kind],catalogue_entry("buildings",kind))
    var selected := entity_for(chosen)
    var extra: Array=[]
    if group_mode or selected.get("kind","")!="factory" or selected.get("side","")!=state.get("side","human"):
        extra.append("select_factory")
    elif not bool(selected.get("is_ready",false)):
        extra.append("factory_under_construction")
    elif state.get("queues",{}).get(chosen,[]).size()>=4:
        extra.append("selected_queue_full")
    for kind in train_buttons:
        update_catalogue_button(train_buttons[kind],catalogue_entry("units",kind),extra)

func connect_preview() -> void:
    if busy:return
    connected=true
    poll()

func toggle_view() -> void:
    tactical.visible=not tactical.visible
    board.visible=not tactical.visible
    if tactical.visible:tactical.sync(state,chosen,selected_group)

func set_mode(mode: String) -> void:
    selected_mode=mode
    if mode!="command":
        group_mode=false
        selected_group.clear()
        refresh_selection()
    status_label.text="Command: "+mode+" — select a tile."

func send(method: int, endpoint: String, payload: Dictionary = {}) -> void:
    if busy or not connected:return
    busy=true
    refresh_tactical_orders()
    is_action=method==HTTPClient.METHOD_POST
    var headers := PackedStringArray(["X-Preview-Token: "+token_field.text,"Content-Type: application/json"])
    var url := "http://127.0.0.1:%d%s" % [int(port_field.value),endpoint]
    var err := request.request(url,headers,method,JSON.stringify(payload) if is_action else "")
    if err!=OK:
        busy=false
        connected=false
        status_label.text="Connection failed: "+str(err)
        refresh_tactical_orders()

func poll() -> void:
    send(HTTPClient.METHOD_GET,"/state")

func send_action(payload: Dictionary) -> void:
    if not connected or busy:
        status_label.text="Waiting for server connection."
        return
    if state.get("control_mode","manual")=="auto" and payload.get("action","")!="control":
        status_label.text="Take manual or assist control first."
        return
    if state.has("frontier"):
        payload["request_id"]=Crypto.new().generate_random_bytes(16).hex_encode()
        payload["revision"]=int(state.get("revision",0))
    send(HTTPClient.METHOD_POST,"/action",payload)

func receive(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
    busy=false
    var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
    if result!=HTTPRequest.RESULT_SUCCESS or not parsed is Dictionary:
        connected=false
        status_label.text="Preview server unavailable."
        refresh_tactical_orders()
        return
    if response_code!=200:
        if response_code==403:connected=false
        status_label.text=str(parsed.get("error","Request rejected"))
        refresh_tactical_orders()
        return
    state=parsed
    control_label.text="CONTROL / "+str(state.get("control_mode","manual")).to_upper()
    var energy: Array=state.get("energy",[0,0])
    var resource: String=str(state.get("catalogue",{}).get("resource","ORE")).to_upper()
    resources_label.text="%s  ·  %s %s   PWR %s/%s   T %s" % [str(state.get("biome","training")).replace("_"," ").to_upper(),resource,state.get("credits",0),energy[1],energy[0],state.get("tick",0)]
    if is_action:status_label.text="Command accepted."
    if state.has("frontier"):
        var frontier: Dictionary=state["frontier"]
        var outcome: String=str(state.get("state","active"))
        if outcome!="active":
            status_label.text="ОПЕРАЦИЯ / НИЧЬЯ · ВЛАДЕЛЕЦ ПЛАНЕТЫ: "+str(frontier.get("owner","unknown")) if outcome=="draw" else "OPERATION / "+outcome.to_upper()+" · PLANET OWNER: "+str(frontier.get("owner","unknown"))
    elif state.get("winner")!=null:
        status_label.text="ОПЕРАЦИЯ ЗАВЕРШЕНА / НИЧЬЯ" if state["winner"]=="draw" else "OPERATION COMPLETE / "+str(state["winner"]).to_upper()
    if entity_for(chosen).is_empty():chosen=""
    for id_value in selected_group.duplicate():
        if entity_for(id_value).is_empty():selected_group.erase(id_value)
    update_selection_label()
    refresh_catalogue()
    refresh_logistics()
    refresh_tactical_orders()
    board.queue_redraw()
    if tactical.visible:tactical.sync(state,chosen,selected_group)

func _process(delta: float) -> void:
    next_poll-=delta
    if connected and not busy and next_poll<=0.0:
        next_poll=0.35
        poll()

func cell_size() -> float:
    return minf(board.size.x,board.size.y)/maxf(1.0,float(state.get("size",24)))

func offset() -> Vector2:
    return (board.size-Vector2.ONE*cell_size()*float(state.get("size",24)))*0.5

func cell_center(p: Array) -> Vector2:
    return offset()+(Vector2(float(p[0]),float(p[1]))+Vector2(0.5,0.5))*cell_size()

func entity_for(id_value: String) -> Dictionary:
    for e in state.get("entities",[]):
        if e["id"]==id_value:return e
    return {}

func draw_board() -> void:
    var n := int(state.get("size",24))
    var s := cell_size()
    var o := offset()
    var biome: String=str(state.get("biome","training"))
    var soil: Color=Color(0.04,0.07,0.11)
    var rock: Color=Color(0.21,0.25,0.32)
    match biome:
        "ice_ridges", "frozen_basin":
            soil=Color(0.09,0.17,0.22)
            rock=Color(0.37,0.56,0.65)
        "basalt_plateau":
            soil=Color(0.12,0.08,0.09)
            rock=Color(0.35,0.22,0.20)
        "dust_highlands":
            soil=Color(0.15,0.12,0.08)
            rock=Color(0.43,0.34,0.22)
    board.draw_rect(Rect2(o,Vector2.ONE*s*n),soil)
    for i in range(n+1):
        board.draw_line(o+Vector2(i*s,0),o+Vector2(i*s,n*s),Color(0.11,0.19,0.26),1)
        board.draw_line(o+Vector2(0,i*s),o+Vector2(n*s,i*s),Color(0.11,0.19,0.26),1)
    for p in state.get("blocked",[]):board.draw_rect(Rect2(cell_center(p)-Vector2.ONE*s*0.46,Vector2.ONE*s*0.92),rock)
    for p in state.get("deposits",[]):board.draw_circle(cell_center(p),s*0.27,Color(0.8,0.65,0.29))
    if state.has("objective"):
        var center := cell_center(state["objective"])
        board.draw_circle(center,s*0.82,CYAN,false,2)
        board.draw_arc(center,s*0.98,0.0,TAU*float(state.get("capture",0))/15.0,24,CYAN,3)
    for e in state.get("entities",[]):
        var c := cell_center(e["pos"])
        var team := CYAN if e["side"]=="human" else ENEMY
        var building: bool = e["kind"] in ["hq","generator","refinery","factory"]
        if building:
            board.draw_rect(Rect2(c-Vector2.ONE*s*0.39,Vector2.ONE*s*0.78),team)
            board.draw_rect(Rect2(c-Vector2.ONE*s*0.28,Vector2.ONE*s*0.56),BACK)
        else:
            board.draw_circle(c,s*0.32,team)
        var hp_ratio := clampf(float(e.get("hp",0))/maxf(1.0,float(e.get("max_hp",1))),0.0,1.0)
        var bar_origin := c+Vector2(-s*0.39,-s*0.47)
        board.draw_rect(Rect2(bar_origin,Vector2(s*0.78,maxf(2.0,s*0.09))),BACK)
        board.draw_rect(Rect2(bar_origin,Vector2(s*0.78*hp_ratio,maxf(2.0,s*0.09))),team)
        if e["id"]==chosen or e["id"] in selected_group:board.draw_rect(Rect2(c-Vector2.ONE*s*0.48,Vector2.ONE*s*0.96),Color.WHITE,false,2)

func board_input(event: InputEvent) -> void:
    var clicked := false
    var p := Vector2.ZERO
    if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
        clicked=true
        p=event.position
    elif event is InputEventScreenTouch and event.pressed:
        clicked=true
        p=event.position
    if not clicked or state.is_empty() or busy:return
    var c := Vector2i(((p-offset())/cell_size()).floor())
    handle_cell(c)

func update_selection_label() -> void:
    queue_label.hide()
    selection_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART if state.has("catalogue") else TextServer.AUTOWRAP_OFF
    if group_mode:
        selection_label.text="GROUP / %d of %d" % [selected_group.size(),MAX_GROUP]
    else:
        var selected := entity_for(chosen)
        if selected.is_empty():
            selection_label.text="SELECT UNIT"
        else:
            selection_label.text="%s  %s/%s HP" % [str(selected.get("kind","unit")).to_upper(),selected.get("hp",0),selected.get("max_hp",0)]
            if selected.get("kind","")=="harvester":
                var remaining := maxi(0,int(selected.get("repair_ready",0))-int(state.get("tick",0)))
                selection_label.text+="\nREPAIR / READY" if remaining==0 else "\nREPAIR / %d TICKS" % remaining
            if state.has("catalogue"):
                var roles := {"recon_anti_light":"Разведка / против лёгких целей","anti_armor":"Против бронетехники","siege":"Осада","civilian_economy":"Добыча / ремонт","infrastructure":"Инфраструктура"}
                var armors := {"light":"Лёгкая","armored":"Бронетехника","structure":"Сооружение"}
                var role: String=str(selected.get("role",""))
                var armor: String=str(selected.get("armor",""))
                selection_label.text+="\nРоль: "+str(roles.get(role,role))+"\nБроня: "+str(armors.get(armor,armor))
                if selected.has("construction_remaining"):
                    var ticks := int(selected["construction_remaining"])
                    selection_label.text+="\nСтроительство: %d такт." % ticks if ticks>0 else "\nПостройка готова"
                if selected.get("kind","")=="factory" and selected.get("side","")==state.get("side","human"):
                    var queue: Array=state.get("queues",{}).get(chosen,[])
                    queue_label.text="ОЧЕРЕДЬ %d / 4" % queue.size()
                    for item in queue:
                        queue_label.text+="\n%s · %s такт." % [catalogue_name(str(item[0])),item[1]]
                    queue_label.show()

func refresh_selection() -> void:
    update_selection_label()
    refresh_catalogue()
    refresh_logistics()
    refresh_tactical_orders()
    board.queue_redraw()
    if tactical.visible:tactical.sync(state,chosen,selected_group)

func clear_selection() -> void:
    chosen=""
    selected_group.clear()
    refresh_selection()

func toggle_group() -> void:
    group_mode=not group_mode
    selected_mode="command"
    clear_selection()
    status_label.text="Group selection: tap up to 8 units, then destination or enemy." if group_mode else "Single-unit selection."

func handle_cell(c: Vector2i) -> void:
    if state.is_empty() or busy:return
    var n := int(state.get("size",24))
    if c.x<0 or c.y<0 or c.x>=n or c.y>=n:return
    var pos := [c.x,c.y]
    if selected_mode=="attack_move":
        for blocked in state.get("blocked",[]):
            if Vector2i(int(blocked[0]),int(blocked[1]))==c:
                status_label.text="Выберите проходимую клетку."
                return
        issue_tactical_order("attack_move",pos)
        return
    if selected_mode=="return":
        return_to_cell(c)
        return
    if selected_mode in ["generator","refinery","factory"]:
        send_action({"action":"build","kind":selected_mode,"pos":pos})
        return
    for e in state.get("entities",[]):
        # JSON numbers are floats in Godot. Array equality distinguishes them
        # from the integer click coordinates, even when each number is equal.
        var entity_pos: Array=e["pos"]
        if Vector2i(int(entity_pos[0]),int(entity_pos[1]))==c:
            if e["side"]=="human":
                if selected_mode=="repair" and str(entity_for(chosen).get("kind",""))=="harvester" and chosen!=str(e["id"]):
                    send_action({"action":"command","unit":chosen,"kind":"repair","target":e["id"]})
                    return
                if group_mode:
                    var id_value: String=str(e["id"])
                    if e["kind"] not in MOBILE_UNITS:return
                    if id_value in selected_group:selected_group.erase(id_value)
                    elif selected_group.size()<MAX_GROUP:selected_group.append(id_value)
                    else:status_label.text="Group is full."
                else:
                    chosen=str(e["id"])
                refresh_selection()
            elif selected_mode=="command":
                if group_mode and not selected_group.is_empty():
                    send_action({"action":"group","units":selected_group.duplicate(),"kind":"attack","target":e["id"]})
                elif not chosen.is_empty():
                    send_action({"action":"command","unit":chosen,"kind":"attack","target":e["id"]})
            return
    if selected_mode=="repair":
        status_label.text="Select a harvester, then a damaged friendly unit nearby."
        return
    if group_mode and not selected_group.is_empty():
        send_action({"action":"group","units":selected_group.duplicate(),"kind":"move","target":pos})
    elif not chosen.is_empty():
        send_action({"action":"command","unit":chosen,"kind":"harvest" if selected_mode=="harvest" else "move","target":pos})
