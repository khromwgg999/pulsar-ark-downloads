extends SceneTree
## Prepared snapshots; the spy records intents and does not emulate server acceptance.
var ui
var checks: int=0
func _initialize() -> void:call_deferred("run")
func require(value: bool, detail: String) -> bool:
    checks+=1
    if value:return true
    push_error(detail)
    quit(1)
    return false
func fixture(side: String="human") -> Dictionary:
    var entities: Array=[]
    for i in range(12):entities.append({"id":"own-%02d"%i,"side":side,"kind":"scout","hp":60,"max_hp":60,"pos":[i+1,2],"order":null})
    entities.append({"id":"enemy","side":"android" if side=="human" else "human","kind":"scout","hp":60,"max_hp":60,"pos":[5,5]})
    entities.append({"id":"hq","side":side,"kind":"hq","hp":100,"max_hp":100,"pos":[1,6]})
    entities.append({"id":"dead","side":side,"kind":"rover","hp":0,"max_hp":60,"pos":[7,6]})
    return {"side":side,"size":24,"ruleset":9,"tick":20,"revision":4,"control_mode":"manual","entities":entities,"winner":null}
func click(point: Vector2, pressed: bool, emulated: bool=false) -> void:
    var event:=InputEventMouseButton.new()
    event.button_index=MOUSE_BUTTON_LEFT
    event.position=point
    event.pressed=pressed
    if emulated:event.device=InputEvent.DEVICE_ID_EMULATION
    ui.board_input(event)
func touch(index: int, point: Vector2, pressed: bool, canceled: bool=false) -> void:
    var event:=InputEventScreenTouch.new()
    event.index=index;event.position=point;event.pressed=pressed;event.canceled=canceled
    ui.board_input(event)
func reset_fixture() -> void:
    ui.commands.clear()
    ui.cancel_world_gestures()
    ui.reset_army_selection()
    ui.state=fixture()
    ui.connected=true
    ui.busy=false
    ui.group_mode=false
    ui.chosen="own-00"
    ui.refresh_selection()

func global_touch(index: int, point: Vector2, pressed: bool, deliver_board: bool) -> void:
    var event:=InputEventScreenTouch.new()
    event.index=index;event.position=point;event.pressed=pressed
    ui._input(event)
    if deliver_board:ui.board_input(event)
func run() -> void:
    root.size=Vector2i(1440,900)
    ui=load("res://controls_selection_spy.gd").new()
    root.add_child(ui)
    ui.size=Vector2(1440,900)
    await process_frame
    ui.set_process(false)
    ui.state=fixture()
    var ids: Array=[]
    for e in ui.state.entities:ids.append(e.id)
    ui.apply_box_selection(ids,false)
    if not require(ui.selected_group.size()==8 and not "hq" in ui.selected_group and not "enemy" in ui.selected_group and not "dead" in ui.selected_group,"box filter/cap"):return
    if not require(ui.status_label.text.contains("12") and ui.status_label.text.contains("8"),"truncation notice"):return
    if not require(ui.commands.is_empty(),"selection sent command"):return
    if not require(ui.save_army_group(1),"save group"):return
    ui.state.tick=21;ui.sanitize_army_selection()
    if not require(ui.army_selection.recall_slot(1).size()==8,"ordinary tick lost group"):return
    ui.state.entities.remove_at(0)
    ui.state.entities[0].side="android"
    ui.state.entities[1].kind="factory"
    ui.state.entities[2].hp=0
    ui.sanitize_army_selection()
    if not require(ui.selected_group.size()==4 and ui.army_selection.recall_slot(1).size()==4,"stale/dead/enemy/building group filter"):return
    ui.clear_selection();ui.recall_army_group(1)
    if not require(ui.selected_group.size()==4 and ui.commands.is_empty(),"recall sent command or lost survivors"):return
    ui.state.tick=0;ui.sanitize_army_selection()
    if not require(ui.selected_group.is_empty() and ui.army_selection.recall_slot(1).is_empty(),"clock rollback retained group"):return
    ui.state=fixture();ui.sanitize_army_selection()
    ui.apply_box_selection(["own-00"],false)
    ui.apply_box_selection(["own-00","own-01","enemy"],true)
    if not require(ui.selected_group==["own-00","own-01"],"additive duplicates or enemy"):return
    ui.save_army_group(2)
    ui.port_field.value+=1;ui.sanitize_army_selection()
    if not require(ui.selected_group.is_empty() and ui.army_selection.recall_slot(2).is_empty(),"endpoint scope leak"):return
    ui.state=fixture("android");ui.sanitize_army_selection()
    ui.group_mode=false;ui.handle_cell(Vector2i(1,2))
    if not require(ui.chosen=="own-00","observer-relative own selection"):return
    ui.state=fixture();ui.sanitize_army_selection()
    ui.group_mode=false;ui.chosen="own-00";ui.refresh_selection()
    var destination: Vector2=ui.cell_center([17,10])
    click(destination,true)
    if not require(ui.commands.is_empty(),"mouse command emitted before release"):return
    click(destination,false)
    if not require(ui.commands.size()==1 and ui.commands[0].target==[17,10],"mouse click not exactly one command"):return
    ui.commands.clear()
    click(destination,true,true);click(destination,false,true)
    if not require(ui.commands.is_empty(),"emulated click duplicated touch"):return
    touch(1,destination,true);touch(1,destination,false,true)
    if not require(ui.commands.is_empty(),"canceled touch issued command"):return
    touch(2,destination,false)
    if not require(ui.commands.is_empty(),"unknown release issued command"):return
    touch(1,destination,true);touch(2,destination+Vector2(30,0),true)
    touch(1,destination,false);touch(2,destination,false)
    if not require(ui.commands.is_empty(),"multitouch release issued command"):return
    touch(1,destination,true);touch(1,destination,false)
    if not require(ui.commands.size()==1,"touch tap not exactly one command"):return
    ui.commands.clear()
    ui.toggle_touch_box_selection()
    touch(1,destination,true);touch(1,destination,false)
    if not require(ui.commands.is_empty() and ui.selected_group.is_empty(),"selection-only tap issued move"):return
    ui.toggle_touch_box_selection()
    var a: Vector2=ui.cell_center([0,1]);var b: Vector2=ui.cell_center([14,3])
    click(a,true)
    var motion:=InputEventMouseMotion.new();motion.position=b;motion.relative=b-a;motion.button_mask=MOUSE_BUTTON_MASK_LEFT
    ui.board_input(motion);click(b,false)
    if not require(ui.selected_group.size()==8 and ui.commands.is_empty(),"2D box issued command or selected wrong count"):return
    ui.save_army_group(3)
    ui.token_field.grab_focus()
    var key:=InputEventKey.new();key.pressed=true;key.keycode=KEY_1
    ui._unhandled_key_input(key)
    if not require(ui.selected_group.size()==8,"text typing triggered group hotkey"):return
    ui.token_field.release_focus()
    key.keycode=KEY_3;key.echo=true
    ui.clear_selection();ui._unhandled_key_input(key)
    if not require(ui.selected_group.is_empty(),"keyboard echo triggered recall"):return
    key.echo=false;ui._unhandled_key_input(key)
    if not require(ui.selected_group.size()==8,"group hotkey failed"):return
    ui.reset_army_selection()
    if not require(ui.army_selection.recall_slot(3).is_empty() and ui.selected_group.is_empty(),"explicit session reset retained group"):return
    reset_fixture()
    destination=ui.cell_center([17,10])
    touch(1,destination,true)
    ui.set_mode("generator")
    touch(1,destination,false)
    if not require(ui.commands.is_empty(),"HUD targeting change reused an earlier press for construction"):return
    reset_fixture()
    ui.apply_box_selection(["own-01"],false);ui.save_army_group(1)
    ui.clear_selection();ui.group_mode=false;ui.chosen="own-00";ui.refresh_selection()
    touch(1,destination,true);ui.recall_army_group(1);touch(1,destination,false)
    if not require(ui.commands.is_empty(),"Group recall reassigned a pending command to the new group"):return
    reset_fixture()
    click(destination,true);ui._notification(Node.NOTIFICATION_WM_WINDOW_FOCUS_OUT);click(destination,false)
    if not require(ui.commands.is_empty(),"Window focus loss retained a pending command"):return
    reset_fixture()
    click(destination,true);ui.board.hide();ui.board.show();click(destination,false)
    if not require(ui.commands.is_empty(),"Hiding the board retained a pending command"):return
    reset_fixture()
    click(destination,true);ui.board.size+=Vector2(40,40);click(destination,false)
    if not require(ui.commands.is_empty(),"Board resize retargeted a pending command"):return
    reset_fixture()
    a=ui.cell_center([0,1]);b=ui.cell_center([5,3])
    click(a,true)
    var emulated:=InputEventScreenTouch.new()
    emulated.index=0;emulated.position=a;emulated.pressed=true;emulated.device=InputEvent.DEVICE_ID_EMULATION
    ui.board_input(emulated)
    motion=InputEventMouseMotion.new();motion.position=b;motion.relative=b-a;motion.button_mask=MOUSE_BUTTON_MASK_LEFT
    ui.board_input(motion)
    click(b,false)
    emulated.position=b;emulated.pressed=false;ui.board_input(emulated)
    if not require(ui.selected_group.size()==4 and ui.commands.is_empty(),"Emulated touch stole a real desktop selection drag"):return
    reset_fixture()
    destination=ui.cell_center([17,10])
    global_touch(1,destination,true,true)
    global_touch(2,Vector2(10,10),true,false)
    global_touch(2,Vector2(10,10),false,false)
    global_touch(1,destination,false,true)
    if not require(ui.commands.is_empty(),"Second finger over HUD allowed the first map finger to issue an order"):return
    reset_fixture()
    global_touch(2,Vector2(10,10),true,false)
    global_touch(1,destination,true,true)
    global_touch(2,Vector2(10,10),false,false)
    global_touch(1,destination,false,true)
    if not require(ui.commands.is_empty(),"HUD-first multitouch allowed a later map finger to issue an order"):return
    print("PULSAR_SELECTION_CHECKS_OK "+JSON.stringify({"checks":checks,"commands_from_selection":0,"filtered_groups":true,"gesture_cancellation":true,"scope_reset":true}))
    quit(0)
