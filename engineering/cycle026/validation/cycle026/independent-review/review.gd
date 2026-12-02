extends SceneTree
var ui
var findings: Array=[]
var records: Array=[]
var ids: Array[String]=[]
func _init():call_deferred("run")
func settle(count: int=4):
    for index in range(count):await process_frame
func check(value: bool, detail: String):
    records.append({"pass":value,"detail":detail})
    if not value:findings.append(detail)
func mouse(point: Vector2, pressed: bool):
    var event:=InputEventMouseButton.new()
    event.button_index=MOUSE_BUTTON_LEFT;event.pressed=pressed;event.position=point
    root.push_input(event,true)
func click(point: Vector2):
    mouse(point,true);await process_frame;mouse(point,false);await settle(2)
func touch(index: int, point: Vector2, pressed: bool, canceled: bool=false):
    var event:=InputEventScreenTouch.new()
    event.index=index;event.position=point;event.pressed=pressed;event.canceled=canceled
    root.push_input(event,true)
func drag(index: int, point: Vector2, relative: Vector2):
    var event:=InputEventScreenDrag.new()
    event.index=index;event.position=point;event.relative=relative
    root.push_input(event,true)
func map_point(cell: Vector2i) -> Vector2:
    return ui.tactical.global_position+ui.tactical.camera.unproject_position(Vector3(float(cell.x)+0.5,0,float(cell.y)+0.5))*ui.tactical.size/Vector2(ui.tactical.viewport3d.size)
func set_profile(dimensions: Vector2i):
    root.size=dimensions;ui.size=Vector2(dimensions);ui.update_hud_layout()
    await settle(6)
func run():
    root.size=Vector2i(390,844)
    ui=load("res://spy.gd").new();root.add_child(ui)
    ui.size=Vector2(390,844);ui.set_process(false)
    await settle()
    ui.connected=true
    ui.receive(HTTPRequest.RESULT_SUCCESS,200,PackedStringArray(),FileAccess.get_file_as_string("res://snapshot.json").to_utf8_buffer())
    for e in ui.state.entities:
        if e.side=="human" and e.kind=="scout":ids.append(e.id)
    ui.apply_box_selection(ids,false);ui.save_army_group(1)
    await settle()
    for dimensions in [Vector2i(390,844),Vector2i(844,390)]:
        await set_profile(dimensions)
        await click(ui.hud_tabs.base.get_global_rect().get_center())
        check(ui.hud_tab=="base","Real mouse click selects Base tab "+str(dimensions))
        check(ui.commands.is_empty(),"Tab change creates no command "+str(dimensions))
        await click(ui.hud_tabs.orders.get_global_rect().get_center())
        ui.hud_scroll.ensure_control_visible(ui.tactical_buttons.hold);await settle()
        var before=ui.commands.size()
        await click(ui.tactical_buttons.hold.get_global_rect().get_center())
        check(ui.commands.size()==before+1 and ui.commands[-1].kind=="hold","Real mouse Hold click emits exactly one intent "+str(dimensions))
        ui.commands.clear()
        await click(ui.hud_tabs.overview.get_global_rect().get_center())
        ui.hud_scroll.ensure_control_visible(ui.minimap);await settle()
        var mini=ui.minimap.global_position+ui.minimap.map_rect().get_center()
        var picks: Array=[]
        var callback=func(cell):picks.append([cell.x,cell.y])
        ui.minimap.cell_chosen.connect(callback)
        var scroll_before=ui.hud_scroll.scroll_vertical
        touch(0,mini,true)
        drag(0,mini+Vector2(20,0),Vector2(20,0))
        drag(0,mini+Vector2(40,0),Vector2(20,0))
        touch(0,mini+Vector2(40,0),false)
        await settle()
        check(picks.size()==2,"Integrated minimap drag retains multiple cells "+str(dimensions)+" picks="+str(picks))
        check(ui.hud_scroll.scroll_vertical==scroll_before,"Minimap drag does not scroll panel "+str(dimensions))
        check(ui.commands.is_empty(),"Minimap drag sends no world command "+str(dimensions))
        ui.minimap.cell_chosen.disconnect(callback)
        ui.focus_map(Vector2i(80,80));await settle()
        var pending=map_point(Vector2i(85,85))
        touch(0,pending,true)
        ui.set_hud_tab("army")
        touch(0,pending,false);await settle()
        check(ui.commands.is_empty(),"Real routed pending touch is canceled by tab "+str(dimensions))
        check(ui.selected_group==ids and ui.army_selection.recall_slot(1)==ids,"Integrated UI preserves squad "+str(dimensions))
    for dimensions in [Vector2i(360,640),Vector2i(390,844),Vector2i(844,390)]:
        await set_profile(dimensions)
        ui.set_hud_tab("overview");await settle()
        ui.hud_scroll.ensure_control_visible(ui.minimap);await settle()
        var miniature: Rect2=ui.minimap.get_global_rect()
        var available: Rect2=ui.hud_scroll.get_global_rect()
        records.append({"profile":[dimensions.x,dimensions.y],"minimap":[miniature.position.x,miniature.position.y,miniature.size.x,miniature.size.y],"scroll":[available.position.x,available.position.y,available.size.x,available.size.y],"full_minimap_visible":available.grow(1).encloses(miniature)})
        check(available.grow(1).encloses(miniature),"Whole minimap fits Overview viewport "+str(dimensions))
    await set_profile(Vector2i(390,844))
    ui.commands.clear();ui.group_mode=false;ui.selected_group.clear();ui.chosen=ids[0]
    ui.selected_mode="command";ui.busy=true;ui.is_action=false
    var second: Array=ui.entity_for(ids[1]).pos
    ui.handle_cell(Vector2i(int(second[0]),int(second[1])))
    check(ui.chosen==ids[1] and ui.commands.is_empty(),"Pure local selection during GET uses genuine send_action gate")
    for mode in ["command","generator","attack_move"]:
        ui.selected_mode=mode;ui.handle_cell(Vector2i(85,85))
        check(ui.commands.is_empty(),"Busy GET blocks mutation in mode "+mode)
    ui.is_action=true
    var retained=ui.chosen
    var first: Array=ui.entity_for(ids[0]).pos
    ui.handle_cell(Vector2i(int(first[0]),int(first[1])))
    check(ui.chosen==retained and ui.commands.is_empty(),"Busy POST blocks re-selection and mutation")
    ui.busy=false;ui.is_action=false;ui.selected_mode="command"
    ui.set_hud_tab("orders");ui.hud_scroll.ensure_control_visible(ui.tactical_buttons.hold);await settle()
    var old_hold=ui.tactical_buttons.hold.get_global_rect().get_center()
    await click(ui.hud_tabs.base.get_global_rect().get_center())
    check(not ui.tactical_buttons.hold.is_visible_in_tree(),"Hold is hidden on Base page")
    await click(old_hold)
    check(ui.commands.is_empty(),"Clicking an old hidden-page coordinate cannot dispatch Hold")
    ui.selected_mode="command";ui.focus_map(Vector2i(80,80));await settle()
    var pointer=map_point(Vector2i(85,85))
    touch(0,pointer,true);ui.set_hud_text_scale(1.3);await settle();touch(0,pointer,false);await settle()
    check(ui.commands.is_empty(),"Font-scale change cancels real pending field touch")
    ui.connected=false
    ui.hud_safe_area_override=Rect2(10,30,370,780)
    ui._process(0.6);await settle()
    check(ui.hud_safe_rect==Rect2(10,30,370,780),"Safe Area changes are detected without resize or network response")
    var file=FileAccess.open("res://../integration-review.json",FileAccess.WRITE)
    file.store_string(JSON.stringify({"checks":records,"findings":findings,"scope":"Actual native GUI routing and public prepared fixture; no rendered pixels, network acceptance or Android."},"  "))
    print("PULSAR_B10_REVIEW "+JSON.stringify({"findings":findings,"checks":records.size()}))
    quit(0 if findings.is_empty() else 1)
