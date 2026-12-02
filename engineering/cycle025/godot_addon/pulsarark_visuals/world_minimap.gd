extends Control
## Static terrain is public; mobile markers come only from the observer snapshot.
signal cell_chosen(cell: Vector2i)
const ORDER_FEEDBACK = preload("res://addons/pulsarark_visuals/order_feedback.gd")
var snapshot: Dictionary={}
var selected_ids: Array[String] = []
var terrain_texture: ImageTexture
var terrain_key: String=""
var camera_area := Rect2()
const COLORS := {"grass":Color("435a37"),"soil":Color("76624d"),"sand":Color("bc9762"),
    "basalt":Color("42414a"),"ice":Color("a4c7d3"),"concrete":Color("85847c"),
    "metal":Color("667887"),"water":Color("1f485a"),"lava":Color("d15b27"),"regolith":Color("797778")}
const OWN := Color("61e5f5")
const ENEMY := Color("ff7063")
const MEMORY := Color("ffbc55")

func _ready() -> void:
    custom_minimum_size=Vector2(220,220)
    mouse_filter=Control.MOUSE_FILTER_STOP
    clip_contents=true
    tooltip_text="Клик — перейти к району. Голубые: свои; красные: видимые противники; янтарные: последние наблюдения. Пунктир — цель принятого приказа, не точный маршрут."
    resized.connect(queue_redraw)

func sync(value: Dictionary, bounds: Rect2) -> void:
    snapshot=value
    camera_area=bounds
    var surface: Variant=value.get("surface")
    visible=surface is Dictionary
    if not visible:return
    var key: String=str(surface.get("digest",""))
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

func _gui_input(event: InputEvent) -> void:
    var point := Vector2.ZERO
    if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
        point=event.position
    elif event is InputEventScreenTouch and event.pressed:
        point=event.position
    else:return
    var rect := map_rect()
    if not rect.has_point(point) or snapshot.is_empty():return
    var count: int=int(snapshot.get("size",24))
    var cell := Vector2i(((point-rect.position)*float(count)/rect.size.x).floor())
    cell_chosen.emit(cell.clamp(Vector2i.ZERO,Vector2i.ONE*(count-1)))
    accept_event()
