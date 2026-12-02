extends SceneTree
## Prepared authorized snapshot; tests actual Control gestures, not rendered pixels.
const TACTICAL = preload("res://addons/pulsarark_visuals/tactical_view.gd")
var picks: Array=[]
var boxes: Array=[]
var checks: int=0
var failures: Array=[]
var view

func _init() -> void:call_deferred("run")
func check(ok: bool, label: String) -> void:
    checks+=1
    if not ok:failures.append(label)
func touch(id: int, point: Vector2, pressed: bool, canceled: bool=false, device_id: int=0) -> void:
    var e := InputEventScreenTouch.new()
    e.index=id;e.position=point;e.pressed=pressed;e.canceled=canceled;e.device=device_id
    view._gui_input(e)
func drag(id: int, point: Vector2) -> void:
    var e := InputEventScreenDrag.new()
    e.index=id;e.position=point
    view._gui_input(e)
func mouse(point: Vector2, pressed: bool, device_id: int=0, shift: bool=false) -> void:
    var e := InputEventMouseButton.new()
    e.button_index=MOUSE_BUTTON_LEFT;e.position=point;e.pressed=pressed;e.device=device_id;e.shift_pressed=shift
    view._gui_input(e)
func motion(point: Vector2, mask: int=MOUSE_BUTTON_MASK_LEFT) -> void:
    var e := InputEventMouseMotion.new()
    e.position=point;e.button_mask=mask
    view._gui_input(e)
func point_of(id: String) -> Vector2:
    return view.camera.unproject_position(view.nodes[id].global_position)*view.size/Vector2(view.viewport3d.size)
func run() -> void:
    view=TACTICAL.new();root.add_child(view);view.size=Vector2(1100,760)
    var s: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://control_snapshot.json"))
    s["entities"]=[
        {"id":"own_a","side":"human","kind":"scout","pos":[5,5],"hp":30,"footprint":[1,1]},
        {"id":"own_b","side":"human","kind":"rover","pos":[6,5],"hp":60,"footprint":[1,1]},
        {"id":"enemy","side":"android","kind":"scout","pos":[5,6],"hp":30,"footprint":[1,1]},
        {"id":"own_hq","side":"human","kind":"hq","pos":[4,4],"hp":200,"footprint":[2,2]}]
    await process_frame
    view.sync(s,"",[])
    await process_frame
    view.cell_clicked.connect(func(cell):picks.append(cell))
    view.box_selected.connect(func(rect,additive):boxes.append([rect,additive]))
    var p: Vector2=point_of("own_a")
    mouse(p,true);check(picks.is_empty(),"mouse-down dispatched")
    mouse(p,false);check(picks.size()==1,"complete mouse tap failed")
    picks.clear();mouse(p,false);check(picks.is_empty(),"orphan mouse release dispatched")
    touch(0,p,true);touch(0,p,false,true);check(picks.is_empty(),"canceled touch dispatched")
    touch(99,p,false);check(picks.is_empty(),"orphan touch release dispatched")
    touch(0,p,true);touch(0,p,false);check(picks.size()==1,"genuine touch tap did not emit exactly once")
    mouse(p,true,InputEvent.DEVICE_ID_EMULATION);mouse(p,false,InputEvent.DEVICE_ID_EMULATION)
    touch(0,p,true,false,InputEvent.DEVICE_ID_EMULATION);touch(0,p,false,false,InputEvent.DEVICE_ID_EMULATION)
    check(picks.size()==1,"emulated input duplicated a command")
    picks.clear()
    touch(4,p,true);touch(1,p+Vector2(40,0),true);touch(9,p+Vector2(0,40),true)
    drag(4,p+Vector2(-10,0));touch(1,p+Vector2(40,0),false)
    drag(9,p+Vector2(0,55));touch(4,p+Vector2(-10,0),false)
    touch(9,p+Vector2(0,55),false)
    check(picks.is_empty() and view.touches.is_empty(),"three-finger gesture emitted or remained stuck")
    touch(0,p,true);drag(0,p+Vector2(35,0));touch(0,p+Vector2(35,0),false)
    check(picks.is_empty(),"camera drag dispatched")
    touch(0,p,true);view._notification(Node.NOTIFICATION_APPLICATION_FOCUS_OUT);touch(0,p,false)
    check(picks.is_empty() and view.touches.is_empty(),"focus loss released a stale command")
    mouse(p,true);view.hide();view.show();mouse(p,false)
    check(picks.is_empty(),"hidden view released a stale command")
    view.reset_view()
    p=point_of("own_a")
    var q: Vector2=point_of("own_b")
    var rect := Rect2(p,Vector2.ZERO).expand(q).grow(12)
    var ids: Array=view.mobile_ids_in_rect(rect)
    check(ids.size()==2 and "own_a" in ids and "own_b" in ids,"rectangle did not return own mobile units")
    check("enemy" not in ids and "own_hq" not in ids,"rectangle exposed/selects enemy or building")
    mouse(rect.position,true,0,true);motion(rect.end);check(view.selection_box_visible,"mouse box not shown")
    mouse(rect.end,false,0,true)
    check(picks.is_empty() and boxes.size()==1 and bool(boxes[0][1]),"mouse box failed or emitted a command")
    check(not view.selection_box_visible,"mouse rectangle survived release")
    boxes.clear();view.touch_box_select_enabled=true
    var before: Vector2=view.camera_focus
    touch(0,rect.position,true);drag(0,rect.end);touch(0,rect.end,false)
    check(boxes.size()==1 and picks.is_empty(),"touch box failed or emitted a command")
    check(view.camera_focus==before,"touch box panned camera")
    boxes.clear();touch(0,rect.position,true);drag(0,rect.end);touch(1,rect.position,true)
    touch(0,rect.end,false);touch(1,rect.position,false)
    check(boxes.is_empty() and picks.is_empty(),"pinch completed pending touch rectangle")
    view.drag_selection_allowed=false
    mouse(rect.position,true);motion(rect.end);mouse(rect.end,false)
    check(boxes.is_empty() and picks.is_empty(),"targeting drag emitted selection/order")
    view.emit_cell_at(Vector2(-1,20));view.emit_cell_at(view.size+Vector2.ONE)
    check(picks.is_empty(),"out-of-view pick emitted")
    view.set_process(false)
    view.reset_view()
    view.drag_selection_allowed=true
    view.touch_box_select_enabled=false
    s["tick"]=int(s["tick"])+1
    s["entities"][1]["pos"]=[7,5]
    view.sync(s,"",[])
    var moving_point: Vector2=point_of("own_b")
    check(view.motion.active_count()==1,"received adjacent own step was not interpolated")
    view.emit_cell_at(moving_point)
    check(picks.size()==1 and picks[0]==Vector2i(7,5),"picking an interpolated own model did not resolve its authoritative cell")
    print("PULSAR_GESTURE_SMOKE_OK "+JSON.stringify({"checks":checks,"failures":failures,"pixels_verified":false}))
    view.queue_free();await process_frame
    quit(0 if failures.is_empty() else 1)
