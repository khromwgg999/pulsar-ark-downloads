extends Control
## Static terrain is public; mobile markers come only from the observer snapshot.
signal cell_chosen(cell: Vector2i)
const ORDER_FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
var snapshot: Dictionary={}
var selected_ids: Array[String] = []
var terrain_texture: ImageTexture
var terrain_key: String=""
var camera_area := Rect2()
const DRAG_THRESHOLD := 8.0
var external_touch_count: int = 0:
    set(value):
        external_touch_count=maxi(0,value)
        if external_touch_count>1:suppress_pointer_tap()
var navigation_context: String=""
var last_snapshot_tick: int=-1
var last_snapshot_revision: int=-1
var mouse_down: bool=false
var touches: Dictionary={}
var primary_touch: int=-1
var pointer_start := Vector2.ZERO
var pointer_dragged: bool=false
var pointer_suppressed: bool=false
var last_navigation_cell := Vector2i(-1,-1)
const COLORS := {"grass":Color("435a37"),"soil":Color("76624d"),"sand":Color("bc9762"),
    "basalt":Color("42414a"),"ice":Color("a4c7d3"),"concrete":Color("85847c"),
    "metal":Color("667887"),"water":Color("1f485a"),"lava":Color("d15b27"),"regolith":Color("797778")}
const OWN := Color("61e5f5")
const ENEMY := Color("ff7063")
const MEMORY := Color("ffbc55")

func _init() -> void:
    # The containing HUD may override this before _ready (portrait/landscape).
    custom_minimum_size=Vector2(160,160)

func _ready() -> void:
    mouse_filter=Control.MOUSE_FILTER_STOP
    clip_contents=true
    tooltip_text="Тап — перейти к району; перетаскивание — обзор карты. Голубые: свои; красные: видимые противники; янтарные: последние наблюдения. Пунктир — цель принятого приказа, не точный маршрут."
    resized.connect(func():cancel_gestures();queue_redraw())
    visibility_changed.connect(func():
        if not is_visible_in_tree():cancel_gestures())
    mouse_exited.connect(func():
        if mouse_down:cancel_gestures())

func _notification(what: int) -> void:
    if what in [NOTIFICATION_WM_WINDOW_FOCUS_OUT,NOTIFICATION_APPLICATION_FOCUS_OUT]:
        cancel_gestures()

func context_for(value: Dictionary) -> String:
    var surface: Dictionary=value.get("surface",{}) if value.get("surface") is Dictionary else {}
    var frontier: Dictionary=value.get("frontier",{}) if value.get("frontier") is Dictionary else {}
    return JSON.stringify([value.get("size",24),value.get("side","human"),value.get("ruleset",1),
        surface.get("digest",""),value.get("biome",""),value.get("operation_id",""),
        value.get("battle_id",""),frontier.get("player",""),frontier.get("body",""),
        frontier.get("operation_id",""),frontier.get("battle_id","")])

func sync(value: Dictionary, bounds: Rect2) -> void:
    var next_context := context_for(value)
    var tick: int=int(value.get("tick",0))
    var revision: int=int(value.get("revision",-1))
    var rewound: bool=tick<last_snapshot_tick or (revision>=0 and last_snapshot_revision>=0 and revision<last_snapshot_revision)
    if next_context!=navigation_context or rewound:cancel_gestures()
    navigation_context=next_context
    last_snapshot_tick=tick
    last_snapshot_revision=revision
    snapshot=value
    camera_area=bounds
    var surface: Variant=value.get("surface")
    visible=surface is Dictionary
    if not visible:return
    var key: String=str(value.get("size",24))+":"+str(surface.get("digest",""))
    if terrain_texture==null or key!=terrain_key:
        terrain_key=key
        var count: int=int(value.get("size",24))
        var image := Image.create(count,count,false,Image.FORMAT_RGB8)
        var palette: Array=surface.get("palette",[])
        var tiles: Array=surface.get("tiles",[])
        for y in range(count):
            for x in range(count):
                var material: String=str(palette[int(tiles[y][x])]) if y<tiles.size() and x<tiles[y].size() and not palette.is_empty() else "soil"
                image.set_pixel(x,y,COLORS.get(material,COLORS["soil"]))
        for point in value.get("blocked",[]):
            var x: int=int(point[0])
            var y: int=int(point[1])
            if Rect2i(Vector2i.ZERO,Vector2i(count,count)).has_point(Vector2i(x,y)):
                image.set_pixel(x,y,image.get_pixel(x,y).darkened(0.20))
        terrain_texture=ImageTexture.create_from_image(image)
    queue_redraw()

func map_rect() -> Rect2:
    var extent: float=minf(size.x,size.y)
    return Rect2((size-Vector2.ONE*extent)*0.5,Vector2.ONE*extent)

func point_for(point: Array) -> Vector2:
    var rect := map_rect()
    return rect.position+(Vector2(float(point[0]),float(point[1]))+Vector2.ONE*0.5)*rect.size.x/maxf(1.0,float(snapshot.get("size",24)))

func _draw() -> void:
    var rect := map_rect()
    draw_rect(rect,Color("12202b"))
    if terrain_texture==null:return
    draw_texture_rect(terrain_texture,rect,false)
    for point in snapshot.get("deposits",[]):draw_circle(point_for(point),2.1,Color("e6cb77"))
    if snapshot.has("objective"):
        draw_circle(point_for(snapshot["objective"]),4.5,Color.WHITE,false,1.3)
    for order in ORDER_FEEDBACK.describe(snapshot,selected_ids):
        var start := point_for(order["pos"])
        var destination := point_for(order["target"])
        var kind: String=str(order["kind"])
        var tint: Color=MEMORY if kind=="investigate" else (ENEMY if kind in ["attack","attack_move"] else OWN)
        var length: float=start.distance_to(destination)
        if length>1.0:
            var count: int=clampi(int(ceil(length/8.0)),1,48)
            for index in range(count):
                var a: float=float(index)/float(count)
                var b: float=minf(1.0,a+0.55/float(count))
                draw_line(start.lerp(destination,a),start.lerp(destination,b),tint,1.4)
        draw_rect(Rect2(destination-Vector2.ONE*3.4,Vector2.ONE*6.8),tint,false,1.2)
    var observed: Dictionary={}
    for entity in snapshot.get("entities",[]):
        observed[str(entity["id"])]=true
        var team: Color=OWN if entity.get("side")==snapshot.get("side","human") else ENEMY
        var center := point_for(entity.get("pos",[0,0]))
        if entity.get("kind") in ["hq","generator","refinery","factory"]:
            draw_rect(Rect2(center-Vector2.ONE*2.5,Vector2.ONE*5.0),team)
        else:draw_circle(center,2.3,team)
        if entity.get("side")==snapshot.get("side","human") and str(entity["id"]) in selected_ids:
            draw_circle(center,4.6,Color.WHITE,false,1.2)
    for contact in snapshot.get("contacts",[]):
        if observed.has(str(contact.get("id",""))):continue
        var center := point_for(contact.get("pos",[0,0]))
        draw_rect(Rect2(center-Vector2.ONE*2.6,Vector2.ONE*5.2),MEMORY,false,1.0)
    var scale_value: float=rect.size.x/maxf(1.0,float(snapshot.get("size",24)))
    if camera_area.has_area():draw_rect(Rect2(rect.position+camera_area.position*scale_value,camera_area.size*scale_value),Color.WHITE,false,1.4)
    draw_rect(rect,Color("668795"),false,1.0)

func cancel_gestures() -> void:
    mouse_down=false
    touches.clear()
    primary_touch=-1
    pointer_dragged=false
    pointer_suppressed=false
    last_navigation_cell=Vector2i(-1,-1)

func suppress_pointer_tap() -> void:
    # Suppression remains latched after the second finger is lifted. The next
    # complete fresh gesture may navigate; an old release cannot become a tap.
    pointer_suppressed=true

func valid_point(point: Vector2) -> bool:
    return point.is_finite() and map_rect().has_area() and map_rect().has_point(point)

func emit_navigation(point: Vector2) -> void:
    if pointer_suppressed or external_touch_count>1 or not valid_point(point):return
    if snapshot.is_empty() or not is_visible_in_tree():return
    var rect := map_rect()
    var count: int=int(snapshot.get("size",24))
    if count<=0:return
    var cell := Vector2i(((point-rect.position)*float(count)/rect.size.x).floor())
    cell=cell.clamp(Vector2i.ZERO,Vector2i.ONE*(count-1))
    if cell==last_navigation_cell:return
    last_navigation_cell=cell
    cell_chosen.emit(cell)

func begin_pointer(point: Vector2) -> void:
    pointer_start=point
    pointer_dragged=false
    pointer_suppressed=external_touch_count>1
    last_navigation_cell=Vector2i(-1,-1)

func drag_pointer(point: Vector2) -> void:
    if not valid_point(point):
        # Leaving the map cancels instead of jumping to a clamped border cell.
        cancel_gestures()
        return
    if point.distance_to(pointer_start)>=DRAG_THRESHOLD:pointer_dragged=true
    if pointer_dragged:emit_navigation(point)

func finish_pointer(point: Vector2) -> void:
    if not valid_point(point):return
    # A displaced release without drag events is not a tap.
    if pointer_dragged or point.distance_to(pointer_start)<DRAG_THRESHOLD:
        emit_navigation(point)

func handle_touch(event: InputEventScreenTouch) -> void:
    if event.canceled:
        # Cancel the entire gesture even if the cancellation index is unknown.
        cancel_gestures()
        return
    if event.pressed:
        if event.index<0 or not valid_point(event.position) or touches.has(event.index):return
        if touches.is_empty():
            mouse_down=false
            begin_pointer(event.position)
            primary_touch=event.index
        touches[event.index]=true
        if touches.size()>1 or external_touch_count>1:suppress_pointer_tap()
        return
    if not touches.has(event.index):return
    if event.index==primary_touch and touches.size()==1 and not pointer_suppressed:
        finish_pointer(event.position)
    touches.erase(event.index)
    if touches.is_empty():cancel_gestures()

func _gui_input(event: InputEvent) -> void:
    if event.device==InputEvent.DEVICE_ID_EMULATION and (event is InputEventMouse or event is InputEventScreenTouch or event is InputEventScreenDrag):
        accept_event()
        return
    if snapshot.is_empty() or not is_visible_in_tree():return
    if event is InputEventScreenTouch:
        handle_touch(event)
        accept_event()
        return
    if event is InputEventScreenDrag:
        if touches.has(event.index) and event.index==primary_touch and touches.size()==1 and not pointer_suppressed:
            drag_pointer(event.position)
        accept_event()
        return
    if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT:
        if not touches.is_empty() or external_touch_count>0:
            accept_event()
            return
        if event.pressed:
            if not mouse_down and valid_point(event.position):
                begin_pointer(event.position)
                mouse_down=true
        elif mouse_down:
            finish_pointer(event.position)
            cancel_gestures()
        accept_event()
        return
    if event is InputEventMouseMotion and mouse_down:
        if (event.button_mask & MOUSE_BUTTON_MASK_LEFT)==0:cancel_gestures()
        else:drag_pointer(event.position)
        # Own the drag so an ancestor ScrollContainer cannot also scroll.
        accept_event()
