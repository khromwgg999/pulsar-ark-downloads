extends SceneTree
## Native Control input/geometry only; a prepared public map, not rendered pixels.
const MINIMAP=preload("res://addons/pulsarark_visuals/world_minimap.gd")
var view
var picks: Array=[]
var checks: int=0
var failures: Array=[]

func _init() -> void:call_deferred("run")
func check(ok: bool,label: String) -> void:
    checks+=1
    if not ok:failures.append(label)
func touch(id: int,point: Vector2,pressed: bool,canceled: bool=false,device_id: int=0) -> void:
    var event:=InputEventScreenTouch.new()
    event.index=id;event.position=point;event.pressed=pressed;event.canceled=canceled;event.device=device_id
    view._gui_input(event)
func drag(id: int,point: Vector2,device_id: int=0) -> void:
    var event:=InputEventScreenDrag.new()
    event.index=id;event.position=point;event.device=device_id
    view._gui_input(event)
func mouse(point: Vector2,pressed: bool,device_id: int=0) -> void:
    var event:=InputEventMouseButton.new()
    event.button_index=MOUSE_BUTTON_LEFT;event.position=point;event.pressed=pressed;event.device=device_id
    view._gui_input(event)
func motion(point: Vector2,mask: int=MOUSE_BUTTON_MASK_LEFT,device_id: int=0) -> void:
    var event:=InputEventMouseMotion.new()
    event.position=point;event.button_mask=mask;event.device=device_id
    view._gui_input(event)
func fixture() -> Dictionary:
    var tiles: Array=[]
    for y in range(16):
        var row: Array=[]
        for x in range(16):row.append(0)
        tiles.append(row)
    return {"size":16,"side":"human","ruleset":10,"tick":7,"revision":3,
        "surface":{"digest":"minimap-native-026","palette":["soil"],"tiles":tiles},
        "entities":[{"id":"own","side":"human","kind":"scout","pos":[4,4],"hp":30}],
        "contacts":[{"id":"old","kind":"scout","pos":[12,12]}],"blocked":[],"deposits":[]}

func run() -> void:
    view=MINIMAP.new()
    view.custom_minimum_size=Vector2(0,144)
    root.add_child(view)
    view.size=Vector2(240,160)
    var state:=fixture()
    view.sync(state,Rect2(0,0,8,8))
    await process_frame
    view.cell_chosen.connect(func(cell):picks.append(cell))
    check(view.custom_minimum_size==Vector2(0,144),"ready replaced HUD minimum size")
    check(view.map_rect()==Rect2(40,0,160,160),"letterboxed minimap geometry incorrect")
    var p:=Vector2(85,45)
    mouse(p,true);check(picks.is_empty(),"mouse press navigated before release")
    mouse(p,false);check(picks==[Vector2i(4,4)],"complete mouse tap did not emit exactly once")
    picks.clear();mouse(p,false);check(picks.is_empty(),"orphan mouse release navigated")
    mouse(Vector2(20,45),true);mouse(p,false)
    check(picks.is_empty(),"press in letterbox began navigation")
    mouse(p,true);mouse(Vector2(20,45),false)
    check(picks.is_empty(),"release outside map navigated")
    mouse(p,true);mouse(p+Vector2(30,0),false)
    check(picks.is_empty(),"displaced release without drag became tap")
    touch(0,p,true);check(picks.is_empty(),"touch press navigated before release")
    touch(0,p,false,true);check(picks.is_empty(),"canceled touch navigated")
    touch(99,p,false);check(picks.is_empty(),"unknown touch release navigated")
    touch(0,p,true);touch(0,p,false);check(picks==[Vector2i(4,4)],"complete touch tap did not emit once")
    mouse(p,true,InputEvent.DEVICE_ID_EMULATION);mouse(p,false,InputEvent.DEVICE_ID_EMULATION)
    touch(0,p,true,false,InputEvent.DEVICE_ID_EMULATION);touch(0,p,false,false,InputEvent.DEVICE_ID_EMULATION)
    check(picks.size()==1,"emulated input duplicated navigation")
    picks.clear();touch(0,p,true);touch(0,p,true);touch(0,p,false)
    check(picks.size()==1,"duplicate touch press broke gesture")
    picks.clear();touch(0,p,true);touch(3,p+Vector2(20,0),true)
    drag(0,p+Vector2(30,0));touch(3,p,false);touch(0,p,false)
    check(picks.is_empty() and view.touches.is_empty(),"multi-touch navigated or remained stuck")
    touch(0,p,true);view.external_touch_count=2;view.external_touch_count=1
    drag(0,p+Vector2(30,0));touch(0,p,false);view.external_touch_count=0
    check(picks.is_empty(),"second finger over HUD did not suppress navigation")
    view.external_touch_count=2;touch(0,p,true);view.external_touch_count=1;touch(0,p,false)
    view.external_touch_count=0
    check(picks.is_empty(),"HUD-first multi-touch navigation was not suppressed")
    touch(0,p,true);view.suppress_pointer_tap();touch(0,p,false)
    check(picks.is_empty(),"explicit gesture suppression failed")
    touch(0,p,true);drag(0,p+Vector2(5,0));check(picks.is_empty(),"touch jitter triggered navigation")
    drag(0,p+Vector2(20,0));check(picks==[Vector2i(6,4)],"deliberate touch drag did not navigate")
    drag(0,p+Vector2(22,0));touch(0,p+Vector2(22,0),false)
    check(picks.size()==1,"same-cell drag/release duplicated navigation")
    picks.clear();mouse(p,true);motion(p+Vector2(20,0));motion(p+Vector2(40,0));mouse(p+Vector2(40,0),false)
    check(picks==[Vector2i(6,4),Vector2i(8,4)],"mouse drag did not emit distinct bounded cells")
    picks.clear();touch(0,p,true);drag(0,Vector2(500,500));touch(0,p,false)
    check(picks.is_empty(),"outside touch drag clamped to an unintended edge")
    mouse(p,true);motion(p+Vector2(20,0),0);mouse(p,false)
    check(picks.is_empty(),"lost mouse button left a pending tap")
    mouse(p,true);motion(p+Vector2(40,0),MOUSE_BUTTON_MASK_LEFT,InputEvent.DEVICE_ID_EMULATION);mouse(p,false)
    check(picks==[Vector2i(4,4)],"synthetic mouse motion disturbed genuine click")
    picks.clear();touch(0,p,true);drag(0,p+Vector2(40,0),InputEvent.DEVICE_ID_EMULATION);touch(0,p,false)
    check(picks==[Vector2i(4,4)],"synthetic touch drag disturbed genuine tap")
    picks.clear();mouse(p,true);view._notification(Node.NOTIFICATION_WM_WINDOW_FOCUS_OUT);mouse(p,false)
    check(picks.is_empty(),"window focus loss retained mouse tap")
    touch(0,p,true);view._notification(Node.NOTIFICATION_APPLICATION_FOCUS_OUT);touch(0,p,false)
    check(picks.is_empty(),"application focus loss retained touch tap")
    touch(0,p,true);view.hide();view.show();touch(0,p,false)
    check(picks.is_empty(),"hidden minimap retained touch tap")
    mouse(p,true);view.size=Vector2(250,170);mouse(p,false)
    check(picks.is_empty(),"resize retained a stale point")
    view.size=Vector2(240,160)
    mouse(p,true);state["tick"]=8;state["revision"]=4;view.sync(state,Rect2(1,1,8,8));mouse(p,false)
    check(picks==[Vector2i(4,4)],"ordinary observer update canceled valid tap")
    picks.clear();touch(0,p,true);state["tick"]=6;view.sync(state,Rect2());touch(0,p,false)
    check(picks.is_empty(),"tick rollback retained stale tap")
    touch(0,p,true);state["revision"]=2;view.sync(state,Rect2());touch(0,p,false)
    check(picks.is_empty(),"revision rollback retained stale tap")
    touch(0,p,true);state["surface"]["digest"]="changed-map";view.sync(state,Rect2());touch(0,p,false)
    check(picks.is_empty(),"new terrain context retained stale tap")
    touch(0,p,true);state["side"]="android";view.sync(state,Rect2());touch(0,p,false)
    check(picks.is_empty(),"observer change retained stale tap")
    touch(0,p,true);view.cancel_gestures();touch(0,p,false)
    check(picks.is_empty(),"parent cancellation retained stale tap")
    touch(0,p,true);touch(99,p,false,true);touch(0,p,false)
    check(picks.is_empty(),"unknown cancellation retained pending touch")
    view.size=Vector2(160,144)
    var edge: Vector2=view.map_rect().end-Vector2.ONE*0.01
    mouse(edge,true);mouse(edge,false)
    check(picks==[Vector2i(15,15)],"small map bottom-right cell out of bounds")
    picks.clear();view.sync({},Rect2());mouse(p,true);mouse(p,false)
    check(picks.is_empty(),"empty/hidden map emitted navigation")
    # Route genuine GUI events through a ScrollContainer to prove the minimap
    # owns an intentional drag rather than scrolling its ancestor too.
    view.queue_free();await process_frame
    var scroll:=ScrollContainer.new()
    root.add_child(scroll);scroll.position=Vector2(20,20);scroll.size=Vector2(260,220)
    scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
    var column:=VBoxContainer.new();column.size_flags_horizontal=Control.SIZE_EXPAND_FILL;scroll.add_child(column)
    view=MINIMAP.new();view.custom_minimum_size=Vector2(0,160);column.add_child(view);view.sync(fixture(),Rect2())
    var filler:=Control.new();filler.custom_minimum_size.y=500;column.add_child(filler)
    view.cell_chosen.connect(func(cell):picks.append(cell))
    for frame in range(4):await process_frame
    p=view.global_position+view.map_rect().get_center()
    var event:=InputEventScreenTouch.new();event.index=0;event.position=p;event.pressed=true
    root.push_input(event,true)
    var moving:=InputEventScreenDrag.new();moving.index=0;moving.position=p+Vector2(20,-30);moving.relative=Vector2(20,-30)
    root.push_input(moving,true)
    event=InputEventScreenTouch.new();event.index=0;event.position=moving.position;event.pressed=false
    root.push_input(event,true)
    await process_frame
    check(picks.size()==1,"GUI routed minimap drag did not navigate exactly once")
    check(scroll.scroll_vertical==0,"minimap navigation also scrolled ancestor")
    print("PULSAR_MINIMAP_NAVIGATION_OK "+JSON.stringify({"checks":checks,"failures":failures,"pixels_verified":false,"prepared_public_fixture":true}))
    scroll.queue_free();await process_frame
    quit(0 if failures.is_empty() else 1)
