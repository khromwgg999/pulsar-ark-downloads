extends SceneTree
## Native Control geometry, public presentation fixtures and real input callbacks.
## These assertions do not claim rendered pixels, device touch or physical DPI.
const LAYOUT = preload("res://addons/pulsarark_visuals/hud_layout.gd")
var ui
var checks: int=0
var measurements: Array=[]
var stage: String="initializing"
var finished: bool=false

func _initialize() -> void:call_deferred("run")

func check(value: bool, detail: String) -> bool:
    checks+=1
    if value:return true
    push_error("PULSAR_HUD_LAYOUT_FAILED "+JSON.stringify({"stage":stage,"message":detail,
        "window":root.size,"tab":ui.hud_tab if is_instance_valid(ui) else ""}))
    quit(1)
    return false

func settle(frames: int=4) -> void:
    for index in range(frames):await process_frame

func buttons_below(node: Node) -> Array[Button]:
    var result: Array[Button]=[]
    for child in node.get_children():
        if child is Button:result.append(child)
        result.append_array(buttons_below(child))
    return result

func contained(inner: Rect2, outer: Rect2) -> bool:
    return outer.grow(1.0).encloses(inner)

func horizontal_contained(inner: Rect2, outer: Rect2) -> bool:
    return inner.position.x>=outer.position.x-1.0 and inner.end.x<=outer.end.x+1.0

func rect_record(rect: Rect2) -> Array:
    return [snappedf(rect.position.x,0.01),snappedf(rect.position.y,0.01),snappedf(rect.size.x,0.01),snappedf(rect.size.y,0.01)]

func apply_size(dimensions: Vector2i) -> void:
    root.size=dimensions
    ui.size=Vector2(dimensions)
    ui.update_hud_layout()

func touch(point: Vector2, pressed: bool) -> void:
    var event:=InputEventScreenTouch.new()
    event.index=0;event.position=point;event.pressed=pressed
    ui.tactical._gui_input(event)

func global_mini_touch(index: int, point: Vector2, pressed: bool, deliver_minimap: bool) -> void:
    var event:=InputEventScreenTouch.new()
    event.index=index;event.position=ui.minimap.global_position+point;event.pressed=pressed
    ui._input(event)
    if deliver_minimap:
        event.position=point
        ui.minimap._gui_input(event)

func camera_key(pressed: bool) -> void:
    var key:=InputEventKey.new()
    key.keycode=KEY_RIGHT;key.physical_keycode=KEY_RIGHT;key.pressed=pressed
    Input.parse_input_event(key)
    Input.flush_buffered_events()

func validate_geometry(dimensions: Vector2i, expected_safe: Rect2, text_scale: float) -> bool:
    if not check(ui.size.is_equal_approx(Vector2(dimensions)),"Root Control grew beyond requested viewport"):return false
    if not check(ui.hud_safe_rect.is_equal_approx(expected_safe),"Local safe area not applied"):return false
    var safe_global:=Rect2(ui.global_position+expected_safe.position,expected_safe.size)
    var view: Control=ui.tactical if ui.tactical.visible else ui.board
    var world: Rect2=view.get_global_rect()
    var deck: Rect2=ui.hud_deck.get_global_rect()
    if not check(contained(world,safe_global) and world.size.x>=180.0 and world.size.y>=140.0,"Battlefield escapes safe region or is unusably small"):return false
    if not check(contained(deck,safe_global),"Command deck escapes safe region"):return false
    if not check(not world.intersects(deck),"Deck obscures battle input area"):return false
    if not check(contained(ui.hud_header.get_global_rect(),safe_global),"Header escapes safe region"):return false
    if not check(horizontal_contained(ui.resources_label.get_global_rect(),safe_global),"Resources escape safe width"):return false
    var previous_rect: Rect2=ui.hud_header.get_global_rect()
    for label in [ui.resources_label,ui.status_label,ui.result_label]:
        if not label.is_visible_in_tree():continue
        var actual: Rect2=label.get_global_rect()
        if not check(actual.position.y>=previous_rect.end.y-0.5,"Header/status labels overlap after text wrapping: "+label.name+" "+str(actual)+" previous="+str(previous_rect)):return false
        previous_rect=actual
    if not check(previous_rect.end.y<=world.position.y+0.5,"Wrapped header/status text overlaps battlefield"):return false
    var total_actions: int=0
    for tab in ["orders","base","army","overview","connection"]:
        ui.set_hud_tab(tab)
        await settle()
        if not check(ui.hud_pages[tab].is_visible_in_tree(),"Selected page is not visible: "+tab):return false
        var scroll: Rect2=ui.hud_scroll.get_global_rect()
        if not check(ui.hud_tab_row.get_global_rect().end.y<=scroll.position.y+0.5,"Tab labels overlap command scrolling surface: tabs="+str(ui.hud_tab_row.get_global_rect())+" scroll="+str(scroll)):return false
        if not check(contained(scroll,deck) and scroll.size.y>=44.0,"Command scroll has no reachable touch row"):return false
        for button in buttons_below(ui):
            if not button.is_visible_in_tree():continue
            total_actions+=1
            if not check(button.size.y>=43.99,"Button is below44logicalpx: "+button.text):return false
            if ui.hud_scroll.is_ancestor_of(button):
                if not check(horizontal_contained(button.get_global_rect(),scroll),"Horizontal action clipping: "+button.text):return false
                ui.hud_scroll.ensure_control_visible(button)
                await settle(2)
                if not check(contained(button.get_global_rect(),ui.hud_scroll.get_global_rect()),"Action not fully reachable by vertical scroll: "+button.text+" button="+str(button.get_global_rect())+" scroll="+str(ui.hud_scroll.get_global_rect())):return false
            elif not check(contained(button.get_global_rect(),safe_global),"Fixed action outside safe area: "+button.text):return false
        if tab=="overview" and ui.minimap.is_visible_in_tree():
            ui.hud_scroll.ensure_control_visible(ui.minimap)
            await settle(2)
            if not check(contained(ui.minimap.get_global_rect(),ui.hud_scroll.get_global_rect()),"Full minimap not reachable inside Overview: map="+str(ui.minimap.get_global_rect())+" scroll="+str(ui.hud_scroll.get_global_rect())):return false
            if not check(ui.minimap.map_rect().size.x>=96.0,"Minimap viewport became too small to navigate"):return false
        # SpinBox edits are part of settings; inspect actual bounds, not a formula.
        if tab=="connection":
            ui.hud_scroll.ensure_control_visible(ui.port_field)
            await settle(2)
            if not check(horizontal_contained(ui.port_field.get_global_rect(),scroll),"Port field overflows settings"):return false
            if not check(ui.token_field.size.y>=44.0,"Token entry has an undersized touch target"):return false
    measurements.append({"viewport":[dimensions.x,dimensions.y],"safe":rect_record(expected_safe),
        "text_scale":text_scale,"portrait":ui.hud_portrait,"world":rect_record(world),
        "deck":rect_record(deck),"reachable_button_visits":total_actions})
    return true

func run() -> void:
    create_timer(40.0).timeout.connect(func():
        if not finished:check(false,"HUD geometry watchdog expired"))
    root.size=Vector2i(390,844)
    ui=load("res://controls_selection_spy.gd").new()
    root.add_child(ui)
    ui.size=Vector2(390,844)
    await settle()
    ui.set_process(false)
    var snapshot: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://control_snapshot.json"))
    ui.state=snapshot.duplicate(true)
    ui.connected=true
    ui.busy=false
    ui.resources_label.text="Ресурс: 12450 · Энергия: 8/10 · Такт: 124"
    ui.status_label.text="Выберите отряд, приказ и точку на карте."
    ui.refresh_catalogue();ui.refresh_world();ui.refresh_logistics();ui.refresh_base();ui.refresh_contacts()
    var ids: Array[String]=[]
    for entity in ui.state["entities"]:
        if entity.get("side")=="human" and entity.get("kind")=="scout":ids.append(str(entity["id"]))
    ui.apply_box_selection(ids,false)
    if not check(ids.size()==3 and ui.save_army_group(1),"Prepared squad setup failed"):return
    ui.focus_map(Vector2i(80,80))
    var focus: Vector2=ui.tactical.camera_focus
    var surface_id: int=ui.tactical.surface_layer.get_instance_id()
    var texture_id: int=ui.minimap.terrain_texture.get_instance_id()
    var state_before: String=JSON.stringify(ui.state)
    stage="keyboard focus belongs to the focused HUD control"
    ui.tactical.set_process(false)
    for control_key in ["token","port","settings","action"]:
        ui.set_hud_tab("orders" if control_key=="action" else "connection")
        await settle()
        var control: Control
        match control_key:
            "token":control=ui.token_field
            "port":control=ui.port_field.get_line_edit()
            "settings":control=ui.settings_button
            _:control=ui.mode_buttons["command"]
        if ui.hud_scroll.is_ancestor_of(control):
            ui.hud_scroll.ensure_control_visible(control)
            await settle()
        control.grab_focus()
        if not check(root.gui_get_focus_owner()==control,"Could not focus actual HUD control: "+control_key):return
        var before: Vector2=ui.tactical.camera_focus
        camera_key(true)
        if not check(Input.is_physical_key_pressed(KEY_RIGHT),"Physical key injection did not reach Input state"):return
        ui.tactical._process(0.25)
        camera_key(false)
        if not check(ui.tactical.camera_focus==before,"Focused HUD control moved tactical camera: "+control_key+" owner="+str(root.gui_get_focus_owner())):return
    ui.tactical.grab_focus()
    var camera_before: Vector2=ui.tactical.camera_focus
    camera_key(true);ui.tactical._process(0.25);camera_key(false)
    if not check(ui.tactical.camera_focus!=camera_before,"Map focus did not restore keyboard camera"):return
    ui.tactical.focus_on_cell(Vector2i(80,80))
    stage="safe-area coordinate conversion"
    var local_bounds:=Rect2(0,0,360,640)
    var scaled:=Transform2D(Vector2(2,0),Vector2(0,2),Vector2(100,50))
    if not check(LAYOUT.safe_rect_from_screen(Rect2(120,90,680,1120),scaled,local_bounds).is_equal_approx(Rect2(10,20,340,560)),"Scaled/letterboxed safe area mapped incorrectly"):return
    var stretched:=Transform2D(Vector2(3,0),Vector2(0,2),Vector2(20,10))
    if not check(LAYOUT.safe_rect_from_screen(Rect2(50,50,1020,1200),stretched,local_bounds).is_equal_approx(Rect2(10,20,340,600)),"Nonuniform viewport transform mapped incorrectly"):return
    if not check(LAYOUT.safe_rect_from_screen(Rect2(-20,-20,500,900),Transform2D.IDENTITY,local_bounds)==local_bounds,"Safe area was not clipped to local window"):return
    for dimensions in [Vector2i(360,640),Vector2i(390,844),Vector2i(844,390),Vector2i(1024,768),Vector2i(1280,720)]:
        stage="measured native layout %dx%d"%[dimensions.x,dimensions.y]
        apply_size(dimensions)
        ui.set_safe_area_override(Rect2())
        await settle()
        if not await validate_geometry(dimensions,Rect2(Vector2.ZERO,Vector2(dimensions)),1.0):return
        if not check(ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids and ui.tactical.camera_focus==focus,"Layout change lost squad or camera focus"):return
    for profile in [
        {"dimensions":Vector2i(390,844),"safe":Rect2(12,32,366,784)},
        {"dimensions":Vector2i(844,390),"safe":Rect2(32,12,780,366)}]:
        stage="measured safe area and130percent text"
        apply_size(profile["dimensions"])
        ui.set_safe_area_override(profile["safe"])
        ui.set_hud_text_scale(1.3)
        await settle()
        if not await validate_geometry(profile["dimensions"],profile["safe"],1.3):return
    ui.set_hud_text_scale(1.0)
    ui.set_safe_area_override(Rect2())
    apply_size(Vector2i(390,844))
    ui.set_hud_tab("orders")
    await settle()
    stage="layout changes cancel pending world input"
    var point: Vector2=ui.tactical.size*0.5
    touch(point,true);ui.set_hud_tab("army");touch(point,false)
    if not check(ui.commands.is_empty(),"Tab switch reused a pending field press"):return
    touch(point,true);ui.toggle_connection_panel();touch(point,false)
    if not check(ui.commands.is_empty(),"Settings switch reused a pending field press"):return
    touch(point,true);apply_size(Vector2i(844,390));await settle();touch(point,false)
    if not check(ui.commands.is_empty(),"Rotation reused a pending field press"):return
    point=ui.tactical.size*0.5
    touch(point,true);ui.set_safe_area_override(Rect2(24,12,796,366));await settle();touch(point,false)
    if not check(ui.commands.is_empty(),"Safe area change reused a pending field press"):return
    if not check(ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids,"Local HUD operations discarded squad"):return
    if not check(ui.tactical.surface_layer.get_instance_id()==surface_id and ui.minimap.terrain_texture.get_instance_id()==texture_id,"HUD operations recreated static terrain"):return
    if not check(JSON.stringify(ui.state)==state_before,"HUD operations mutated authoritative public state"):return
    stage="HUD-wide multitouch also suppresses minimap taps"
    ui.set_hud_tab("overview")
    await settle()
    ui.hud_scroll.ensure_control_visible(ui.minimap)
    await settle()
    var mini_point: Vector2=ui.minimap.point_for([90,90])
    var camera_before_mini: Vector2=ui.tactical.camera_focus
    global_mini_touch(1,mini_point,true,true)
    global_mini_touch(2,Vector2.ZERO,true,false)
    global_mini_touch(2,Vector2.ZERO,false,false)
    global_mini_touch(1,mini_point,false,true)
    if not check(ui.tactical.camera_focus==camera_before_mini,"Second HUD finger completed pending minimap navigation"):return
    global_mini_touch(2,Vector2.ZERO,true,false)
    global_mini_touch(1,mini_point,true,true)
    global_mini_touch(2,Vector2.ZERO,false,false)
    global_mini_touch(1,mini_point,false,true)
    if not check(ui.tactical.camera_focus==camera_before_mini,"HUD-first gesture allowed second minimap finger to navigate"):return
    global_mini_touch(1,mini_point,true,true)
    ui.set_hud_tab("orders")
    global_mini_touch(1,mini_point,false,true)
    if not check(ui.tactical.camera_focus==camera_before_mini and ui.commands.is_empty(),"Changing tabs completed a pending minimap press"):return
    stage="long status and terminal presentation fixture"
    ui.set_safe_area_override(Rect2())
    apply_size(Vector2i(360,640))
    ui.status_label.text="Сохранённый приказ принят сервером. ".repeat(8)
    ui.state["winner"]="draw"
    ui.state["state"]="draw"
    ui.state["result"]={"state":"draw","winner":"draw","reason":"economic_stalemate","tick":124,"owner_before":"human","owner_after":"human"}
    ui.refresh_result();ui.refresh_command_gate();ui.update_hud_layout()
    await settle()
    if not check(ui.result_label.visible,"Final result disappeared"):return
    if not check(contained(ui.result_label.get_global_rect(),Rect2(Vector2.ZERO,ui.size)),"Terminal result extends beyond viewport"):return
    if not await validate_geometry(Vector2i(360,640),Rect2(0,0,360,640),1.0):return
    apply_size(Vector2i(844,390))
    ui.set_safe_area_override(Rect2(44,20,756,350))
    ui.set_hud_text_scale(1.3)
    ui.update_hud_layout()
    await settle()
    if not await validate_geometry(Vector2i(844,390),Rect2(44,20,756,350),1.3):return
    for button in ui.mutating_buttons:
        if not check(button.disabled,"Terminal state left a mutating control enabled: "+button.text):return
    if not check(ui.commands.is_empty(),"Presentation actions created command intents"):return
    finished=true
    print("PULSAR_HUD_LAYOUT_OK "+JSON.stringify({"checks":checks,"measurements":measurements,
        "actual_control_geometry":true,"prepared_public_snapshot":true,"terminal_state_is_presentation_fixture":true,
        "safe_area_transform_contract":true,"keyboard_focus_contract":true,"groups_and_camera_retained":true,"layout_command_intents":0,
        "physical_safe_area_device_verified":false,"rendered_pixels_verified":false}))
    quit(0)
