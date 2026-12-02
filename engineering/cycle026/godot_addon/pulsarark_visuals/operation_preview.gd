extends Control
## Mouse/touch HUD bridge to tools.operation_demo or tools.frontier_demo.
## Commands only; server decides prices, movement, combat and visible entities.
var state: Dictionary = {}
var chosen: String = ""
var group_mode: bool = false
var selected_group: Array[String] = []
const MOBILE_UNITS := ["scout","rover","harvester","warden"]
const MAX_GROUP := 8
const ARMY_SELECTION = preload("res://addons/pulsarark_visuals/army_selection.gd")
const ORDER_FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
var army_selection = ARMY_SELECTION.new()
var group_slot_buttons: Dictionary = {}
var save_group_button: Button
var box_selection_button: Button
var selection_help_label: Label
var save_group_armed: bool = false
var touch_box_select_active: bool = false
var connection_generation: int = 0
var board_mouse_down: bool = false
var board_touch_ids: Dictionary = {}
var board_primary_touch: int = -1
var board_multi_touch: bool = false
var screen_touch_ids: Dictionary = {}
var smooth_motion_button: CheckButton
var board_pointer_start := Vector2.ZERO
var board_pointer_position := Vector2.ZERO
var board_pointer_moved: bool = false
var board_pointer_additive: bool = false
const SELECTION_DRAG_THRESHOLD := 8.0
var selected_mode: String = "command"
var request: HTTPRequest
var token_field: LineEdit
var status_label: Label
var result_label: Label
var resources_label: Label
var control_label: Label
var selection_label: Label
var queue_label: Label
var cargo_label: Label
var logistics_label: Label
var plan_label: Label
var order_label: Label
var contact_label: Label
var inspected_contact: String = ""
var base_label: Label
var rally_button: Button
var clear_rally_button: Button
var hover_cell := Vector2i(-1,-1)
var harvest_button: Button
var return_button: Button
var tactical_buttons: Dictionary = {}
var build_buttons: Dictionary = {}
var train_buttons: Dictionary = {}
var control_buttons: Dictionary = {}
var mode_buttons: Dictionary = {}
var mutating_buttons: Array[Button] = []
var board: Control
var tactical
var minimap
var faction_label: Label
var world_label: Label
var chain_label: Label
var camera_controls: HBoxContainer
var initialized_world: String=""
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")
const MINIMAP = preload("res://addons/pulsarark_visuals/world_minimap.gd")
var next_poll: float = 0.0
var connected: bool = false
var busy: bool = false
var is_action: bool = false
var port_field: SpinBox
const HUD_LAYOUT = preload("res://addons/pulsarark_visuals/hud_layout.gd")
var hud_header: Control
var hud_title: Label
var settings_button: Button
var hud_deck: Panel
var hud_tab_row: HBoxContainer
var hud_scroll: ScrollContainer
var hud_page_stack: VBoxContainer
var hud_pages: Dictionary={}
var hud_tabs: Dictionary={}
var hud_tab: String="connection"
var hud_previous_tab: String="orders"
var hud_safe_rect:=Rect2()
var hud_world_rect:=Rect2()
var hud_safe_area_override:=Rect2()
var hud_portrait: bool=false
var hud_text_scale: float=1.0
var hud_safe_poll: float=0.0
var result_details_label: Label
var selection_details_label: Label
const BACK := Color(0.026,0.043,0.072)
const EDGE := Color(0.13,0.31,0.41)
const CYAN := Color(0.34,0.91,1.0)
const ENEMY := Color(1.0,0.42,0.32)
const MEMORY := Color(1.0,0.72,0.30)

func _ready() -> void:
    var style := Theme.new()
    style.default_font_size=15
    theme=style
    var background := Panel.new()
    add_child(background)
    background.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    background.mouse_filter=Control.MOUSE_FILTER_IGNORE
    var bg := StyleBoxFlat.new()
    bg.bg_color=BACK
    background.add_theme_stylebox_override("panel",bg)
    hud_header=Control.new()
    add_child(hud_header)
    hud_title=Label.new()
    hud_title.text="PULSAR ARK"
    hud_title.modulate=CYAN
    hud_title.add_theme_font_size_override("font_size",18)
    hud_header.add_child(hud_title)
    settings_button=add_button(hud_header,"Связь",toggle_connection_panel)
    settings_button.tooltip_text="Подключение и доступность интерфейса"
    resources_label=Label.new()
    resources_label.text="НАЗЕМНАЯ ОПЕРАЦИЯ"
    resources_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    resources_label.max_lines_visible=2
    resources_label.text_overrun_behavior=TextServer.OVERRUN_TRIM_ELLIPSIS
    add_child(resources_label)
    status_label=Label.new()
    status_label.text="Подключитесь к локальному бою."
    status_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    status_label.max_lines_visible=2
    status_label.text_overrun_behavior=TextServer.OVERRUN_TRIM_ELLIPSIS
    add_child(status_label)
    result_label=Label.new()
    result_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    result_label.max_lines_visible=1
    result_label.text_overrun_behavior=TextServer.OVERRUN_TRIM_ELLIPSIS
    result_label.modulate=MEMORY
    result_label.hide()
    add_child(result_label)
    board=Control.new()
    board.mouse_filter=Control.MOUSE_FILTER_STOP
    board.clip_contents=true
    add_child(board)
    board.draw.connect(draw_board)
    board.gui_input.connect(board_input)
    board.resized.connect(func(): cancel_board_gestures();board.queue_redraw())
    board.mouse_exited.connect(func(): hover_cell=Vector2i(-1,-1);board.queue_redraw())
    board.visibility_changed.connect(func():
        if not board.is_visible_in_tree():cancel_board_gestures())
    tactical=TACTICAL.new()
    add_child(tactical)
    tactical.custom_minimum_size=Vector2.ZERO
    tactical.cell_clicked.connect(handle_cell)
    tactical.box_selected.connect(func(rectangle: Rect2, additive: bool):
        apply_box_selection(tactical.mobile_ids_in_rect(rectangle), additive))
    tactical.camera_changed.connect(func(bounds: Rect2):
        if is_instance_valid(minimap):
            minimap.camera_area=bounds
            minimap.queue_redraw())
    tactical.hide()
    hud_deck=Panel.new()
    add_child(hud_deck)
    hud_deck.clip_contents=true
    var deck_style:=StyleBoxFlat.new()
    deck_style.bg_color=Color("0d1e2b")
    deck_style.border_color=EDGE
    deck_style.set_border_width_all(1)
    deck_style.set_corner_radius_all(8)
    hud_deck.add_theme_stylebox_override("panel",deck_style)
    selection_label=Label.new()
    selection_label.text="ВЫБЕРИТЕ ПОДРАЗДЕЛЕНИЕ"
    selection_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    selection_label.max_lines_visible=1
    selection_label.text_overrun_behavior=TextServer.OVERRUN_TRIM_ELLIPSIS
    hud_deck.add_child(selection_label)
    hud_tab_row=HBoxContainer.new()
    hud_tab_row.add_theme_constant_override("separation",4)
    hud_deck.add_child(hud_tab_row)
    var titles: Dictionary={"orders":"Бой","base":"База","army":"Отряд","overview":"Обзор"}
    for key in titles:
        var tab_key: String=str(key)
        var button:=add_button(hud_tab_row,str(titles[key]),func(): set_hud_tab(tab_key))
        button.toggle_mode=true
        # Let the container reserve each short tab's real text width. Equal
        # wrapping widths can create a second line even when the whole row fits.
        button.autowrap_mode=TextServer.AUTOWRAP_OFF
        button.tooltip_text="Приказы подразделению" if key=="orders" else str(titles[key])
        for state_name in ["normal","hover","pressed","hover_pressed","disabled"]:
            var tab_style:=StyleBoxFlat.new()
            tab_style.bg_color=Color("153846") if state_name in ["pressed","hover_pressed"] else Color("102633")
            tab_style.border_color=CYAN if state_name in ["pressed","hover_pressed"] else EDGE
            tab_style.set_border_width_all(1)
            tab_style.content_margin_left=3
            tab_style.content_margin_right=3
            tab_style.content_margin_top=3
            tab_style.content_margin_bottom=3
            button.add_theme_stylebox_override(state_name,tab_style)
        button.size_flags_horizontal=Control.SIZE_EXPAND_FILL
        button.add_theme_font_size_override("font_size",14)
        hud_tabs[key]=button
    hud_scroll=ScrollContainer.new()
    hud_scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
    hud_scroll.follow_focus=true
    hud_deck.add_child(hud_scroll)
    hud_page_stack=VBoxContainer.new()
    hud_page_stack.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    hud_scroll.add_child(hud_page_stack)
    for key in ["orders","base","army","overview","connection"]:
        var page:=VBoxContainer.new()
        page.name="HUD_"+str(key)
        page.size_flags_horizontal=Control.SIZE_EXPAND_FILL
        page.add_theme_constant_override("separation",6)
        hud_page_stack.add_child(page)
        hud_pages[key]=page
        page.hide()
    var orders: Control=hud_pages["orders"]
    var base_page: Control=hud_pages["base"]
    var army_page: Control=hud_pages["army"]
    var overview: Control=hud_pages["overview"]
    var connection: Control=hud_pages["connection"]
    add_hud_label(connection,"ПОДКЛЮЧЕНИЕ",true)
    add_hud_label(connection,"Запустите локальный сервер и введите его токен. Параметры связи не меняют игровой мир.")
    token_field=LineEdit.new()
    token_field.placeholder_text="Токен локального сервера"
    token_field.secret=true
    token_field.custom_minimum_size.y=44
    token_field.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    connection.add_child(token_field)
    add_hud_label(connection,"Порт сервера")
    port_field=SpinBox.new()
    port_field.min_value=1024
    port_field.max_value=65535
    port_field.value=8765
    port_field.custom_minimum_size.y=44
    connection.add_child(port_field)
    add_button(connection,"Подключиться",connect_preview)
    add_hud_label(connection,"РАЗМЕР ТЕКСТА",true)
    var text_controls:=HBoxContainer.new()
    connection.add_child(text_controls)
    for value in [1.0,1.15,1.3]:
        var scale_value: float=value
        var text_button:=add_button(text_controls,"%d%%"%roundi(value*100.0),func(): set_hud_text_scale(scale_value))
        text_button.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    smooth_motion_button=CheckButton.new()
    smooth_motion_button.text="Плавность"
    smooth_motion_button.button_pressed=true
    smooth_motion_button.custom_minimum_size.y=44
    smooth_motion_button.tooltip_text="Отображение своих машин между полученными клетками. Выключите, чтобы уменьшить движение."
    smooth_motion_button.toggled.connect(func(enabled: bool): set_reduced_motion(not enabled))
    connection.add_child(smooth_motion_button)
    add_button(connection,"К бою",func(): set_hud_tab("orders"))
    order_label=add_hud_label(orders,"")
    order_label.hide()
    mode_buttons["command"]=add_action_button(orders,"Движение / атака",func(): set_mode("command"))
    for kind in ["stop","hold","attack_move","investigate"]:add_tactical_button(orders,kind)
    harvest_button=add_action_button(orders,"Добывать ресурс",func(): set_mode("harvest"))
    mode_buttons["harvest"]=harvest_button
    return_button=add_action_button(orders,"Вернуть груз",set_return_mode)
    return_button.hide()
    mode_buttons["repair"]=add_action_button(orders,"Ремонт рядом · 12",func(): set_mode("repair"))
    contact_label=add_hud_label(orders,"")
    contact_label.modulate=MEMORY
    contact_label.hide()
    cargo_label=add_hud_label(orders,"")
    cargo_label.hide()
    orders.move_child(order_label,orders.get_child_count()-1)
    add_button(orders,"Снять выделение",clear_selection)
    add_hud_label(base_page,"СТРОИТЕЛЬСТВО",true)
    build_buttons["generator"]=add_action_button(base_page,"Энергоблок · 40",func(): set_mode("generator"))
    build_buttons["refinery"]=add_action_button(base_page,"Переработка · 60",func(): set_mode("refinery"))
    build_buttons["factory"]=add_action_button(base_page,"Завод техники · 85",func(): set_mode("factory"))
    add_hud_label(base_page,"ПРОИЗВОДСТВО",true)
    for kind in ["scout","rover","harvester","warden"]:add_train_button(base_page,kind)
    rally_button=add_action_button(base_page,"Точка сбора",set_rally_mode)
    clear_rally_button=add_action_button(base_page,"Сбросить точку",clear_rally)
    rally_button.hide()
    clear_rally_button.hide()
    queue_label=add_hud_label(base_page,"")
    queue_label.hide()
    base_label=add_hud_label(base_page,"")
    base_label.hide()
    chain_label=add_hud_label(base_page,"")
    chain_label.hide()
    add_hud_label(army_page,"СОСТАВЫ ОТРЯДА",true)
    var group_slots:=HBoxContainer.new()
    army_page.add_child(group_slots)
    for slot in range(1,4):add_group_slot_button(group_slots,slot)
    save_group_button=add_button(army_page,"Сохранить группу…",arm_group_save)
    box_selection_button=add_button(army_page,"Выделить рамкой",toggle_touch_box_selection)
    add_button(army_page,"Выбирать по одному / группу",toggle_group)
    add_button(army_page,"Снять выделение",clear_selection)
    selection_help_label=add_hud_label(army_page,"Мышь: рамка, Shift — добавить. 1–3 — вызвать состав, Ctrl+1–3 — сохранить. На телефоне включите рамку кнопкой.")
    control_label=add_hud_label(army_page,"УПРАВЛЕНИЕ / ВРУЧНУЮ",true)
    control_buttons["manual"]=add_action_button(army_page,"Ручное управление",func(): send_action({"action":"control","mode":"manual"}))
    control_buttons["assist"]=add_action_button(army_page,"Помощь свободным машинам",func(): send_action({"action":"control","mode":"assist"}))
    control_buttons["auto"]=add_action_button(army_page,"Полный автопилот",func(): send_action({"action":"control","mode":"auto"}))
    selection_details_label=add_hud_label(overview,"ВЫБЕРИТЕ ПОДРАЗДЕЛЕНИЕ")
    faction_label=add_hud_label(overview,"")
    faction_label.modulate=CYAN
    faction_label.hide()
    world_label=add_hud_label(overview,"")
    world_label.hide()
    minimap=MINIMAP.new()
    overview.add_child(minimap)
    minimap.custom_minimum_size=Vector2(0,180)
    minimap.hide()
    minimap.cell_chosen.connect(focus_map)
    camera_controls=HBoxContainer.new()
    overview.add_child(camera_controls)
    camera_controls.hide()
    add_button(camera_controls,"База",func(): show_world();tactical.reset_view())
    add_button(camera_controls,"Выбор",focus_selected)
    add_button(camera_controls,"+",func(): show_world();tactical.zoom_by(0.8))
    add_button(camera_controls,"−",func(): show_world();tactical.zoom_by(1.25))
    for child in camera_controls.get_children():child.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    add_button(overview,"Переключить 2D / 3D",toggle_view)
    result_details_label=add_hud_label(overview,"")
    result_details_label.modulate=MEMORY
    result_details_label.hide()
    logistics_label=add_hud_label(overview,"")
    logistics_label.hide()
    plan_label=add_hud_label(overview,"")
    plan_label.hide()
    request=HTTPRequest.new()
    request.timeout=3.0
    add_child(request)
    request.request_completed.connect(receive)
    resized.connect(update_hud_layout)
    set_hud_tab("connection")
    update_hud_layout()
    refresh_command_gate()

func add_hud_label(parent: Control, text_value: String, heading: bool=false) -> Label:
    var label:=Label.new()
    label.text=text_value
    label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    label.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    if heading:label.modulate=CYAN
    parent.add_child(label)
    return label

func set_hud_tab(key: String) -> void:
    if not hud_pages.has(key):return
    cancel_world_gestures()
    if key!="connection":hud_previous_tab=key
    hud_tab=key
    for page_key in hud_pages:hud_pages[page_key].visible=page_key==key
    for tab_key in hud_tabs:hud_tabs[tab_key].set_pressed_no_signal(tab_key==key)
    settings_button.text="К бою" if key=="connection" else "Связь"
    hud_scroll.scroll_vertical=0
    update_hud_layout()

func toggle_connection_panel() -> void:
    set_hud_tab(hud_previous_tab if hud_tab=="connection" else "connection")

func set_hud_text_scale(value: float) -> void:
    cancel_world_gestures()
    hud_text_scale=clampf(value,1.0,1.3)
    theme.default_font_size=roundi(15.0*hud_text_scale)
    hud_title.add_theme_font_size_override("font_size",roundi(18.0*hud_text_scale))
    for button in hud_tabs.values():button.add_theme_font_size_override("font_size",roundi(14.0*hud_text_scale))
    for button in group_slot_buttons.values():button.add_theme_font_size_override("font_size",roundi(14.0*hud_text_scale))
    update_hud_layout()
    # Theme propagation invalidates child font caches after this callback.
    # Re-measure the actual font metrics once those changes have reached Labels.
    update_hud_layout.call_deferred()

func set_safe_area_override(area: Rect2) -> void:
    hud_safe_area_override=area
    update_hud_layout()

func hud_device_safe_rect() -> Rect2:
    var bounds:=Rect2(Vector2.ZERO,size)
    if hud_safe_area_override.has_area():
        var clipped:=hud_safe_area_override.intersection(bounds)
        return clipped if clipped.has_area() else bounds
    if OS.has_feature("android") or OS.has_feature("ios"):
        var physical:=Rect2(DisplayServer.get_display_safe_area())
        return HUD_LAYOUT.safe_rect_from_screen(physical,get_screen_transform(),bounds)
    return bounds

func place_hud(control: Control, rectangle: Rect2) -> void:
    control.position=rectangle.position
    control.size=rectangle.size

func hud_line_height(label: Label) -> float:
    return ceil(label.get_theme_font("font").get_height(label.get_theme_font_size("font_size"))+maxi(2,label.get_theme_constant("line_spacing")))

func update_hud_layout() -> void:
    if not is_instance_valid(hud_deck):return
    var area:=hud_device_safe_rect()
    var metrics: Dictionary={"resources":hud_line_height(resources_label)*2.0,"status":hud_line_height(status_label)*2.0,"result":hud_line_height(result_label)}
    var layout: Dictionary=HUD_LAYOUT.rects(area,hud_text_scale,result_label.visible,metrics)
    var next_world: Rect2=layout["world"]
    if next_world!=hud_world_rect or area!=hud_safe_rect:cancel_world_gestures()
    hud_safe_rect=area
    hud_world_rect=next_world
    hud_portrait=bool(layout["portrait"])
    place_hud(hud_header,layout["header"])
    hud_title.position=Vector2(0,4)
    hud_title.size=Vector2(maxf(0.0,hud_header.size.x-100.0),40)
    settings_button.position=Vector2(maxf(0.0,hud_header.size.x-92.0),0)
    settings_button.size=Vector2(92,44)
    place_hud(resources_label,layout["resources"])
    status_label.visible=not result_label.visible
    place_hud(status_label,layout["status"])
    place_hud(result_label,layout["result"])
    place_hud(board,next_world)
    place_hud(tactical,next_world)
    place_hud(hud_deck,layout["deck"])
    var inner_width: float=maxf(0.0,hud_deck.size.x-16.0)
    var selection_height: float=hud_line_height(selection_label)
    var tab_height: float=maxf(44.0,hud_tab_row.get_combined_minimum_size().y)
    selection_label.position=Vector2(8,6)
    selection_label.size=Vector2(inner_width,selection_height)
    hud_tab_row.position=Vector2(8,selection_height+10.0)
    hud_tab_row.size=Vector2(inner_width,tab_height)
    var scroll_top: float=selection_height+tab_height+16.0
    hud_scroll.position=Vector2(8,scroll_top)
    hud_scroll.size=Vector2(inner_width,maxf(0.0,hud_deck.size.y-scroll_top-8.0))
    if is_instance_valid(minimap):
        # The whole navigation surface must be reachable, including its far
        # corners. A fixed 180 px minimum cannot fit a short portrait deck.
        minimap.custom_minimum_size=Vector2(0,minf(180.0,maxf(1.0,hud_scroll.size.y)))
    board.queue_redraw()

func add_button(parent: Control, label_text: String, callback: Callable) -> Button:
    var button := Button.new()
    button.text=label_text
    button.custom_minimum_size.y=44
    button.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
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
    button.pressed.connect(func():
        cancel_world_gestures()
        callback.call())
    parent.add_child(button)
    return button

func add_train_button(parent: Control, kind: String) -> void:
    train_buttons[kind]=add_action_button(parent,"Train "+kind,func(): send_action({"action":"train","factory":chosen,"kind":kind}))

func add_action_button(parent: Control, label_text: String, callback: Callable) -> Button:
    var button := add_button(parent,label_text,callback)
    mutating_buttons.append(button)
    return button

func operation_finished() -> bool:
    if state.get("winner")!=null or state.get("state","active")!="active":return true
    var report: Variant=state.get("result")
    return report is Dictionary and (report.get("winner")!=null or report.get("state","active")!="active")

func result_reason(reason: String) -> String:
    match reason:
        "economic_stalemate":return "У сторон нет боевых подразделений, а оставшихся средств и ресурсов недостаточно для их производства."
        "mutual_destruction":return "Оба штаба уничтожены в одной боевой фазе."
        "hq_destroyed":return "Штаб проигравшей стороны уничтожен."
        "objective_captured":return "Цель операции захвачена и удержана."
        "safety_tick_limit":return "Бой остановлен по предельной длительности. Победитель не определён."
        _:return ""

func refresh_result() -> void:
    result_label.hide()
    result_details_label.hide()
    if not operation_finished():
        update_hud_layout()
        return
    var value: Variant=state.get("result")
    var report: Dictionary=value if value is Dictionary else {}
    var winner: Variant=report.get("winner",state.get("winner"))
    var outcome: String=str(report.get("state",state.get("state","")))
    var heading: String="ОПЕРАЦИЯ ЗАВЕРШЕНА"
    if outcome=="timeout":heading="БОЙ ОСТАНОВЛЕН"
    elif winner=="draw" or outcome=="draw":heading="НИЧЬЯ"
    elif outcome=="won" or winner==state.get("side","human"):heading="ПОБЕДА"
    elif outcome=="lost" or winner!=null:heading="ПОРАЖЕНИЕ"
    var lines := PackedStringArray([heading+" · итог в «Обзоре»"])
    var explanation: String=result_reason(str(report.get("reason","")))
    if not explanation.is_empty():lines.append(explanation)
    if report.has("tick"):lines.append("Завершено на такте %d." % int(report["tick"]))
    if report.has("owner_after"):
        var owner_after: String=str(report["owner_after"]) if report["owner_after"]!=null else "нет владельца"
        lines.append("Владелец после боя: "+owner_after)
        if report.get("owner_before")==report["owner_after"]:lines.append("Владение планетой сохранено.")
    elif state.has("frontier"):
        lines.append("Владелец планеты: "+str(state["frontier"].get("owner","неизвестен")))
    result_label.text="\n".join(lines)
    result_label.tooltip_text=result_label.text
    result_label.show()
    result_details_label.text=result_label.text
    result_details_label.show()
    update_hud_layout()

func refresh_command_gate() -> void:
    var finished: bool=operation_finished()
    var unavailable: bool=finished or not connected or busy or state.is_empty()
    for button in control_buttons.values():button.disabled=unavailable
    for button in mode_buttons.values():
        button.disabled=unavailable or state.get("control_mode","manual")=="auto"
    if finished:
        selected_mode="command"
        for button in mutating_buttons:
            button.disabled=true
            button.tooltip_text="Операция завершена. Доступен просмотр результата и поля боя."
    refresh_selection_input()

func add_tactical_button(parent: Control, kind: String) -> void:
    var names := {"stop":"Стоп","hold":"Удерживать","attack_move":"Двигаться с атакой","investigate":"Проверить район"}
    var button := add_action_button(parent,str(names[kind]),func(): tactical_pressed(kind))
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
    if operation_finished():return "Операция завершена."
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
        "investigate":return "Проверка района"+point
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
        var help := {"stop":"Остановиться и ждать нового приказа.","hold":"Стоять на месте и стрелять в пределах дальности, без преследования.","attack_move":"Двигаться к точке, вести огонь по видимым целям в дальности и продолжать путь.","investigate":"Проверить выбранный район. Огонь только по обнаруженным целям; последнее наблюдение не показывает текущее положение противника."}
        button.tooltip_text=reason if not reason.is_empty() else str(help.get(kind,""))
    order_label.hide()
    if not supported:
        if selected_mode in ["attack_move","investigate"]:selected_mode="command"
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
    cancel_world_gestures()
    var reason: String=tactical_reason(kind)
    if not reason.is_empty():
        status_label.text=reason
        return
    if kind in ["attack_move","investigate"]:
        # This targeting mode retains a selected group; ordinary set_mode
        # clears it for build/harvest/repair, which are single-unit actions.
        selected_mode=kind
        touch_box_select_active=false
        refresh_selection_input()
        status_label.text="Выберите район для проверки или отметку последнего наблюдения." if kind=="investigate" else "Выберите точку движения с атакой."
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
    refresh_selection_input()

func cargo_status(cargo: Dictionary) -> String:
    match str(cargo.get("state","idle")):
        "to_deposit":return "К месторождению"
        "mining":return "Добыча"
        "returning":return "Доставка на переработку"
        "unloading":return "Разгрузка: осталось %d такт." % int(cargo.get("unload_remaining",0))
        "waiting_refinery":return "Ожидание готовой переработки"
        "waiting_route":return "Ожидание свободного пути"
        "waiting_power":return "Ожидание энергии для разгрузки"
        "waiting_queue":
            var position: Variant=cargo.get("queue_position")
            return "Очередь разгрузки: %d / %d" % [int(position) if position!=null else 0,int(cargo.get("queue_length",0))]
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
        if cargo.get("queue_position")!=null and str(cargo.get("state",""))!="waiting_queue":
            cargo_label.text+="\nМесто в очереди: %d / %d" % [int(cargo["queue_position"]),int(cargo.get("queue_length",0))]
        cargo_label.show()
        var can_order: bool=state.get("control_mode","manual")!="auto" and not operation_finished()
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
    var active: bool=state.get("control_mode","manual")=="auto" and not operation_finished()
    plan_label.text="ПЛАН АВТОПИЛОТА"+("" if active else " · пауза")
    plan_label.text+="\n%s\nЦена: %d · на счету: %d" % [catalogue_name(unit_kind),price,funds]
    if funds<price:plan_label.text+="\nНужно ещё: %d" % (price-funds)
    else:plan_label.text+="\nСредств на покупку хватает"
    plan_label.text+="\n"+production_reason(str(plan.get("reason","")))+"\nПлан не списывает кредиты."
    plan_label.show()

func rally_reason() -> String:
    if catalogue_entry("factory_commands","rally").is_empty():return "Точка сбора недоступна в этой операции."
    if not connected:return "Подключитесь к бою."
    if busy:return "Дождитесь ответа сервера."
    if operation_finished():return "Операция завершена."
    if state.get("control_mode","manual")=="auto":return "Включите ручное управление или помощь."
    var selected := entity_for(chosen)
    if group_mode or selected.get("side","")!=state.get("side","human") or selected.get("kind","")!="factory":
        return "Выберите свой завод техники."
    if not bool(selected.get("is_ready",false)):return "Завод ещё строится."
    return ""

func refresh_base() -> void:
    base_label.hide()
    var supported: bool=not catalogue_entry("factory_commands","rally").is_empty()
    rally_button.visible=supported
    clear_rally_button.visible=supported
    if not supported:
        if selected_mode=="rally":selected_mode="command"
        return
    var reason: String=rally_reason()
    var selected := entity_for(chosen)
    rally_button.disabled=not reason.is_empty()
    clear_rally_button.disabled=not reason.is_empty() or selected.get("rally")==null
    rally_button.tooltip_text=reason if not reason.is_empty() else "Выберите клетку для будущей техники. Уже выпущенные подразделения сохранят свои приказы."
    clear_rally_button.tooltip_text=reason if not reason.is_empty() else "Новая техника будет ждать приказа у выхода."
    if group_mode or selected.get("side","")!=state.get("side","human"):return
    if selected.get("kind","")=="factory" and selected.has("production_state"):
        var production: Dictionary=selected["production_state"]
        var point: Variant=selected.get("rally")
        base_label.text="ТОЧКА СБОРА"
        base_label.text+="\n%d, %d · для новой техники" % [int(point[0]),int(point[1])] if point is Array else "\nНе задана · техника ждёт у выхода"
        if bool(production.get("blocked_exit",false)):
            base_label.text+="\nВыход занят: готовая техника ожидает"
        else:
            base_label.text+="\nСвободных выходов: %d" % production.get("exit_cells",[]).size()
        base_label.show()
    elif selected.get("kind","")=="refinery" and selected.has("service"):
        var service: Dictionary=selected["service"]
        var head: Variant=service.get("head")
        base_label.text="РАЗГРУЗКА · мест: %d\nВ очереди: %d" % [int(service.get("slots",1)),service.get("queue",[]).size()]
        if head!=null:
            var carrier := entity_for(str(head))
            var position: Array=carrier.get("pos",[])
            base_label.text+="\nПервый: "+catalogue_name(str(carrier.get("kind","harvester")))
            if position.size()==2:base_label.text+=" (%d, %d)" % [int(position[0]),int(position[1])]
            var remaining: int=int(service.get("unload_remaining",0))
            base_label.text+="\nОсталось: %d такт." % remaining if remaining>0 else "\nОжидает начала разгрузки"
        else:base_label.text+="\nРазгрузка свободна"
        base_label.text+="\nПитание есть" if bool(service.get("powered",false)) else "\nОжидание энергии"
        base_label.show()

func set_rally_mode() -> void:
    cancel_world_gestures()
    var reason: String=rally_reason()
    if not reason.is_empty():
        status_label.text=reason
        return
    selected_mode="rally"
    touch_box_select_active=false
    refresh_selection_input()
    status_label.text="Выберите точку сбора для будущей техники."

func clear_rally() -> void:
    if entity_for(chosen).get("rally")==null:return
    issue_rally(null)

func issue_rally(target: Variant) -> void:
    var reason: String=rally_reason()
    if not reason.is_empty():
        status_label.text=reason
        return
    send_action({"action":"command","unit":chosen,"kind":"rally","target":target})
    if busy:selected_mode="command"
    refresh_selection_input()

func set_return_mode() -> void:
    cancel_world_gestures()
    if operation_finished():
        status_label.text="Операция завершена."
        return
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
        if not entity_contains(entity,cell):continue
        if entity.get("side","")!=state.get("side","human") or entity.get("kind","")!="refinery":
            status_label.text="Для разгрузки выберите свою переработку."
            return
        if not bool(entity.get("is_ready",false)):
            status_label.text="Переработка ещё строится."
            return
        send_action({"action":"command","unit":chosen,"kind":"return","target":entity["id"]})
        if busy:selected_mode="command"
        refresh_selection_input()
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
    if operation_finished() and "operation_finished" not in reasons:reasons.append("operation_finished")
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
            button.disabled=operation_finished()
            button.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
            button.tooltip_text=""
        for kind in train_buttons:
            var button: Button=train_buttons[kind]
            button.text="Train "+kind
            button.disabled=operation_finished()
            button.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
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
    # Even an identical endpoint/map may be a new server session with reused IDs.
    connection_generation+=1
    reset_army_selection()
    connected=true
    poll()

func toggle_view() -> void:
    cancel_board_gestures()
    tactical.cancel_gestures()
    tactical.visible=not tactical.visible
    board.visible=not tactical.visible
    if tactical.visible:tactical.sync(state,chosen,selected_group)

func show_world() -> void:
    tactical.show()
    board.hide()
    tactical.sync(state,chosen,selected_group)

func focus_map(cell: Vector2i) -> void:
    # Navigating must invalidate a pending field tap, while preserving the
    # minimap's own continuous drag.
    cancel_board_gestures()
    tactical.cancel_gestures()
    show_world()
    tactical.focus_on_cell(cell)

func focus_selected() -> void:
    var selected: Dictionary=entity_for(chosen)
    if selected.is_empty() and not selected_group.is_empty():selected=entity_for(selected_group[0])
    if selected.is_empty():return
    var point: Array=selected.get("pos",[0,0])
    focus_map(Vector2i(int(point[0]),int(point[1])))

func refresh_world() -> void:
    var surface: Variant=state.get("surface")
    var available: bool=surface is Dictionary
    faction_label.visible=available
    world_label.visible=available
    camera_controls.visible=available
    chain_label.visible=available
    if not available:
        minimap.hide()
        initialized_world=""
        return
    var faction: Dictionary=state.get("faction",{})
    faction_label.text=str(faction.get("name",""))
    faction_label.tooltip_text=str(faction.get("doctrine",""))+"\n"+str(faction.get("tradeoff",""))
    var names := {"earthlike_valley":"Землеподобная долина","desert_badlands":"Пустынное нагорье",
        "volcanic_caldera":"Вулканическая кальдера","ice_shelf":"Ледяной шельф",
        "ocean_platform":"Океанические платформы","lunar_crater":"Лунные кратеры","training_ground":"Учебное поле"}
    var profile: String=str(surface.get("profile_id",""))
    var count: int=int(state.get("size",24))
    world_label.text="%s · %d × %d\nWASD / стрелки · колесо: масштаб" % [str(names.get(profile,profile)),count,count]
    var identity: String=str(surface.get("digest",""))
    if identity!=initialized_world:
        initialized_world=identity
        show_world()
    var completed: Array=state.get("catalogue",{}).get("completed_buildings",[])
    var steps := PackedStringArray()
    for role in ["hq","generator","refinery","factory"]:
        steps.append(("✓ " if role in completed else "○ ")+catalogue_name(role))
    chain_label.text="РАЗВИТИЕ БАЗЫ\n"+"\n↓\n".join(steps)
    chain_label.tooltip_text="Готовый энергоблок открывает переработку; готовая переработка открывает завод. Добытчик доставляет руду; питание необходимо для производства и разгрузки."
    minimap.sync(state,tactical.camera_bounds())

func set_mode(mode: String) -> void:
    cancel_world_gestures()
    if operation_finished():
        status_label.text="Операция завершена. Доступен просмотр поля боя."
        return
    selected_mode=mode
    touch_box_select_active=false
    refresh_selection_input()
    if mode!="command":
        group_mode=false
        selected_group.clear()
        refresh_selection()
    status_label.text="Command: "+mode+" — select a tile."
    if mode in ["generator","refinery","factory"] and catalogue_entry("buildings",mode).has("footprint"):
        var dimensions := footprint_for(catalogue_entry("buildings",mode))
        status_label.text="%s · размер %d × %d. Выберите место. Размещение проверяется при строительстве." % [catalogue_name(mode),dimensions.x,dimensions.y]
    board.queue_redraw()

func send(method: int, endpoint: String, payload: Dictionary = {}) -> void:
    if busy or not connected:return
    if method==HTTPClient.METHOD_POST and operation_finished():
        status_label.text="Операция завершена."
        return
    busy=true
    refresh_tactical_orders()
    refresh_base()
    refresh_command_gate()
    is_action=method==HTTPClient.METHOD_POST
    var headers := PackedStringArray(["X-Preview-Token: "+token_field.text,"Content-Type: application/json"])
    var url := "http://127.0.0.1:%d%s" % [int(port_field.value),endpoint]
    var err := request.request(url,headers,method,JSON.stringify(payload) if is_action else "")
    if err!=OK:
        busy=false
        connected=false
        status_label.text="Connection failed: "+str(err)
        refresh_tactical_orders()
        refresh_base()
        refresh_command_gate()

func poll() -> void:
    send(HTTPClient.METHOD_GET,"/state")

func send_action(payload: Dictionary) -> void:
    if operation_finished():
        status_label.text="Операция завершена. Доступен просмотр результата и поля боя."
        return
    if not connected or busy:
        status_label.text="Дождитесь ответа сервера." if busy else "Подключитесь к бою."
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
        refresh_base()
        refresh_command_gate()
        return
    if response_code!=200:
        if response_code==403:connected=false
        status_label.text=str(parsed.get("error","Request rejected"))
        refresh_tactical_orders()
        refresh_base()
        refresh_command_gate()
        return
    var first_snapshot: bool=state.is_empty()
    state=parsed
    if first_snapshot and hud_tab=="connection":set_hud_tab("orders")
    var control_names: Dictionary={"manual":"ВРУЧНУЮ","assist":"ПОМОЩЬ","auto":"АВТОПИЛОТ"}
    control_label.text="УПРАВЛЕНИЕ / "+str(control_names.get(state.get("control_mode","manual"),"ВРУЧНУЮ"))
    var energy: Array=state.get("energy",[0,0])
    var resource: String=str(state.get("catalogue",{}).get("resource","ORE")).to_upper()
    resources_label.text="Ресурс: %s · Энергия: %s/%s · Такт: %s" % [state.get("credits",0),energy[1],energy[0],state.get("tick",0)]
    resources_label.tooltip_text=resource+" · "+str(state.get("biome","training")).replace("_"," ")
    if is_action:status_label.text="Command accepted."
    if state.has("frontier"):
        var frontier: Dictionary=state["frontier"]
        var outcome: String=str(state.get("state","active"))
        if outcome!="active":
            status_label.text="ОПЕРАЦИЯ / НИЧЬЯ · ВЛАДЕЛЕЦ ПЛАНЕТЫ: "+str(frontier.get("owner","unknown")) if outcome=="draw" else "OPERATION / "+outcome.to_upper()+" · PLANET OWNER: "+str(frontier.get("owner","unknown"))
    elif state.get("winner")!=null:
        status_label.text="ОПЕРАЦИЯ ЗАВЕРШЕНА / НИЧЬЯ" if state["winner"]=="draw" else "OPERATION COMPLETE / "+str(state["winner"]).to_upper()
    sanitize_army_selection()
    update_selection_label()
    refresh_catalogue()
    refresh_logistics()
    refresh_tactical_orders()
    refresh_base()
    refresh_contacts()
    refresh_result()
    refresh_command_gate()
    board.queue_redraw()
    if tactical.visible:tactical.sync(state,chosen,selected_group)
    refresh_world()
    refresh_order_feedback()

func _process(delta: float) -> void:
    hud_safe_poll-=delta
    if hud_safe_poll<=0.0:
        hud_safe_poll=0.5
        if hud_device_safe_rect()!=hud_safe_rect:update_hud_layout()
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

func stale_contacts() -> Array[Dictionary]:
    var result: Array[Dictionary]=[]
    if int(state.get("ruleset",1))<8:return result
    for value in state.get("contacts",[]):
        if value is Dictionary and entity_for(str(value.get("id",""))).is_empty():
            result.append(value)
    return result

func contact_for(id_value: String) -> Dictionary:
    for contact in stale_contacts():
        if str(contact.get("id",""))==id_value:return contact
    return {}

func contact_age_text(contact: Dictionary) -> String:
    return "%d такт. назад" % maxi(0,int(contact.get("age_ticks",0)))

func refresh_contacts() -> void:
    var contacts := stale_contacts()
    contact_label.hide()
    if contacts.is_empty():
        inspected_contact=""
        return
    var contact := contact_for(inspected_contact)
    if contact.is_empty():inspected_contact=""
    if contact.is_empty():
        contact_label.text="ПОСЛЕДНИЕ НАБЛЮДЕНИЯ / %d\nЯнтарные метки: текущее положение неизвестно." % contacts.size()
    else:
        var point: Array=contact.get("pos",[0,0])
        contact_label.text="ПОСЛЕДНЕЕ НАБЛЮДЕНИЕ\n%s · %d, %d\n%s\nТекущее положение неизвестно." % [catalogue_name(str(contact.get("kind","unit"))),int(point[0]),int(point[1]),contact_age_text(contact)]
    contact_label.show()

func footprint_for(info: Dictionary) -> Vector2i:
    var dimensions: Array=info.get("footprint",[1,1])
    if dimensions.size()!=2:return Vector2i.ONE
    return Vector2i(clampi(int(dimensions[0]),1,64),clampi(int(dimensions[1]),1,64))

func entity_contains(info: Dictionary, cell: Vector2i) -> bool:
    var position: Array=info.get("pos",[])
    if position.size()!=2:return false
    var origin := Vector2i(int(position[0]),int(position[1]))
    return Rect2i(origin,footprint_for(info)).has_point(cell)

func entity_rect(info: Dictionary) -> Rect2:
    var position: Array=info.get("pos",[0,0])
    return Rect2(offset()+Vector2(float(position[0]),float(position[1]))*cell_size(),Vector2(footprint_for(info))*cell_size())

func placement_rect() -> Rect2:
    if hover_cell.x<0 or selected_mode not in ["generator","refinery","factory"]:return Rect2()
    var entry := catalogue_entry("buildings",selected_mode)
    if not entry.has("footprint"):return Rect2()
    return Rect2(offset()+Vector2(hover_cell)*cell_size(),Vector2(footprint_for(entry))*cell_size())

func objective_tile_rects(section: String) -> Array[Rect2]:
    var rectangles: Array[Rect2]=[]
    if int(state.get("ruleset",1))<6:return rectangles
    for point in state.get(section,[]):
        if point is Array and point.size()==2:
            rectangles.append(Rect2(offset()+Vector2(float(point[0]),float(point[1]))*cell_size(),Vector2.ONE*cell_size()))
    return rectangles

func objective_center() -> Vector2:
    var rectangles := objective_tile_rects("objective_cells")
    if rectangles.is_empty():return cell_center(state.get("objective",[0,0]))
    var center := Vector2.ZERO
    for rectangle in rectangles:center+=rectangle.get_center()
    return center/float(rectangles.size())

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
    if state.has("surface") and is_instance_valid(minimap) and minimap.terrain_texture!=null:
        board.draw_texture_rect(minimap.terrain_texture,Rect2(o,Vector2.ONE*s*n),false)
    else:
        for p in state.get("blocked",[]):board.draw_rect(Rect2(cell_center(p)-Vector2.ONE*s*0.46,Vector2.ONE*s*0.92),rock)
    if n<=64:
        for i in range(n+1):
            board.draw_line(o+Vector2(i*s,0),o+Vector2(i*s,n*s),Color(0.11,0.19,0.26),1)
            board.draw_line(o+Vector2(0,i*s),o+Vector2(n*s,i*s),Color(0.11,0.19,0.26),1)
    for p in state.get("deposits",[]):board.draw_circle(cell_center(p),s*0.27,Color(0.8,0.65,0.29))
    for rectangle in objective_tile_rects("capture_cells"):
        board.draw_rect(rectangle,Color(CYAN,0.10))
        board.draw_rect(rectangle,Color(CYAN,0.35),false,1)
    for rectangle in objective_tile_rects("objective_cells"):
        board.draw_rect(rectangle,Color(CYAN,0.17))
        board.draw_rect(rectangle,Color(CYAN,0.70),false,1.5)
    if state.has("objective"):
        var center := objective_center()
        board.draw_circle(center,s*0.82,CYAN,false,2)
        board.draw_arc(center,s*0.98,0.0,TAU*float(state.get("capture",0))/15.0,24,CYAN,3)
    for contact in stale_contacts():
        # Memory is a map annotation, never a live entity or an HP estimate.
        var rectangle := entity_rect(contact).grow(-s*0.10)
        board.draw_rect(rectangle,MEMORY,false,1.5)
        var center := rectangle.get_center()
        var radius := s*0.15
        board.draw_line(center-Vector2(radius,radius),center+Vector2(radius,radius),MEMORY,1.5)
        board.draw_line(center+Vector2(radius,-radius),center+Vector2(-radius,radius),MEMORY,1.5)
        board.draw_string(ThemeDB.fallback_font,rectangle.position+Vector2(0,-3),contact_age_text(contact),HORIZONTAL_ALIGNMENT_LEFT,-1,11,MEMORY)
    for order in ORDER_FEEDBACK.describe(state,tactical_ids()):
        var start := cell_center(order["pos"])
        var destination := cell_center(order["target"])
        var kind: String=str(order["kind"])
        var tint: Color=MEMORY if kind=="investigate" else (ENEMY if kind in ["attack","attack_move"] else CYAN)
        var distance: float=start.distance_to(destination)
        if distance>1.0:
            var count: int=clampi(int(ceil(distance/9.0)),1,48)
            for index in range(count):
                var a: float=float(index)/float(count)
                var b: float=minf(1.0,a+0.55/float(count))
                board.draw_line(start.lerp(destination,a),start.lerp(destination,b),tint,1.5)
        var radius: float=maxf(3.0,s*0.24)
        board.draw_rect(Rect2(destination-Vector2.ONE*radius,Vector2.ONE*radius*2.0),tint,false,1.5)
    for e in state.get("entities",[]):
        var rectangle := entity_rect(e)
        var c := rectangle.get_center()
        var team := CYAN if e["side"]==state.get("side","human") else ENEMY
        var building: bool = e["kind"] in ["hq","generator","refinery","factory"]
        if building:
            board.draw_rect(rectangle.grow(-s*0.11),team)
            board.draw_rect(rectangle.grow(-s*0.22),BACK)
        else:
            board.draw_circle(c,s*0.32,team)
        var hp_ratio := clampf(float(e.get("hp",0))/maxf(1.0,float(e.get("max_hp",1))),0.0,1.0)
        var bar_origin := rectangle.position+Vector2(s*0.11,s*0.03)
        var bar_width: float=rectangle.size.x-s*0.22
        board.draw_rect(Rect2(bar_origin,Vector2(bar_width,maxf(2.0,s*0.09))),BACK)
        board.draw_rect(Rect2(bar_origin,Vector2(bar_width*hp_ratio,maxf(2.0,s*0.09))),team)
        if e["id"]==chosen or e["id"] in selected_group:board.draw_rect(rectangle.grow(-s*0.02),Color.WHITE,false,2)
        if e["id"]==chosen and e.get("side","")==state.get("side","human") and e.get("rally") is Array:
            var rally_point := cell_center(e["rally"])
            board.draw_line(c,rally_point,CYAN,1.5)
            board.draw_circle(rally_point,s*0.31,CYAN,false,2)
            board.draw_line(rally_point-Vector2(s*0.2,0),rally_point+Vector2(s*0.2,0),CYAN,2)
            board.draw_line(rally_point-Vector2(0,s*0.2),rally_point+Vector2(0,s*0.2),CYAN,2)
    var placement := placement_rect()
    if placement.has_area():
        board.draw_rect(placement,Color(CYAN,0.12))
        board.draw_rect(placement.grow(-s*0.02),Color(CYAN,0.72),false,2)
    var box_active: bool=board_mouse_down or (not board_touch_ids.is_empty() and touch_box_select_active and not board_multi_touch)
    if box_active and board_pointer_moved and selected_mode=="command":
        var rectangle := board_selection_rect()
        board.draw_rect(rectangle,Color(CYAN,0.10))
        board.draw_rect(rectangle,CYAN,false,1.5)

func cancel_board_gestures() -> void:
    board_mouse_down=false
    board_touch_ids.clear()
    board_primary_touch=-1
    board_multi_touch=false
    board_pointer_moved=false
    if is_instance_valid(board):board.queue_redraw()

func cancel_world_gestures() -> void:
    cancel_board_gestures()
    if is_instance_valid(tactical):tactical.cancel_gestures()
    if is_instance_valid(minimap) and minimap.has_method("cancel_gestures"):minimap.cancel_gestures()

func _input(event: InputEvent) -> void:
    # Observe all real touches before GUI routing, without consuming them.
    # A second finger over a HUD button must also suppress a pending field tap.
    if not event is InputEventScreenTouch or event.device==InputEvent.DEVICE_ID_EMULATION or event.index<0:return
    if event.pressed and not event.canceled:screen_touch_ids[event.index]=true
    else:screen_touch_ids.erase(event.index)
    if is_instance_valid(tactical):tactical.external_touch_count=screen_touch_ids.size()
    if is_instance_valid(minimap):minimap.external_touch_count=screen_touch_ids.size()
    if screen_touch_ids.size()>1:
        board_multi_touch=true
        board_pointer_moved=true
        if is_instance_valid(tactical):tactical.suppress_pointer_tap()
        if is_instance_valid(minimap):minimap.suppress_pointer_tap()

func set_reduced_motion(enabled: bool) -> void:
    cancel_world_gestures()
    if is_instance_valid(tactical):
        tactical.motion.reduced_motion=enabled
        tactical.motion.advance(0.0,tactical.nodes)
        tactical.follow_selection_markers()
    if is_instance_valid(smooth_motion_button):smooth_motion_button.set_pressed_no_signal(not enabled)

func refresh_order_feedback() -> void:
    if is_instance_valid(minimap):
        minimap.selected_ids.assign(tactical_ids())
        minimap.queue_redraw()

func board_selection_rect() -> Rect2:
    return Rect2(board_pointer_start,board_pointer_position-board_pointer_start).abs()

func board_mobile_ids_in_rect(rectangle: Rect2) -> Array[String]:
    var ordered: Array[Dictionary]=[]
    var center: Vector2=rectangle.get_center()
    for entity in state.get("entities",[]):
        var id_value: String=str(entity.get("id",""))
        if not army_selection.own_mobile.has(id_value):continue
        var point: Vector2=entity_rect(entity).get_center()
        if rectangle.has_point(point):ordered.append({"id":id_value,"distance":point.distance_squared_to(center)})
    ordered.sort_custom(func(a: Dictionary,b: Dictionary):
        return a["id"]<b["id"] if is_equal_approx(a["distance"],b["distance"]) else a["distance"]<b["distance"])
    var ids: Array[String]=[]
    for item in ordered:ids.append(item["id"])
    return ids

func finish_board_pointer(point: Vector2, allow_box: bool, additive: bool) -> void:
    if state.is_empty():return
    board_pointer_position=point
    if point.distance_to(board_pointer_start)>=SELECTION_DRAG_THRESHOLD:board_pointer_moved=true
    if board_pointer_moved:
        if allow_box and selected_mode=="command":
            apply_box_selection(board_mobile_ids_in_rect(board_selection_rect()),additive)
    elif Rect2(Vector2.ZERO,board.size).has_point(point):
        var cell := Vector2i(((point-offset())/cell_size()).floor())
        handle_cell(cell)

func board_input(event: InputEvent) -> void:
    if state.is_empty():return
    if (event is InputEventMouse or event is InputEventScreenTouch or event is InputEventScreenDrag) and event.device==InputEvent.DEVICE_ID_EMULATION:
        board.accept_event()
        return
    if event is InputEventMouseMotion:
        var hovered := Vector2i(((event.position-offset())/cell_size()).floor())
        var n: int=int(state.get("size",24))
        hover_cell=hovered if Rect2i(Vector2i.ZERO,Vector2i(n,n)).has_point(hovered) else Vector2i(-1,-1)
        if board_mouse_down:
            board_pointer_position=event.position
            if event.position.distance_to(board_pointer_start)>=SELECTION_DRAG_THRESHOLD:board_pointer_moved=true
            board.accept_event()
        board.queue_redraw()
        return
    if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT:
        if event.pressed:
            if not board_touch_ids.is_empty() or not event.position.is_finite() or not Rect2(Vector2.ZERO,board.size).has_point(event.position):return
            board_mouse_down=true
            board_pointer_start=event.position
            board_pointer_position=event.position
            board_pointer_moved=false
            board_pointer_additive=event.shift_pressed
        elif board_mouse_down:
            finish_board_pointer(event.position,true,board_pointer_additive)
            board_mouse_down=false
            board_pointer_moved=false
            board.queue_redraw()
        board.accept_event()
        return
    if event is InputEventScreenTouch:
        if event.canceled:
            if board_touch_ids.has(event.index):
                board_multi_touch=true
                board_touch_ids.erase(event.index)
                if board_touch_ids.is_empty():cancel_board_gestures()
            board.accept_event()
            return
        if event.pressed:
            if event.index<0 or not event.position.is_finite() or not Rect2(Vector2.ZERO,board.size).has_point(event.position):return
            if board_touch_ids.has(event.index):return
            board_touch_ids[event.index]=event.position
            board_mouse_down=false
            if board_touch_ids.size()==1:
                board_primary_touch=event.index
                board_multi_touch=screen_touch_ids.size()>1
                board_pointer_start=event.position
                board_pointer_position=event.position
                board_pointer_moved=board_multi_touch
                board_pointer_additive=false
            else:
                board_multi_touch=true
        else:
            if not board_touch_ids.has(event.index):return
            if event.canceled:board_multi_touch=true
            var primary: bool=event.index==board_primary_touch
            board_touch_ids.erase(event.index)
            if board_touch_ids.is_empty():
                if primary and not board_multi_touch and not event.canceled:
                    finish_board_pointer(event.position,touch_box_select_active,false)
                cancel_board_gestures()
        board.accept_event()
        return
    if event is InputEventScreenDrag and board_touch_ids.has(event.index):
        board_touch_ids[event.index]=event.position
        if event.index==board_primary_touch and not board_multi_touch:
            board_pointer_position=event.position
            if event.position.distance_to(board_pointer_start)>=SELECTION_DRAG_THRESHOLD:board_pointer_moved=true
            board.queue_redraw()
        board.accept_event()

func selection_scope() -> String:
    return "127.0.0.1:%d/session:%d" % [int(port_field.value),connection_generation]

func sanitize_army_selection() -> void:
    var changed: bool=army_selection.sync(state,selection_scope())
    if changed:
        chosen=""
        selected_group.clear()
        inspected_contact=""
        selected_mode="command"
        touch_box_select_active=false
        save_group_armed=false
        cancel_board_gestures()
        tactical.reset_presentation()
    selected_group.assign(army_selection.valid_ids(selected_group))
    if not chosen.is_empty() and not army_selection.own_entities.has(chosen):chosen=""

func reset_army_selection() -> void:
    army_selection.clear()
    chosen=""
    selected_group.clear()
    inspected_contact=""
    group_mode=false
    selected_mode="command"
    touch_box_select_active=false
    save_group_armed=false
    cancel_board_gestures()
    if is_instance_valid(tactical):tactical.reset_presentation()
    if is_instance_valid(selection_label):refresh_selection()

func apply_box_selection(ids: Array, additive: bool=false) -> void:
    sanitize_army_selection()
    var previous: Array=selected_group.duplicate() if group_mode else [chosen]
    var result: Dictionary=army_selection.choose(ids,previous,additive)
    selected_group.assign(result["ids"])
    chosen=""
    group_mode=true
    selected_mode="command"
    inspected_contact=""
    refresh_selection()
    var count: int=int(result["eligible_count"])
    if bool(result["truncated"]):
        status_label.text="В рамке %d своих подразделений. Выбрано ближайших %d; остальные не получат приказ. Сохраните ещё одну группу." % [count,MAX_GROUP]
    else:
        status_label.text="Выделено %d / %d. Выберите цель или сохраните группу." % [selected_group.size(),MAX_GROUP]

func add_group_slot_button(parent: Control, slot: int) -> void:
    var button := add_button(parent,army_selection.slot_name(slot),func(): activate_army_group(slot))
    button.size_flags_horizontal=Control.SIZE_EXPAND_FILL
    button.add_theme_font_size_override("font_size",14)
    group_slot_buttons[slot]=button

func arm_group_save() -> void:
    sanitize_army_selection()
    var ids: Array=selected_group if group_mode else [chosen]
    if army_selection.valid_ids(ids).is_empty():
        status_label.text="Выберите свои мобильные подразделения для сохранения группы."
        return
    save_group_armed=not save_group_armed
    refresh_group_slots()
    status_label.text="Выберите Альфа, Бета или Гамма для сохранения состава." if save_group_armed else "Сохранение группы отменено."

func activate_army_group(slot: int) -> void:
    if save_group_armed:save_army_group(slot)
    else:recall_army_group(slot)

func save_army_group(slot: int) -> bool:
    sanitize_army_selection()
    var ids: Array=selected_group if group_mode else [chosen]
    var saved: bool=army_selection.save_slot(slot,ids)
    save_group_armed=false
    refresh_group_slots()
    status_label.text="%s: сохранено %d подразделений." % [army_selection.slot_name(slot),army_selection.recall_slot(slot).size()] if saved else "Выберите свои подразделения; пустая группа не перезаписывает сохранённую."
    return saved

func recall_army_group(slot: int) -> void:
    cancel_world_gestures()
    sanitize_army_selection()
    var ids: Array[String]=army_selection.recall_slot(slot)
    if ids.is_empty():
        refresh_group_slots()
        status_label.text="%s: нет доступных подразделений. Выделите отряд и сохраните его в эту группу." % army_selection.slot_name(slot)
        return
    selected_group.assign(ids)
    chosen=""
    group_mode=true
    selected_mode="command"
    touch_box_select_active=false
    inspected_contact=""
    refresh_selection()
    status_label.text="%s · %d / %d. Приказы группе ещё не отданы." % [army_selection.slot_name(slot),ids.size(),MAX_GROUP]

func refresh_group_slots() -> void:
    for slot in group_slot_buttons:
        var button: Button=group_slot_buttons[slot]
        var ids: Array=army_selection.recall_slot(slot)
        button.text="%s · %d" % [army_selection.slot_name(slot),ids.size()]
        button.tooltip_text=("Сохранить текущий состав" if save_group_armed else "Выбрать сохранённый состав")+" · "+str(slot)
        button.modulate=MEMORY if save_group_armed else Color.WHITE
    if is_instance_valid(save_group_button):save_group_button.text="Выберите слот · отменить" if save_group_armed else "Сохранить группу…"

func toggle_touch_box_selection() -> void:
    touch_box_select_active=not touch_box_select_active
    selected_mode="command"
    cancel_board_gestures()
    tactical.cancel_gestures()
    refresh_selection_input()
    status_label.text="Протяните рамку вокруг своих подразделений. Касание выбирает, приказы отключены. Нажмите «Рамка включена» для завершения." if touch_box_select_active else "Рамка выключена. Касание снова выбирает подразделение или отдаёт приказ."

func refresh_selection_input() -> void:
    if not is_instance_valid(tactical):return
    var permitted: bool=selected_mode=="command"
    tactical.drag_selection_allowed=permitted
    tactical.touch_box_select_enabled=touch_box_select_active and permitted
    if is_instance_valid(box_selection_button):
        box_selection_button.text="Рамка включена · завершить" if touch_box_select_active and permitted else "Выделить рамкой"
        box_selection_button.modulate=CYAN if touch_box_select_active and permitted else Color.WHITE

func _unhandled_key_input(event: InputEvent) -> void:
    if not event is InputEventKey or not event.pressed or event.echo:return
    var focused: Control=get_viewport().gui_get_focus_owner()
    if focused is LineEdit or focused is TextEdit:return
    var code: int=event.keycode if event.keycode!=0 else event.physical_keycode
    if code < KEY_1 or code > KEY_3:return
    if event.alt_pressed or event.meta_pressed:return
    var slot: int=code-KEY_1+1
    if event.ctrl_pressed:save_army_group(slot)
    else:recall_army_group(slot)
    get_viewport().set_input_as_handled()

func _notification(what: int) -> void:
    if what in [NOTIFICATION_APPLICATION_FOCUS_OUT,NOTIFICATION_WM_WINDOW_FOCUS_OUT,NOTIFICATION_EXIT_TREE]:
        screen_touch_ids.clear()
        if is_instance_valid(tactical):tactical.external_touch_count=0
        if is_instance_valid(minimap):minimap.external_touch_count=0
        cancel_world_gestures()

func update_selection_label() -> void:
    queue_label.hide()
    refresh_group_slots()
    selection_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    if group_mode:
        selection_label.text="ОТРЯД / %d из %d" % [selected_group.size(),MAX_GROUP]
    else:
        var selected := entity_for(chosen)
        if selected.is_empty():
            selection_label.text="ВЫБЕРИТЕ ПОДРАЗДЕЛЕНИЕ"
        else:
            selection_label.text="%s  %s/%s HP" % [str(selected.get("name",selected.get("kind","unit"))),selected.get("hp",0),selected.get("max_hp",0)]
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
            if selected.get("side","")==state.get("side","human") and selected.get("kind","") in MOBILE_UNITS:
                var traffic: Dictionary=selected.get("traffic",{})
                var waiting_ticks := maxi(0,int(traffic.get("waiting_ticks",0)))
                if bool(traffic.get("waiting",false)) and waiting_ticks>0:
                    selection_label.text+="\nОжидает прохода: %d такт." % waiting_ticks

    selection_label.tooltip_text=selection_label.text
    selection_details_label.text=selection_label.text

func refresh_selection() -> void:
    sanitize_army_selection()
    update_selection_label()
    refresh_catalogue()
    refresh_logistics()
    refresh_tactical_orders()
    refresh_base()
    refresh_contacts()
    refresh_command_gate()
    board.queue_redraw()
    if tactical.visible:tactical.sync(state,chosen,selected_group)
    refresh_order_feedback()

func clear_selection() -> void:
    cancel_world_gestures()
    chosen=""
    inspected_contact=""
    selected_group.clear()
    refresh_selection()

func toggle_group() -> void:
    group_mode=not group_mode
    selected_mode="command"
    touch_box_select_active=false
    clear_selection()
    status_label.text="Group selection: tap up to 8 units, then destination or enemy." if group_mode else "Single-unit selection."

func handle_cell(c: Vector2i) -> void:
    if state.is_empty():return
    # A read-only poll must not discard local selection. Every mutating path
    # still passes through send_action or a command reason that gates busy.
    if busy and is_action:
        status_label.text="Дождитесь ответа сервера."
        return
    sanitize_army_selection()
    var finished: bool=operation_finished()
    if finished:selected_mode="command"
    var n := int(state.get("size",24))
    if c.x<0 or c.y<0 or c.x>=n or c.y>=n:return
    var pos := [c.x,c.y]
    if touch_box_select_active and selected_mode=="command":
        var ids: Array[String]=[]
        for entity in state.get("entities",[]):
            if entity_contains(entity,c) and army_selection.own_mobile.has(str(entity.get("id",""))):
                ids.append(str(entity["id"]))
        apply_box_selection(ids,false)
        return
    if selected_mode=="rally":
        issue_rally(pos)
        return
    if selected_mode in ["attack_move","investigate"]:
        for blocked in state.get("blocked",[]):
            if Vector2i(int(blocked[0]),int(blocked[1]))==c:
                status_label.text="Выберите проходимую клетку."
                return
        issue_tactical_order(selected_mode,pos)
        return
    if selected_mode=="return":
        return_to_cell(c)
        return
    if selected_mode in ["generator","refinery","factory"]:
        send_action({"action":"build","kind":selected_mode,"pos":pos})
        return
    for e in state.get("entities",[]):
        if entity_contains(e,c):
            if e["side"]==state.get("side","human"):
                if selected_mode=="repair" and str(entity_for(chosen).get("kind",""))=="harvester" and chosen!=str(e["id"]):
                    send_action({"action":"command","unit":chosen,"kind":"repair","target":e["id"]})
                    return
                if group_mode:
                    var id_value: String=str(e["id"])
                    if e["kind"] not in MOBILE_UNITS:return
                    if id_value in selected_group:selected_group.erase(id_value)
                    elif selected_group.size()<MAX_GROUP:selected_group.append(id_value)
                    else:status_label.text="Выбрано 8 из 8. Снимите часть выделения или сохраните ещё одну группу."
                else:
                    chosen=str(e["id"])
                refresh_selection()
            elif selected_mode=="command" and not finished:
                if group_mode and not selected_group.is_empty():
                    send_action({"action":"group","units":selected_group.duplicate(),"kind":"attack","target":e["id"]})
                elif not chosen.is_empty():
                    send_action({"action":"command","unit":chosen,"kind":"attack","target":e["id"]})
            return
    if selected_mode=="command":
        for contact in stale_contacts():
            if not entity_contains(contact,c):continue
            inspected_contact=str(contact["id"])
            refresh_contacts()
            if not finished and not tactical_ids().is_empty():
                # The coordinate was observed earlier. Its old ID is never
                # submitted as an attack target or used to query a hidden unit.
                var remembered_position: Array=contact["pos"]
                issue_tactical_order("investigate",[int(remembered_position[0]),int(remembered_position[1])])
            else:
                status_label.text="Последнее наблюдение: "+contact_age_text(contact)+". Выберите своё боевое подразделение для проверки."
            return
    if finished:return
    if selected_mode=="repair":
        status_label.text="Select a harvester, then a damaged friendly unit nearby."
        return
    if group_mode and not selected_group.is_empty():
        send_action({"action":"group","units":selected_group.duplicate(),"kind":"move","target":pos})
    elif not chosen.is_empty():
        send_action({"action":"command","unit":chosen,"kind":"harvest" if selected_mode=="harvest" else "move","target":pos})
